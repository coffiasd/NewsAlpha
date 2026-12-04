"""Minimal node-based agent graph.

This is intentionally a small async state machine rather than a LangGraph
dependency. The node names map directly to a LangGraph StateGraph:

  plan -> portfolio -> gather -> analyze -> critique -> decide

Swapping in LangGraph later means wrapping these same functions as nodes.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, Optional

from market_intelligence.app import MarketIntelligence

from .analyst import LLMAnalyst, RuleBasedAnalyst
from .config import AgentSettings, get_agent_settings
from .controller import Controller
from .critic import RuleBasedCritic
from .errors import AgentError
from .evidence import collect_evidence
from .executor import Executor, NullExecutor
from .memory import DecisionMemory
from .planner import plan_tools
from .portfolio import JsonPortfolioProvider, PortfolioService, StaticPortfolioProvider
from .schemas import (
    AgentResult,
    AgentState,
    ExecutionResult,
    NewsEvent,
    PortfolioSnapshot,
    SignalAction,
    TraceEvent,
)
from .scoring import score_breakdown


class TradingAgent:
    def __init__(
        self,
        *,
        market: MarketIntelligence,
        portfolio_service: PortfolioService,
        settings: Optional[AgentSettings] = None,
        memory: Optional[DecisionMemory] = None,
        analyst: Any = None,
        critic: Any = None,
        controller: Optional[Controller] = None,
        executor: Optional[Executor] = None,
        audit_sink: Any = None,
    ) -> None:
        self.settings = settings or get_agent_settings()
        self.market = market
        self.portfolio_service = portfolio_service
        self.memory = memory if memory is not None else DecisionMemory(self.settings.db_path)
        self.executor = executor or NullExecutor()
        self.audit_sink = audit_sink

        if analyst is not None:
            self.analyst = analyst
        elif self.settings.llm_enabled and self.settings.llm_api_key:
            self.analyst = LLMAnalyst(self.settings, self.market.http)
        else:
            self.analyst = RuleBasedAnalyst(self.settings)

        self.critic = critic or RuleBasedCritic(self.settings)
        self.controller = controller or Controller(self.settings, self.memory)

    async def run(
        self,
        event: NewsEvent,
        asset: str,
        *,
        execute: bool = False,
        onchain_asset: Optional[str] = None,
    ) -> AgentResult:
        asset = asset.strip().upper()
        state = AgentState(event=event, asset=asset)
        state.recent_decisions = self.memory.recent(asset, limit=5)

        # 1. Portfolio (needed for the liquidity trade size and sizing caps).
        started = time.perf_counter()
        portfolio_error: Optional[str] = None
        try:
            raw_portfolio = await self.portfolio_service.snapshot(asset)
        except Exception as exc:
            portfolio_error = f"{type(exc).__name__}: {exc}"
            raw_portfolio = PortfolioSnapshot(
                source="unavailable",
                equity_usd=0.0,
                cash_usd=0.0,
                positions=[],
            )
        state.portfolio = raw_portfolio
        self._trace(state, "portfolio", "error" if portfolio_error else "ok", portfolio_error or raw_portfolio.source, started)

        # 2. Plan which dimensions the agent needs.
        started = time.perf_counter()
        state.plan = plan_tools(event)
        self._trace(
            state,
            "plan",
            "ok",
            f"{','.join(state.plan.dimensions)} | {state.plan.reason}",
            started,
        )

        # 3. Gather evidence in parallel.
        started = time.perf_counter()
        state.evidence = await collect_evidence(
            market=self.market,
            event=event,
            asset=asset,
            plan=state.plan,
            trade_size_usd=raw_portfolio.max_trade_usd,
            onchain_asset=onchain_asset,
        )
        if portfolio_error:
            state.evidence.quality = min(state.evidence.quality, 0.4)
        state.portfolio = self.portfolio_service.mark_to_market(
            raw_portfolio, state.evidence.price
        )
        self._trace(
            state,
            "gather",
            "ok" if state.evidence.quality >= self.settings.min_data_quality else "partial",
            f"quality={state.evidence.quality:.2f} statuses={state.evidence.tool_statuses}",
            started,
        )

        # 4. Analyst (LLM if configured; deterministic fallback on failure).
        started = time.perf_counter()
        try:
            state.thesis = await self.analyst.analyze(state)
            analyst_status = getattr(self.analyst, "name", "analyst")
        except Exception as exc:
            self._trace(
                state,
                "analyze",
                "fallback",
                f"{type(exc).__name__}: {exc}; using rule-based analyst",
                started,
            )
            state.thesis = await RuleBasedAnalyst(self.settings).analyze(state)
            analyst_status = "rule_based_fallback"
        if not any(item.node == "analyze" for item in state.trace[-1:]):
            self._trace(
                state,
                "analyze",
                "ok",
                f"{analyst_status} | {state.thesis.direction.value}/{state.thesis.impact.value} "
                f"confidence={state.thesis.confidence:.2f}",
                started,
            )
        else:
            state.trace[-1].detail += f" | direction={state.thesis.direction.value}"

        # 5. Critic tries to falsify the thesis.
        started = time.perf_counter()
        state.critique = self.critic.review(state)
        self._trace(
            state,
            "critique",
            state.critique.verdict.value,
            "; ".join(state.critique.reasons[:3]),
            started,
        )

        # 6. Score + deterministic decision.
        started = time.perf_counter()
        state.scores = score_breakdown(state, self.settings)
        state.decision = self.controller.decide(state)
        self._trace(
            state,
            "decide",
            state.decision.action.value,
            state.decision.why,
            started,
        )

        self.memory.record(state.decision, event)

        audit_receipts: Dict[str, Any] = {}

        execution: Optional[ExecutionResult] = None
        if execute:
            if state.decision.action in {SignalAction.BUY, SignalAction.SELL}:
                started = time.perf_counter()
                execution = await self.executor.execute(state.decision)
                self._trace(
                    state,
                    "execute",
                    execution.status,
                    execution.message,
                    started,
                )
                # One HCS message per executed trade: decision + execution.
                if self.audit_sink is not None:
                    started = time.perf_counter()
                    receipt = await asyncio.to_thread(
                        self.audit_sink.record_trade,
                        state.decision,
                        execution,
                    )
                    audit_receipts["trade"] = (
                        receipt.model_dump(mode="json")
                        if hasattr(receipt, "model_dump")
                        else receipt
                    )
                    self._trace(
                        state,
                        "hcs_trade",
                        "ok",
                        f"sequence={getattr(receipt, 'sequence_number', None)}",
                        started,
                    )
            else:
                execution = ExecutionResult(
                    status="skipped",
                    message=f"no actionable signal ({state.decision.action.value})",
                )

        return AgentResult(
            decision=state.decision,
            state=state,
            execution=execution,
            audit=audit_receipts,
        )

    async def run_news_id(
        self,
        news_id: str,
        asset: str,
        *,
        execute: bool = False,
    ) -> AgentResult:
        response = await self.market.news.get_news_details(news_id=news_id)
        if response.status.value not in {"success", "partial"} or response.data is None:
            raise AgentError(
                "news_unavailable",
                f"could not load news {news_id!r}: "
                + "; ".join(error.message for error in response.errors),
            )
        return await self.run(
            NewsEvent.from_details(response.data), asset=asset, execute=execute
        )

    @staticmethod
    def _trace(
        state: AgentState,
        node: str,
        status: str,
        detail: str,
        started: float,
    ) -> None:
        state.trace.append(
            TraceEvent(
                node=node,
                status=status,
                detail=detail,
                duration_ms=(time.perf_counter() - started) * 1000.0,
            )
        )


def build_agent(
    *,
    market: Optional[MarketIntelligence] = None,
    portfolio_provider: Any = None,
    settings: Optional[AgentSettings] = None,
    memory: Optional[DecisionMemory] = None,
    executor: Optional[Executor] = None,
    use_llm: Optional[bool] = None,
) -> TradingAgent:
    settings = settings or get_agent_settings()
    market = market or MarketIntelligence()

    if portfolio_provider is None:
        if settings.portfolio_path:
            portfolio_provider = JsonPortfolioProvider(settings.portfolio_path)
        else:
            portfolio_provider = StaticPortfolioProvider(
                PortfolioSnapshot(source="empty", equity_usd=0.0, cash_usd=0.0)
            )

    if use_llm is False:
        analyst = RuleBasedAnalyst(settings)
    elif use_llm is True:
        analyst = LLMAnalyst(settings, market.http)
    else:
        analyst = None

    return TradingAgent(
        market=market,
        portfolio_service=PortfolioService(portfolio_provider),
        settings=settings,
        memory=memory,
        analyst=analyst,
        executor=executor,
    )
