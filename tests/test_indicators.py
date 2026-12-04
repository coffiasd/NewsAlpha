from __future__ import annotations

from datetime import datetime, timezone

import pytest

from market_intelligence.price import indicators
from market_intelligence.price.models import PriceCandle


def _candle(high: float, low: float, close: float) -> PriceCandle:
    now = datetime.now(timezone.utc)
    return PriceCandle(
        open_time=now,
        close_time=now,
        open_usd=close,
        high_usd=high,
        low_usd=low,
        close_usd=close,
        volume_base=10.0,
        volume_quote_usd=10.0 * close,
    )


def test_sma_ema() -> None:
    assert indicators.sma([1, 2, 3, 4, 5], 3) == 4
    assert indicators.sma([1, 2], 3) is None
    assert indicators.ema([1, 2, 3, 4, 5], 3) == 4
    assert indicators.ema([1, 2], 3) is None


def test_rsi_all_gains_is_100() -> None:
    assert indicators.rsi(list(range(1, 30)), 14) == 100.0
    assert indicators.rsi([1, 2, 3], 14) is None


def test_atr_constant_range() -> None:
    candles = [_candle(high=12, low=10, close=11) for _ in range(20)]
    assert indicators.atr(candles, 14) == pytest.approx(2.0)
    assert indicators.atr(candles[:5], 14) is None


def test_vwap() -> None:
    candles = [
        _candle(high=10, low=10, close=10),
        _candle(high=20, low=20, close=20),
    ]
    # Both candles have the same volume, so VWAP is their typical-price mean.
    assert indicators.vwap(candles) == pytest.approx(15.0)
    assert indicators.vwap([]) is None


def test_pct_change() -> None:
    assert indicators.pct_change(110, 100) == pytest.approx(10.0)
    assert indicators.pct_change(110, 0) is None
