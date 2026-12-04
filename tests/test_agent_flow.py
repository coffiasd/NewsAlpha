from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import pytest

from agent.config import AgentSettings
from agent.executor import ExecutionResult
from agent.graph import TradingAgent
from agent.memory import DecisionMemory
from agent.portfolio import PortfolioService, StaticPortfolioProvider
from agent.schemas import NewsEvent, PortfolioSnapshot, Position, SignalAction
from market_intelligence.fixtures import build_fixture_app


def make_event(
    scenario: str = "buy",
    *,
    news_id: Optional[str] = None,
    event_type: Optional[str] = None,
    title: Optional[str] = None,
) -> NewsEvent:
    now = datetime.now(timezone.utc) - timedelta(minutes=10)
    if scenario == "sell":
        return NewsEvent(
            news_id=news_id or "eqn_fixture_sell",
            title=title or "HBAR deposit/withdrawal suspension",
            content="A Korean exchange temporarily suspended HBAR deposits.",
            source="fixture_exchange",
            published_at=now,
            event_type=event_type or "wallet",
            related_tokens=["HBAR"],
        )
    if scenario == "security":
        return NewsEvent(
            news_id=news_id or "eqn_fixture_security",
            title=title or "HBAR bridge exploit drains funds",
            content="A bridge exploit affected the HBAR ecosystem.",
            source="fixture_news",
            published_at=now,
            event_type=event_type or "security",
            related_tokens=["HBAR"],
        )
    if scenario == "price":
        return NewsEvent(
            news_id=news_id or "",
            title=title or "[HBARUSDT] price surged 8% in the past hour",
            content="Price move monitor.",
            source="fixture_price_monitor",
            published_at=now,
            event_type=event_type or "price_major_move",
            related_tokens=["HBAR"],
        )
    return NewsEvent(
        news_id=news_id or "eqn_fixture_1",
        title=title or "HBAR ecosystem partnership announced",
        content="A new HBAR ecosystem partnership was announced.",
        source="fixture_news",
        published_at=now,
        event_type=event_type or "partnership",
        related_tokens=["HBAR"],
        channels=["main"],
    )


def make_portfolio(scenario: str = "buy") -> PortfolioSnapshot:
    if scenario == "sell":
        return PortfolioSnapshot(
            source="fixture_vault",
            equity_usd=250.0,
            cash_usd=250.0,
            positions=[
                Position(
                    asset="HBAR",
                    quantity=40.0,
                    entry_price_usd=0.12,
                    market_price_usd=0.11,
                    stop_loss_pct=2.5,
                    take_profit_pct=5.0,
                )
            ],
            daily_remaining_usd=50.0,
            max_trade_usd=5.0,
            max_open_positions=3,
        )
    if scenario == "broke":
        return PortfolioSnapshot(
            source="fixture_vault",
            equity_usd=0.0,
            cash_usd=0.0,
            positions=[],
            daily_remaining_usd=0.0,
            max_trade_usd=0.0,
        )
    return PortfolioSnapshot(
        source="fixture_vault",
        equity_usd=300.0,
        cash_usd=300.0,
        positions=[],
        daily_remaining_usd=50.0,
        max_trade_usd=5.0,
        max_open_positions=3,
    )


async def run_agent(
    scenario: str = "buy",
    *,
    portfolio_scenario: Optional[str] = None,
    event: Optional[NewsEvent] = None,
    execute: bool = False,
    memory: Optional[DecisionMemory] = None,
    executor=None,
):
    market = build_fixture_app()
    memory = memory or DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(make_portfolio(portfolio_scenario or scenario))
        ),
        settings=AgentSettings(),
        memory=memory,
        executor=executor,
    )
    try:
        result = await agent.run(
            event or make_event(scenario), asset="HBAR", execute=execute
        )
    finally:
        await market.close()
    return result, memory


@pytest.mark.asyncio
async def test_buy_signal_end_to_end() -> None:
    result, memory = await run_agent("buy")
    assert result.decision.action == SignalAction.BUY
    assert 0 < result.decision.size_usd <= 5.0
    assert result.decision.size_asset > 0
    assert result.decision.stop_loss_pct is not None
    assert result.decision.take_profit_pct is not None
    assert result.decision.expected_edge_bps is not None
    assert result.state.evidence is not None
    assert result.state.evidence.quality >= 0.6
    assert [step.node for step in result.state.trace][:3] == [
        "portfolio",
        "plan",
        "gather",
    ]
    memory.close()


@pytest.mark.asyncio
async def test_stop_loss_emits_sell() -> None:
    result, memory = await run_agent("sell")
    assert result.decision.action == SignalAction.SELL
    assert result.decision.size_asset == pytest.approx(40.0)
    assert "stop loss" in result.decision.why
    memory.close()


@pytest.mark.asyncio
async def test_no_cash_holds() -> None:
    result, memory = await run_agent("buy", portfolio_scenario="broke")
    assert result.decision.action == SignalAction.HOLD
    assert "sizing" in result.decision.why or "cash" in result.decision.why
    memory.close()


@pytest.mark.asyncio
async def test_bearish_without_position_does_not_short() -> None:
    market = build_fixture_app()
    # Make the fixture regime risk-off so the bearish thesis has support.
    from market_intelligence.fixtures import make_global_snapshot
    from market_intelligence.global_market.provider import StaticGlobalMarketProvider

    snapshot = make_global_snapshot("HBAR")
    snapshot.btc_change_24h_pct = -3.0
    snapshot.eth_change_24h_pct = -2.0
    snapshot.total_market_cap_change_24h_pct = -2.5
    snapshot.market_volatility_pct = 2.0
    market.global_market.provider = StaticGlobalMarketProvider({"HBAR": snapshot})
    market.cache.clear()

    memory = DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(StaticPortfolioProvider(make_portfolio("broke"))),
        settings=AgentSettings(),
        memory=memory,
    )
    try:
        result = await agent.run(make_event("security"), asset="HBAR")
    finally:
        await market.close()
        memory.close()

    assert result.decision.action == SignalAction.HOLD
    assert "cannot short" in result.decision.why


@pytest.mark.asyncio
async def test_price_driven_event_is_priced_in() -> None:
    result, memory = await run_agent(
        "price", portfolio_scenario="buy", event=make_event("price")
    )
    assert result.decision.action == SignalAction.HOLD
    assert "priced in" in result.decision.why
    memory.close()


@pytest.mark.asyncio
async def test_cooldown_blocks_second_buy() -> None:
    memory = DecisionMemory(":memory:")
    first, _ = await run_agent("buy", memory=memory)
    assert first.decision.action == SignalAction.BUY

    second, _ = await run_agent("buy", memory=memory)
    assert second.decision.action == SignalAction.HOLD
    assert "cooldown" in second.decision.why
    memory.close()


class RecordingExecutor:
    def __init__(self) -> None:
        self.calls = []

    async def execute(self, decision):
        self.calls.append(decision)
        return ExecutionResult(status="recorded", message="ok")


@pytest.mark.asyncio
async def test_executor_only_runs_when_requested() -> None:
    executor = RecordingExecutor()
    result, memory = await run_agent("buy", execute=False, executor=executor)
    assert result.decision.action == SignalAction.BUY
    assert executor.calls == []
    memory.close()

    executor2 = RecordingExecutor()
    result2, memory2 = await run_agent("buy", execute=True, executor=executor2)
    assert result2.decision.action == SignalAction.BUY
    assert len(executor2.calls) == 1
    assert result2.execution is not None
    assert result2.execution.status == "recorded"
    memory2.close()


class RecordingAudit:
    def __init__(self) -> None:
        self.calls = []

    def record_trade(self, decision, execution):
        self.calls.append(("trade", decision.decision_id, execution.status))
        class R:
            sequence_number = 1
            def model_dump(self, mode="json"):
                return {"sequence_number": 1}
        return R()


@pytest.mark.asyncio
async def test_audit_sink_records_one_message_after_execution() -> None:
    from agent.executor import LoggingExecutor

    market = build_fixture_app()
    audit = RecordingAudit()
    memory = DecisionMemory(":memory:")
    agent = TradingAgent(
        market=market,
        portfolio_service=PortfolioService(
            StaticPortfolioProvider(make_portfolio("buy"))
        ),
        settings=AgentSettings(),
        memory=memory,
        executor=LoggingExecutor(),
        audit_sink=audit,
    )
    try:
        result = await agent.run(make_event("buy"), asset="HBAR", execute=True)
    finally:
        await market.close()
        memory.close()

    assert len(audit.calls) == 1
    assert audit.calls[0][0] == "trade"
    assert audit.calls[0][2] in {"logged", "recorded"}
    assert result.audit["trade"]["sequence_number"] == 1

