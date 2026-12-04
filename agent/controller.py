"""Deterministic controller: the only place that emits BUY/SELL/HOLD."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from .config import AgentSettings
from .memory import DecisionMemory
from .schemas import (
    AgentState,
    Decision,
    Direction,
    EvidencePack,
    PortfolioSnapshot,
    ScoreBreakdown,
    SignalAction,
)
from .scoring import (
    clamp,
    event_age_hours,
    expected_edge_bps,
    score_breakdown,
)
from .sizer import compute_buy_size, compute_sell_size


class Controller:
    def __init__(
        self,
        settings: AgentSettings,
        memory: Optional[DecisionMemory] = None,
    ) -> None:
        self.settings = settings
        self.memory = memory

    def decide(self, state: AgentState) -> Decision:
        assert state.thesis is not None
        assert state.evidence is not None
        assert state.portfolio is not None

        thesis = state.thesis
        evidence = state.evidence
        portfolio = state.portfolio
        scores = state.scores or score_breakdown(state, self.settings)
        price = evidence.price
        position = portfolio.position(state.asset)
        now = datetime.now(timezone.utc)

        def decision(
            action: SignalAction,
            why: str,
            *,
            size_usd: float = 0.0,
            size_asset: float = 0.0,
            entry_price_usd: Optional[float] = None,
            stop_loss_pct: Optional[float] = None,
            take_profit_pct: Optional[float] = None,
            edge: Optional[float] = None,
        ) -> Decision:
            return Decision(
                decision_id=f"dec_{uuid.uuid4().hex[:12]}",
                asset=state.asset.upper(),
                action=action,
                score=scores.total,
                confidence=state.critique.revised_confidence if state.critique else thesis.confidence,
                size_usd=size_usd,
                size_asset=size_asset,
                entry_price_usd=entry_price_usd,
                stop_loss_pct=stop_loss_pct,
                take_profit_pct=take_profit_pct,
                expected_edge_bps=edge,
                valid_until=now + timedelta(seconds=self.settings.decision_ttl_seconds),
                regime=(
                    evidence.global_market.regime.value
                    if evidence.global_market and evidence.global_market.regime
                    else None
                ),
                data_quality=evidence.quality,
                why=why,
                counter_evidence=[item.fact for item in thesis.counter_evidence]
                + (state.critique.contradictions if state.critique else []),
                invalidation=thesis.invalidation,
                evidence_refs=([state.event.news_id] if state.event.news_id else [])
                + [f"{key}:{value}" for key, value in evidence.tool_statuses.items()],
                created_at=now,
            )

        if portfolio.vault_paused:
            return decision(SignalAction.HOLD, "vault is paused")

        # Risk exits are evaluated before data-quality/news gates: a stop loss or
        # take profit should still close the position if news data is missing.
        if position is not None and position.unrealized_pnl_pct is not None:
            stop = (
                position.stop_loss_pct
                if position.stop_loss_pct is not None and position.stop_loss_pct > 0
                else self.settings.min_stop_pct
            )
            take = (
                position.take_profit_pct
                if position.take_profit_pct is not None and position.take_profit_pct > 0
                else self.settings.take_profit_r * stop
            )
            if position.unrealized_pnl_pct <= -abs(stop):
                sell = compute_sell_size(position)
                if sell is not None:
                    return decision(
                        SignalAction.SELL,
                        f"stop loss hit ({position.unrealized_pnl_pct:.2f}% <= -{stop:.2f}%)",
                        size_usd=sell.size_usd,
                        size_asset=sell.size_asset,
                        entry_price_usd=sell.entry_price_usd,
                    )
            if position.unrealized_pnl_pct >= abs(take):
                sell = compute_sell_size(position)
                if sell is not None:
                    return decision(
                        SignalAction.SELL,
                        f"take profit hit ({position.unrealized_pnl_pct:.2f}% >= {take:.2f}%)",
                        size_usd=sell.size_usd,
                        size_asset=sell.size_asset,
                        entry_price_usd=sell.entry_price_usd,
                    )

        if evidence.quality < self.settings.min_data_quality:
            return decision(
                SignalAction.HOLD,
                f"data quality {evidence.quality:.2f} below {self.settings.min_data_quality:.2f}; "
                "not enough reliable evidence",
            )

        age_hours = event_age_hours(state.event.published_at)
        if age_hours > self.settings.max_news_age_hours:
            return decision(
                SignalAction.REJECT,
                f"news is stale ({age_hours:.1f}h > {self.settings.max_news_age_hours:.1f}h)",
            )

        if thesis.priced_in_probability > self.settings.max_priced_in:
            return decision(
                SignalAction.HOLD,
                f"move may already be priced in ({thesis.priced_in_probability:.2f} > "
                f"{self.settings.max_priced_in:.2f})",
            )

        regime = (
            evidence.global_market.regime.value
            if evidence.global_market and evidence.global_market.regime
            else None
        )
        if regime == "risk_off" and thesis.direction == Direction.BULLISH:
            return decision(
                SignalAction.HOLD,
                "risk-off regime vetoes a new long",
            )

        if state.critique is not None and state.critique.verdict.value == "oppose":
            return decision(
                SignalAction.HOLD,
                "critic opposes the thesis: " + "; ".join(state.critique.reasons[:3]),
            )

        if self.memory is not None and self.memory.in_cooldown(
            state.asset, self.settings.cooldown_seconds
        ):
            return decision(
                SignalAction.HOLD,
                f"cooldown active for {state.asset.upper()} "
                f"({self.settings.cooldown_seconds}s)",
            )

        revised_confidence = (
            state.critique.revised_confidence if state.critique else thesis.confidence
        )
        if (
            revised_confidence < self.settings.min_confidence
            and thesis.direction != Direction.NEUTRAL
        ):
            return decision(
                SignalAction.HOLD,
                f"revised confidence {revised_confidence:.3f} below "
                f"{self.settings.min_confidence:.3f}",
            )

        edge = expected_edge_bps(thesis, evidence, self.settings)

        if (
            position is None
            and portfolio.open_positions_count >= portfolio.max_open_positions
        ):
            return decision(
                SignalAction.HOLD,
                f"max open positions reached ({portfolio.max_open_positions})",
                edge=edge,
            )

        if thesis.direction == Direction.BULLISH and scores.total >= self.settings.buy_threshold:
            slippage_bps = self._slippage_bps(evidence)
            if slippage_bps is not None and slippage_bps > self.settings.max_slippage_bps:
                return decision(
                    SignalAction.REJECT,
                    f"slippage {slippage_bps:.0f} bps exceeds "
                    f"{self.settings.max_slippage_bps:.0f} bps",
                    edge=edge,
                )
            if edge is None or edge <= self.settings.min_edge_bps:
                return decision(
                    SignalAction.REJECT,
                    f"expected edge after costs is {edge if edge is not None else 'unknown'} bps "
                    f"(min {self.settings.min_edge_bps:.0f})",
                    edge=edge,
                )
            size = compute_buy_size(
                portfolio=portfolio, evidence=evidence, settings=self.settings
            )
            if size is None:
                return decision(
                    SignalAction.HOLD,
                    "risk sizing produced no tradable size (cash, daily or exposure cap)",
                    edge=edge,
                )
            return decision(
                SignalAction.BUY,
                (
                    f"bullish thesis; score={scores.total:+.2f} "
                    f">= {self.settings.buy_threshold:+.2f}; edge={edge:.0f} bps; "
                    f"data_quality={evidence.quality:.2f}"
                ),
                size_usd=size.size_usd,
                size_asset=size.size_asset,
                entry_price_usd=size.entry_price_usd,
                stop_loss_pct=size.stop_loss_pct,
                take_profit_pct=size.take_profit_pct,
                edge=edge,
            )

        if position is not None and scores.total <= self.settings.sell_threshold:
            sell = compute_sell_size(position)
            if sell is not None:
                return decision(
                    SignalAction.SELL,
                    (
                        f"bearish/weak score={scores.total:+.2f} "
                        f"<= {self.settings.sell_threshold:+.2f}; close long position"
                    ),
                    size_usd=sell.size_usd,
                    size_asset=sell.size_asset,
                    entry_price_usd=sell.entry_price_usd,
                    edge=edge,
                )

        if thesis.direction == Direction.BEARISH and position is None:
            return decision(
                SignalAction.HOLD,
                "bearish thesis but no position; SaucerSwap spot cannot short",
                edge=edge,
            )

        return decision(
            SignalAction.HOLD,
            (
                f"no actionable edge; score={scores.total:+.2f}, "
                f"confidence={state.critique.revised_confidence if state.critique else thesis.confidence:.2f}"
            ),
            edge=edge,
        )

    @staticmethod
    def _slippage_bps(evidence: EvidencePack) -> Optional[float]:
        if evidence.liquidity is None:
            return None
        if evidence.liquidity.estimated_slippage_pct is None:
            return None
        return evidence.liquidity.estimated_slippage_pct * 100.0
