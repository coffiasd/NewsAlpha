from __future__ import annotations

import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.fixtures import make_price_series
from market_intelligence.price.provider import StaticPriceProvider
from market_intelligence.price.service import PriceService


@pytest.mark.asyncio
async def test_coarse_timeframe_does_not_fake_1h_change() -> None:
    series = make_price_series(timeframe="4h", count=120)
    service = PriceService(
        Settings(), None, TTLCache(), StaticPriceProvider({"HBAR": series})  # type: ignore[arg-type]
    )
    response = await service.get_token_market_data(
        token="HBAR", timeframe="4h", lookback="24h"
    )
    assert response.status.value == "partial"
    assert response.data is not None
    assert response.data.change_1h_pct is None
    assert response.data.change_4h_pct is not None
    assert response.data.change_24h_pct is not None
    assert any(
        error.code == "metric_unavailable_change_1h" for error in response.errors
    )
