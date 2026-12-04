"""AMM calculations (constant product, e.g. SaucerSwap V2 style pools)."""

from __future__ import annotations

from typing import Dict, Optional


def constant_product_quote(
    *,
    reserve_in: float,
    reserve_out: float,
    amount_in: float,
    fee_bps: float = 30.0,
) -> Optional[Dict[str, float]]:
    """Quote an exact-input swap against a constant-product pool.

    Returns None for invalid reserves/amounts. It does not invent liquidity.
    """

    if reserve_in <= 0 or reserve_out <= 0 or amount_in <= 0:
        return None
    if fee_bps < 0 or fee_bps >= 10_000:
        return None

    fee_multiplier = (10_000.0 - fee_bps) / 10_000.0
    amount_in_after_fee = amount_in * fee_multiplier
    amount_out = (reserve_out * amount_in_after_fee) / (
        reserve_in + amount_in_after_fee
    )
    if amount_out <= 0:
        return None

    spot_price = reserve_out / reserve_in
    execution_price = amount_out / amount_in
    price_impact_pct = abs((spot_price - execution_price) / spot_price) * 100.0
    slippage_pct = max(0.0, price_impact_pct)

    return {
        "amount_out": amount_out,
        "spot_price": spot_price,
        "execution_price": execution_price,
        "price_impact_pct": price_impact_pct,
        "slippage_pct": slippage_pct,
    }


def pool_tvl_usd(
    *,
    reserve0: float,
    reserve1: float,
    price0_usd: float,
    price1_usd: float,
) -> Optional[float]:
    if reserve0 < 0 or reserve1 < 0 or price0_usd < 0 or price1_usd < 0:
        return None
    return reserve0 * price0_usd + reserve1 * price1_usd


def liquidity_change_pct(current: float, previous: float) -> Optional[float]:
    if previous == 0:
        return None
    return ((current - previous) / previous) * 100.0
