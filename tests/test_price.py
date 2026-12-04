from __future__ import annotations

import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.fixtures import make_price_series
from market_intelligence.price.provider import StaticPriceProvider, StubPriceProvider
from market_intelligence.price.service import PriceService


def _service(provider, settings: Settings | None = None) -> PriceService:
    settings = settings or Settings()
    return PriceService(settings, http=None, cache=TTLCache(), provider=provider)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_token_market_data_success() -> None:
    series = make_price_series()
    service = _service(StaticPriceProvider({"HBAR": series}))

    response = await service.get_token_market_data(token="HBAR", timeframe="1h", lookback="24h")

    assert response.status.value == "success"
    assert response.data is not None
    assert response.data.current_price_usd == pytest.approx(series.candles[-1].close_usd)
    assert response.data.change_1h_pct is not None
    assert response.data.change_4h_pct is not None
    assert response.data.change_24h_pct is not None
    assert response.data.high_24h_usd is not None
    assert response.data.low_24h_usd is not None
    assert response.data.volume_24h_usd is not None
    assert response.data.volume_change_24h_pct is not None
    assert response.data.rsi_14 is not None
    assert response.data.ema_20_usd is not None
    assert response.data.ema_50_usd is not None
    assert response.data.atr_14_usd is not None
    assert response.data.vwap_usd is not None
    assert response.data.ohlcv is None


@pytest.mark.asyncio
async def test_token_market_data_include_ohlcv() -> None:
    series = make_price_series()
    service = _service(StaticPriceProvider({"HBAR": series}))

    response = await service.get_token_market_data(
        token="HBAR", timeframe="1h", lookback="24h", include_ohlcv=True
    )
    assert response.status.value == "success"
    assert response.data is not None
    assert response.data.ohlcv is not None
    assert len(response.data.ohlcv) == len(series.candles)


@pytest.mark.asyncio
async def test_insufficient_history_is_partial() -> None:
    series = make_price_series(count=5)
    service = _service(StaticPriceProvider({"HBAR": series}))

    response = await service.get_token_market_data(token="HBAR", timeframe="1h", lookback="24h")
    assert response.status.value == "partial"
    assert response.data is not None
    assert response.data.current_price_usd is not None
    assert response.data.ema_50_usd is None
    assert any(error.code.startswith("metric_unavailable") for error in response.errors)


@pytest.mark.asyncio
async def test_stub_provider_is_unavailable() -> None:
    service = _service(StubPriceProvider())
    response = await service.get_token_market_data(token="HBAR")
    assert response.status.value == "unavailable"
    assert response.errors[0].code == "provider_not_configured"


@pytest.mark.asyncio
async def test_invalid_inputs() -> None:
    service = _service(StubPriceProvider())
    assert (await service.get_token_market_data(token="")).status.value == "error"
    assert (
        await service.get_token_market_data(token="HBAR", timeframe="2h")
    ).status.value == "error"
    assert (
        await service.get_token_market_data(token="HBAR", lookback="later")
    ).status.value == "error"


@pytest.mark.asyncio
async def test_price_cache_hit() -> None:
    series = make_price_series()
    service = _service(StaticPriceProvider({"HBAR": series}))

    first = await service.get_token_market_data(token="HBAR")
    second = await service.get_token_market_data(token="HBAR")
    assert first.metadata.extra["cache_hit"] is False
    assert second.metadata.extra["cache_hit"] is True
