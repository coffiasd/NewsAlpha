"""ATR / risk-budget position sizing for the first agent version."""

from __future__ import annotations

from typing import Optional

from .config import AgentSettings
from .schemas import EvidencePack, PortfolioSnapshot, Position, SizeResult


def _remaining_exposure(
    portfolio: PortfolioSnapshot,
    asset: str,
    max_exposure_pct: float,
) -> float:
    position = portfolio.position(asset)
    current_value = position.market_value_usd if position else 0.0
    current_value = current_value or 0.0
    max_value = portfolio.equity_usd * max_exposure_pct / 100.0
    return max(0.0, max_value - current_value)


def compute_buy_size(
    *,
    portfolio: PortfolioSnapshot,
    evidence: EvidencePack,
    settings: AgentSettings,
) -> Optional[SizeResult]:
    price = evidence.price
    if price is None or price.current_price_usd is None or price.current_price_usd <= 0:
        return None

    entry = price.current_price_usd
    atr = price.atr_14_usd
    stop_distance = (
        atr * settings.atr_stop_multiplier
        if atr is not None and atr > 0
        else entry * settings.min_stop_pct / 100.0
    )
    stop_distance = max(stop_distance, entry * settings.min_stop_pct / 100.0)

    risk_budget = portfolio.equity_usd * settings.risk_per_trade_pct / 100.0
    if risk_budget <= 0:
        return None

    raw_size_usd = (risk_budget / stop_distance) * entry

    caps = [raw_size_usd, portfolio.cash_usd]
    if portfolio.max_trade_usd is not None:
        caps.append(portfolio.max_trade_usd)
    if portfolio.daily_remaining_usd is not None:
        caps.append(portfolio.daily_remaining_usd)
    caps.append(
        _remaining_exposure(
            portfolio, evidence.price.token, settings.max_asset_exposure_pct
        )
    )
    if evidence.liquidity is not None and evidence.liquidity.available_liquidity_usd:
        caps.append(
            evidence.liquidity.available_liquidity_usd
            * settings.liquidity_cap_pct
            / 100.0
        )

    size_usd = max(0.0, min(caps))
    if size_usd < settings.min_trade_usd:
        return None

    stop_loss_pct = stop_distance / entry * 100.0
    take_profit_pct = stop_loss_pct * settings.take_profit_r

    return SizeResult(
        size_usd=size_usd,
        size_asset=size_usd / entry,
        entry_price_usd=entry,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
    )


def compute_sell_size(position: Position) -> Optional[SizeResult]:
    if position.quantity <= 0:
        return None
    price = position.market_price_usd
    if price is None or price <= 0:
        return None
    return SizeResult(
        size_usd=position.quantity * price,
        size_asset=position.quantity,
        entry_price_usd=price,
        stop_loss_pct=0.0,
        take_profit_pct=0.0,
    )
