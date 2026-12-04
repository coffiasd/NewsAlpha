from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.fixtures import make_price_series
from market_intelligence.price.models import OHLCVSeries
from market_intelligence.price.provider import PriceProvider, StaticPriceProvider
from market_intelligence.price.service import PriceService


class CountingProvider(PriceProvider):
    name = "counting"

    def __init__(self, series: OHLCVSeries) -> None:
        self.series = series
        self.calls = 0

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        self.calls += 1
        await asyncio.sleep(0.01)
        return self.series


@pytest.mark.asyncio
async def test_stale_data_is_flagged() -> None:
    old_end = datetime.now(timezone.utc) - timedelta(days=3)
    series = make_price_series(end_time=old_end)
    service = PriceService(
        Settings(), None, TTLCache(), StaticPriceProvider({"HBAR": series})  # type: ignore[arg-type]
    )
    response = await service.get_token_market_data(token="HBAR")
    assert response.status.value == "success"
    assert response.metadata.stale is True


@pytest.mark.asyncio
async def test_service_single_flight() -> None:
    provider = CountingProvider(make_price_series())
    service = PriceService(Settings(), None, TTLCache(), provider)  # type: ignore[arg-type]

    first, second = await asyncio.gather(
        service.get_token_market_data(token="HBAR"),
        service.get_token_market_data(token="HBAR"),
    )
    assert provider.calls == 1
    assert first.data is not None
    assert second.data is not None


@pytest.mark.asyncio
async def test_empty_candles_is_unavailable() -> None:
    empty = OHLCVSeries(
        token="HBAR", timeframe="1h", source="fixture", candles=[]
    )
    service = PriceService(
        Settings(), None, TTLCache(), StaticPriceProvider({"HBAR": empty})  # type: ignore[arg-type]
    )
    response = await service.get_token_market_data(token="HBAR")
    assert response.status.value == "unavailable"
    assert response.errors[0].code == "no_data"
