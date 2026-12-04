"""Deterministic critic that tries to falsify the analyst's thesis."""

from __future__ import annotations

from .config import AgentSettings
from .schemas import AgentState, Critique, Verdict
from .scoring import clamp, event_age_hours


class RuleBasedCritic:
    def __init__(self, settings: AgentSettings) -> None:
        self.settings = settings

    def review(self, state: AgentState) -> Critique:
        assert state.thesis is not None
        assert state.evidence is not None

        thesis = state.thesis
        evidence = state.evidence
        contradictions: list[str] = []
        missing: list[str] = list(evidence.missing_dimensions)
        reasons: list[str] = []

        regime = evidence.global_market.regime.value if (
            evidence.global_market and evidence.global_market.regime
        ) else None
        if thesis.direction.value == "bullish" and regime in {"risk_off", "high_volatility"}:
            contradictions.append(f"bullish thesis against {regime} regime")
        if thesis.direction.value == "bearish" and regime == "risk_on":
            contradictions.append("bearish thesis against risk_on regime")

        if (
            evidence.price is not None
            and evidence.price.rsi_14 is not None
            and thesis.direction.value == "bullish"
            and evidence.price.rsi_14 > 75
        ):
            contradictions.append(
                f"RSI {evidence.price.rsi_14:.1f} is overbought; chasing risk"
            )

        if thesis.priced_in_probability > self.settings.max_priced_in:
            contradictions.append(
                f"move may be priced in ({thesis.priced_in_probability:.2f})"
            )

        if evidence.liquidity is not None and evidence.liquidity.estimated_slippage_pct:
            slippage_bps = evidence.liquidity.estimated_slippage_pct * 100.0
            if slippage_bps > self.settings.max_slippage_bps:
                contradictions.append(
                    f"slippage {slippage_bps:.0f} bps exceeds {self.settings.max_slippage_bps:.0f} bps"
                )

        if (
            evidence.onchain is not None
            and evidence.onchain.dex_buy_volume_usd is not None
            and evidence.onchain.dex_sell_volume_usd is not None
            and thesis.direction.value == "bullish"
        ):
            if evidence.onchain.dex_buy_volume_usd < evidence.onchain.dex_sell_volume_usd * 0.8:
                contradictions.append("DEX sell volume dominates buy volume")

        age_hours = event_age_hours(state.event.published_at)
        if age_hours > self.settings.max_news_age_hours:
            contradictions.append(f"news is stale ({age_hours:.1f}h old)")

        if state.portfolio is not None and state.portfolio.drawdown_pct > 5.0:
            contradictions.append(
                f"portfolio drawdown {state.portfolio.drawdown_pct:.1f}% is elevated"
            )

        if evidence.quality < self.settings.min_data_quality:
            missing.append(
                f"data quality {evidence.quality:.2f} below {self.settings.min_data_quality:.2f}"
            )

        revised = (
            thesis.confidence
            * max(0.40, 1.0 - 0.12 * len(contradictions))
            * (0.85 + 0.15 * clamp(evidence.quality, 0.0, 1.0))
        )
        revised = clamp(revised, 0.0, 1.0)

        if len(contradictions) >= 2 or revised < 0.45:
            verdict = Verdict.OPPOSE
        elif not contradictions and revised >= 0.60:
            verdict = Verdict.SUPPORT
        else:
            verdict = Verdict.UNCERTAIN

        reasons.extend(contradictions)
        if missing:
            reasons.append("missing/weak evidence: " + ", ".join(missing))
        if not reasons:
            reasons.append("no material contradiction found")

        return Critique(
            contradictions=contradictions,
            missing_evidence=missing,
            revised_confidence=revised,
            verdict=verdict,
            reasons=reasons,
        )
