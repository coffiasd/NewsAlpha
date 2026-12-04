from __future__ import annotations

import httpx
import pytest

from market_intelligence.config import Settings
from market_intelligence.errors import ProviderError
from market_intelligence.http.client import HttpClient
from market_intelligence.price.models import OHLCVSeries
from market_intelligence.price.provider import (
    BinancePriceProvider,
    FallbackPriceProvider,
    KrakenPriceProvider,
    OKXPriceProvider,
    PriceProvider,
)


def _client(handler) -> HttpClient:
    return HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=0,
        backoff_base_seconds=0,
    )


@pytest.mark.asyncio
async def test_binance_klines_normalization() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["symbol"] = request.url.params.get("symbol")
        seen["interval"] = request.url.params.get("interval")
        return httpx.Response(
            200,
            json=[
                [1700000000000, "1.0", "2.0", "0.5", "1.5", "100", 1700003599999, "150", 10, "60", "90", "0"],
                [1700003600000, "1.5", "2.5", "1.0", "2.0", "200", 1700007199999, "400", 20, "100", "200", "0"],
            ],
        )

    settings = Settings(binance_base_url="https://binance.test")
    http = _client(handler)
    provider = BinancePriceProvider(settings, http)
    series = await provider.get_ohlcv(token="HBAR", timeframe="1h", limit=2)

    assert seen == {"symbol": "HBARUSDT", "interval": "1h"}
    assert series.source == "binance"
    assert series.quote_currency == "USDT"
    assert len(series.candles) == 2
    assert series.candles[0].open_usd == 1.0
    assert series.candles[0].volume_quote_usd == 150
    assert series.candles[1].close_usd == 2.0
    await http.close()


@pytest.mark.asyncio
async def test_binance_empty_is_no_data() -> None:
    settings = Settings(binance_base_url="https://binance.test")
    http = _client(lambda request: httpx.Response(200, json=[]))
    provider = BinancePriceProvider(settings, http)
    with pytest.raises(ProviderError) as exc_info:
        await provider.get_ohlcv(token="HBAR", timeframe="1h", limit=10)
    assert exc_info.value.code == "no_data"
    await http.close()


@pytest.mark.asyncio
async def test_okx_candles_normalization_and_reverse() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "code": "0",
                "msg": "",
                "data": [
                    # newest first
                    ["1700003600000", "1.5", "2.5", "1.0", "2.0", "200", "300", "400", "1"],
                    ["1700000000000", "1.0", "2.0", "0.5", "1.5", "100", "150", "150", "1"],
                ],
            },
        )

    settings = Settings(okx_base_url="https://okx.test")
    http = _client(handler)
    provider = OKXPriceProvider(settings, http)
    series = await provider.get_ohlcv(token="HBAR", timeframe="1h", limit=2)

    assert series.source == "okx"
    assert series.candles[0].open_time < series.candles[1].open_time
    assert series.candles[0].close_usd == 1.5
    await http.close()


@pytest.mark.asyncio
async def test_kraken_ohlc_normalization() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "error": [],
                "result": {
                    "HBARUSD": [
                        [1700000000, "1.0", "2.0", "0.5", "1.5", "1.2", "100", 10],
                        [1700003600, "1.5", "2.5", "1.0", "2.0", "1.8", "200", 20],
                    ],
                    "last": 1700003600,
                },
            },
        )

    settings = Settings()
    http = _client(handler)
    provider = KrakenPriceProvider(settings, http)
    series = await provider.get_ohlcv(token="HBAR", timeframe="1h", limit=2)

    assert series.source == "kraken"
    assert series.quote_currency == "USD"
    assert series.candles[0].volume_quote_usd == pytest.approx(120.0)
    await http.close()


class FailingProvider(PriceProvider):
    name = "failing"

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        raise ProviderError("http_error", "blocked", source=self.name, status_code=451)


class WorkingProvider(PriceProvider):
    name = "working"

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        return OHLCVSeries(
            token=token.upper(),
            timeframe=timeframe,
            quote_currency="USD",
            source=self.name,
            candles=[],
        )


@pytest.mark.asyncio
async def test_fallback_provider_uses_next_source() -> None:
    fallback = FallbackPriceProvider([FailingProvider(), WorkingProvider()])
    series = await fallback.get_ohlcv(token="HBAR", timeframe="1h", limit=10)
    assert series.source == "working"


@pytest.mark.asyncio
async def test_fallback_all_fail() -> None:
    fallback = FallbackPriceProvider([FailingProvider()])
    with pytest.raises(ProviderError) as exc_info:
        await fallback.get_ohlcv(token="HBAR", timeframe="1h", limit=10)
    assert exc_info.value.code == "no_data"
    assert "blocked" in exc_info.value.message
