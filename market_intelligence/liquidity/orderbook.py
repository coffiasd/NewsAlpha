"""Order book calculations.

These helpers never assume an AMM has an order book; they only operate on
actual bid/ask levels supplied by a provider.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from .models import OrderBookLevel


def spread_bps(best_bid: Optional[float], best_ask: Optional[float]) -> Optional[float]:
    if best_bid is None or best_ask is None or best_bid <= 0 or best_ask <= 0:
        return None
    midpoint = (best_bid + best_ask) / 2.0
    if midpoint <= 0:
        return None
    return ((best_ask - best_bid) / midpoint) * 10_000.0


def level_size_usd(level: OrderBookLevel) -> Optional[float]:
    if level.size_usd is not None:
        return max(0.0, level.size_usd)
    if level.size_base is not None and level.price_usd > 0:
        return max(0.0, level.size_base * level.price_usd)
    return None


def depth_usd(levels: Sequence[OrderBookLevel]) -> Optional[float]:
    if not levels:
        return None
    total = 0.0
    for level in levels:
        size = level_size_usd(level)
        if size is None:
            return None
        total += size
    return total


def order_book_imbalance(
    bid_depth_usd: Optional[float], ask_depth_usd: Optional[float]
) -> Optional[float]:
    if bid_depth_usd is None or ask_depth_usd is None:
        return None
    total = bid_depth_usd + ask_depth_usd
    if total <= 0:
        return None
    return (bid_depth_usd - ask_depth_usd) / total


def simulate_market_order(
    levels: Sequence[OrderBookLevel],
    *,
    side: str,
    trade_size_usd: float,
) -> Optional[Dict[str, float]]:
    """Walk real book levels to estimate execution.

    Returns None when the book has no usable levels or size information.
    A partial fill is reported with fully_filled=0; no liquidity is invented.
    """

    if side not in {"buy", "sell"}:
        raise ValueError("side must be 'buy' or 'sell'")
    if trade_size_usd <= 0:
        raise ValueError("trade_size_usd must be positive")
    if not levels:
        return None

    levels = sorted(levels, key=lambda level: level.price_usd, reverse=(side == "sell"))

    remaining = trade_size_usd
    filled_usd = 0.0
    base_filled = 0.0

    for level in levels:
        if remaining <= 0:
            break
        size_usd = level_size_usd(level)
        if size_usd is None or size_usd <= 0 or level.price_usd <= 0:
            continue
        take = min(remaining, size_usd)
        filled_usd += take
        base_filled += take / level.price_usd
        remaining -= take

    if filled_usd <= 0 or base_filled <= 0:
        return None

    average_price = filled_usd / base_filled
    best_price = levels[0].price_usd
    if average_price is None or best_price <= 0:
        return None

    if side == "buy":
        slippage_pct = ((average_price - best_price) / best_price) * 100.0
    else:
        slippage_pct = ((best_price - average_price) / best_price) * 100.0

    return {
        "average_price_usd": average_price,
        "best_price_usd": best_price,
        "filled_usd": filled_usd,
        "slippage_pct": max(0.0, slippage_pct),
        "fully_filled": 1.0 if remaining <= 1e-9 else 0.0,
    }
