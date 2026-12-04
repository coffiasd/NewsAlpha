"""Local technical indicator calculations.

All functions return None when there is not enough data. They never fill
missing values with zero or a synthetic value.
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from .models import PriceCandle


def sma(values: Sequence[float], period: int) -> Optional[float]:
    if period <= 0 or len(values) < period:
        return None
    window = list(values[-period:])
    return sum(window) / period


def ema(values: Sequence[float], period: int) -> Optional[float]:
    if period <= 0 or len(values) < period:
        return None
    seed = sum(values[:period]) / period
    multiplier = 2.0 / (period + 1.0)
    result = seed
    for value in values[period:]:
        result = (value - result) * multiplier + result
    return result


def rsi(closes: Sequence[float], period: int = 14) -> Optional[float]:
    if period <= 0 or len(closes) < period + 1:
        return None

    gains: List[float] = []
    losses: List[float] = []
    for index in range(1, period + 1):
        change = closes[index] - closes[index - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    for index in range(period + 1, len(closes)):
        change = closes[index] - closes[index - 1]
        gain = max(change, 0.0)
        loss = max(-change, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period

    if avg_loss == 0:
        return 100.0
    if avg_gain == 0:
        return 0.0
    relative_strength = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + relative_strength))


def true_ranges(candles: Sequence[PriceCandle]) -> List[float]:
    ranges: List[float] = []
    previous_close: Optional[float] = None
    for candle in candles:
        if previous_close is None:
            ranges.append(candle.high_usd - candle.low_usd)
        else:
            ranges.append(
                max(
                    candle.high_usd - candle.low_usd,
                    abs(candle.high_usd - previous_close),
                    abs(candle.low_usd - previous_close),
                )
            )
        previous_close = candle.close_usd
    return ranges


def atr(candles: Sequence[PriceCandle], period: int = 14) -> Optional[float]:
    if period <= 0 or len(candles) < period + 1:
        return None
    ranges = true_ranges(candles)
    if len(ranges) < period:
        return None
    result = sum(ranges[:period]) / period
    for value in ranges[period:]:
        result = (result * (period - 1) + value) / period
    return result


def vwap(candles: Sequence[PriceCandle]) -> Optional[float]:
    if not candles:
        return None
    total_notional = 0.0
    total_volume = 0.0
    for candle in candles:
        volume = candle.volume_base
        if volume is None or volume <= 0:
            continue
        typical_price = (candle.high_usd + candle.low_usd + candle.close_usd) / 3.0
        total_notional += typical_price * volume
        total_volume += volume
    if total_volume <= 0:
        return None
    return total_notional / total_volume


def pct_change(current: float, previous: float) -> Optional[float]:
    if previous == 0:
        return None
    return ((current - previous) / previous) * 100.0
