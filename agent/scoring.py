"""Explainable, deterministic scoring for the first agent version."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional

from .config import AgentSettings
from .schemas import (
    AgentState,
    Direction,
    EvidencePack,
    Impact,
    Novelty,
    PortfolioSnapshot,
    ScoreBreakdown,
    SignalAction,
    TradeThesis,
)

POSITIVE_KEYWORDS = (
    "listing",
    "partnership",
    "integration",
    "adoption",
    "upgrade",
    "launch",
    "funding",
    "buyback",
    "etf",
    "mainnet",
    "collaboration",
    "合作",
    "上线",
    "集成",
    "融资",
    "生态",
    "利好",
    "新增市场",
)
NEGATIVE_KEYWORDS = (
    "hack",
    "exploit",
    "breach",
    "delist",
    "suspension",
    "suspend",
    "lawsuit",
    "sec",
    "ban",
    "outage",
    "depeg",
    "黑客",
    "攻击",
    "暂停",
    "下架",
    "诉讼",
    "漏洞",
    "被盗",
    "风险",
)

IMPACT_WEIGHTS = {Impact.HIGH: 1.0, Impact.MEDIUM: 0.6, Impact.LOW: 0.3}
NOVELTY_WEIGHTS = {
    Novelty.NEW: 1.0,
    Novelty.KNOWN: 0.6,
    Novelty.RUMOR: 0.35,
    Novelty.STALE: 0.2,
}
DIRECTION_SIGN = {
    Direction.BULLISH: 1.0,
    Direction.BEARISH: -1.0,
    Direction.NEUTRAL: 0.0,
}


def clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def event_age_hours(published_at: datetime, now: Optional[datetime] = None) -> float:
    now = now or datetime.now(timezone.utc)
    published = published_at
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return max(0.0, (now - published.astimezone(timezone.utc)).total_seconds() / 3600.0)


def news_signal_from_event(event) -> float:
    """Cheap deterministic news score used by the fallback analyst."""

    text = f"{event.title} {event.content or ''}".lower()
    event_type = (event.event_type or "").lower()

    if event_type in {"security", "hack", "exploit"}:
        base = -0.8
    elif event_type in {"wallet", "suspension"}:
        base = -0.4
    elif event_type in {"listing", "partnership", "integration", "upgrade", "funding"}:
        base = 0.7
    elif event_type in {"price_major_move", "pricechange", "price_change", "oi"}:
        if any(word in text for word in ("down", "下跌", "回落", "跌幅")):
            base = -0.5
        else:
            base = 0.5
    else:
        base = 0.0

    positive = sum(1 for word in POSITIVE_KEYWORDS if word in text)
    negative = sum(1 for word in NEGATIVE_KEYWORDS if word in text)
    if "恢复" in text or "resume" in text:
        positive += 1
    base += 0.12 * (positive - negative)
    return clamp(base)


def event_impact(event) -> Impact:
    text = f"{event.title} {event.content or ''}".lower()
    event_type = (event.event_type or "").lower()
    if event_type in {
        "listing",
        "delisting",
        "security",
        "hack",
        "exploit",
        "partnership",
        "etf",
    }:
        return Impact.HIGH
    if any(word in text for word in ("hack", "exploit", "etf", "listing", "合作", "上线")):
        return Impact.HIGH
    if event_type in {"wallet", "suspension", "price_major_move", "oi"}:
        return Impact.MEDIUM
    return Impact.MEDIUM if len(text) > 60 else Impact.LOW


def novelty_from_event(event) -> Novelty:
    text = f"{event.title} {event.content or ''}".lower()
    if "rumor" in text or "传闻" in text:
        return Novelty.RUMOR
    age = event_age_hours(event.published_at)
    if age <= 2:
        return Novelty.NEW
    if age <= 24:
        return Novelty.KNOWN
    return Novelty.STALE


def news_score(thesis: TradeThesis) -> float:
    return clamp(
        DIRECTION_SIGN[thesis.direction]
        * IMPACT_WEIGHTS[thesis.impact]
        * clamp(thesis.confidence, 0.0, 1.0)
        * NOVELTY_WEIGHTS[thesis.novelty]
    )


def price_score(evidence: EvidencePack) -> float:
    price = evidence.price
    if price is None or price.current_price_usd is None:
        return 0.0

    score = 0.0
    score += 0.4 * math.tanh((price.change_24h_pct or 0.0) / 5.0)
    score += 0.3 * math.tanh((price.change_4h_pct or 0.0) / 3.0)
    score += 0.3 * math.tanh((price.change_1h_pct or 0.0) / 1.5)

    if price.ema_20_usd and price.ema_50_usd:
        if (
            price.current_price_usd > price.ema_20_usd > price.ema_50_usd
        ):
            score += 0.15
        elif (
            price.current_price_usd < price.ema_20_usd < price.ema_50_usd
        ):
            score -= 0.15

    if price.volume_change_24h_pct is not None:
        if price.volume_change_24h_pct > 20:
            score += 0.1
        elif price.volume_change_24h_pct < -20:
            score -= 0.1

    if price.rsi_14 is not None:
        if price.rsi_14 > 75:
            score -= 0.25
        elif price.rsi_14 < 30:
            score += 0.05
        elif 45 <= price.rsi_14 <= 65:
            score += 0.05

    return clamp(score)


def regime_score(evidence: EvidencePack) -> float:
    global_market = evidence.global_market
    if global_market is None or global_market.regime is None:
        return 0.0
    return {
        "risk_on": 1.0,
        "risk_off": -1.0,
        "neutral": 0.0,
        "high_volatility": -0.4,
    }.get(global_market.regime.value, 0.0)


def onchain_score(evidence: EvidencePack) -> float:
    onchain = evidence.onchain
    if onchain is None:
        return 0.0

    score = 0.0
    buy = onchain.dex_buy_volume_usd
    sell = onchain.dex_sell_volume_usd
    if buy is not None and sell is not None and (buy + sell) > 0:
        score += clamp((buy - sell) / (buy + sell))
    elif buy is not None and sell is None:
        score += 0.1
    elif sell is not None and buy is None:
        score -= 0.1

    if onchain.new_holders is not None and onchain.new_holders > 0:
        score += 0.1
    if onchain.lp_liquidity_change_usd is not None:
        if onchain.lp_liquidity_change_usd > 0:
            score += 0.1
        elif onchain.lp_liquidity_change_usd < 0:
            score -= 0.1
    return clamp(score)


def portfolio_fit_score(
    portfolio: Optional[PortfolioSnapshot],
    asset: str,
    max_exposure_pct: float,
) -> float:
    if portfolio is None:
        return 0.0

    position = portfolio.position(asset)
    if position is None:
        if portfolio.cash_usd > 0 and portfolio.open_positions_count < portfolio.max_open_positions:
            return 0.3
        return -0.5

    weight = position.weight_pct
    if weight is None and portfolio.equity_usd > 0 and position.market_value_usd is not None:
        weight = position.market_value_usd / portfolio.equity_usd * 100.0
    weight = weight or 0.0

    score = 0.0
    if weight > max_exposure_pct:
        score -= 0.6
    elif weight < max_exposure_pct / 2:
        score += 0.15

    if portfolio.drawdown_pct > 5.0:
        score -= 0.2
    return clamp(score)


def priced_in_probability(
    event,
    evidence: EvidencePack,
    thesis: TradeThesis,
    now: Optional[datetime] = None,
) -> float:
    if (event.event_type or "").lower() in {
        "price_major_move",
        "pricechange",
        "price_change",
        "oi",
    }:
        return 0.8

    price = evidence.price
    if price is None or thesis.direction == Direction.NEUTRAL:
        return 0.0

    age = event_age_hours(event.published_at, now)
    if age <= 1:
        change = price.change_1h_pct
    elif age <= 4:
        change = price.change_4h_pct
    elif age <= 24:
        change = price.change_24h_pct
    else:
        return 1.0

    if change is None:
        return 0.0
    if thesis.direction == Direction.BULLISH and change <= 0:
        return 0.0
    if thesis.direction == Direction.BEARISH and change >= 0:
        return 0.0

    expected = max(abs(thesis.expected_move_pct), 0.5)
    return clamp(abs(change) / expected, 0.0, 1.0)


def expected_edge_bps(
    thesis: TradeThesis,
    evidence: EvidencePack,
    settings: AgentSettings,
) -> Optional[float]:
    gross = abs(thesis.expected_move_pct) * 100.0 * clamp(thesis.confidence, 0.0, 1.0)
    slippage = 0.0
    spread = 0.0
    if evidence.liquidity is not None:
        if evidence.liquidity.estimated_slippage_pct is not None:
            slippage = evidence.liquidity.estimated_slippage_pct * 100.0
        if evidence.liquidity.spread_bps is not None:
            spread = evidence.liquidity.spread_bps
    return gross - settings.fee_bps - slippage - spread


def score_breakdown(state: AgentState, settings: AgentSettings) -> ScoreBreakdown:
    assert state.thesis is not None
    assert state.evidence is not None

    news = news_score(state.thesis)
    price = price_score(state.evidence)
    regime = regime_score(state.evidence)
    onchain = onchain_score(state.evidence)
    fit = portfolio_fit_score(
        state.portfolio, state.asset, settings.max_asset_exposure_pct
    )
    priced_in = priced_in_probability(state.event, state.evidence, state.thesis)
    penalty = 0.35 * priced_in

    weights = {
        "news": 0.35,
        "price": 0.25,
        "regime": 0.20,
        "onchain": 0.10,
        "portfolio_fit": 0.10,
    }
    total = (
        weights["news"] * news
        + weights["price"] * price
        + weights["regime"] * regime
        + weights["onchain"] * onchain
        + weights["portfolio_fit"] * fit
        - penalty
    )

    return ScoreBreakdown(
        news=news,
        price=price,
        regime=regime,
        onchain=onchain,
        portfolio_fit=fit,
        priced_in_penalty=penalty,
        total=clamp(total, -1.0, 1.0),
        weights=weights,
    )


def action_for_score(score: float, settings: AgentSettings) -> SignalAction:
    if score >= settings.buy_threshold:
        return SignalAction.BUY
    if score <= settings.sell_threshold:
        return SignalAction.SELL
    return SignalAction.HOLD
