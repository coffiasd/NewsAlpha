"""Regime classification and correlation calculations.

The classifier deliberately requires more than one metric. A single positive
BTC print is not enough to call the whole market risk-on.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from .models import MarketRegime, PricePoint
from ..base import ensure_utc


def pearson_correlation(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    denominator_x = sum((x - mean_x) ** 2 for x in xs) ** 0.5
    denominator_y = sum((y - mean_y) ** 2 for y in ys) ** 0.5
    if denominator_x == 0 or denominator_y == 0:
        return None
    return numerator / (denominator_x * denominator_y)


def align_price_points(
    target: Sequence[PricePoint], btc: Sequence[PricePoint]
) -> Tuple[List[float], List[float], int]:
    """Inner-join two series on exact timestamps (UTC)."""

    btc_by_time = {
        ensure_utc(point.timestamp): point.price_usd
        for point in btc
        if point.price_usd is not None
    }
    target_prices: List[float] = []
    btc_prices: List[float] = []
    for point in sorted(target, key=lambda item: ensure_utc(item.timestamp)):
        btc_price = btc_by_time.get(ensure_utc(point.timestamp))
        if btc_price is None:
            continue
        target_prices.append(point.price_usd)
        btc_prices.append(btc_price)
    return target_prices, btc_prices, len(target_prices)


def calculate_correlation(
    target: Sequence[PricePoint],
    btc: Sequence[PricePoint],
    *,
    min_samples: int = 10,
) -> Tuple[Optional[float], int]:
    target_prices, btc_prices, sample_size = align_price_points(target, btc)
    if sample_size < min_samples:
        return None, sample_size
    return pearson_correlation(target_prices, btc_prices), sample_size


def relative_performance(
    target: Sequence[PricePoint], btc: Sequence[PricePoint]
) -> Optional[float]:
    target_prices, btc_prices, sample_size = align_price_points(target, btc)
    if sample_size < 2:
        return None
    target_start = target_prices[0]
    target_end = target_prices[-1]
    btc_start = btc_prices[0]
    btc_end = btc_prices[-1]
    if target_start <= 0 or btc_start <= 0:
        return None
    target_return = (target_end - target_start) / target_start
    btc_return = (btc_end - btc_start) / btc_start
    return (target_return - btc_return) * 100.0


def classify_regime(
    metrics: Dict[str, Optional[float]],
    *,
    volatility_threshold_pct: float = 5.0,
    neutral_band_pct: float = 0.1,
) -> Tuple[Optional[MarketRegime], List[str], List[str]]:
    """Classify using BTC, ETH and total market cap changes plus volatility."""

    trend_keys = [
        "btc_change_24h_pct",
        "eth_change_24h_pct",
        "total_market_cap_change_24h_pct",
    ]
    available = {
        key: value
        for key, value in metrics.items()
        if key in trend_keys and value is not None
    }
    used = list(available.keys())

    volatility = metrics.get("market_volatility_pct")
    if volatility is not None and volatility >= volatility_threshold_pct:
        if len(available) < 1:
            return (
                None,
                [
                    "high volatility alone is not enough for a regime call; "
                    "need at least one trend metric as well"
                ],
                ["market_volatility_pct"],
            )
        used.append("market_volatility_pct")
        reasons = [f"{key}={value:.2f}%" for key, value in sorted(available.items())]
        reasons.append(
            f"market_volatility_pct={volatility:.2f}% is at or above "
            f"{volatility_threshold_pct:.2f}%"
        )
        return MarketRegime.HIGH_VOLATILITY, reasons, used

    if len(available) < 2:
        return (
            None,
            [
                "insufficient independent metrics for a regime call; "
                f"need at least 2, got {len(available)}"
            ],
            used,
        )

    if volatility is not None:
        used.append("market_volatility_pct")

    bullish = sum(1 for value in available.values() if value > neutral_band_pct)
    bearish = sum(1 for value in available.values() if value < -neutral_band_pct)
    reasons = [
        f"{key}={value:.2f}%" for key, value in sorted(available.items())
    ]
    if volatility is not None:
        reasons.append(f"market_volatility_pct={volatility:.2f}%")

    if bullish >= 2 and bearish == 0:
        return MarketRegime.RISK_ON, reasons, used
    if bearish >= 2 and bullish == 0:
        return MarketRegime.RISK_OFF, reasons, used
    return MarketRegime.NEUTRAL, reasons, used
