from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.fixtures import make_price_series
from market_intelligence.global_market.models import MarketRegime
from market_intelligence.global_market.provider import CoinGeckoGlobalMarketProvider
from market_intelligence.global_market.service import GlobalMarketService
from market_intelligence.http.client import HttpClient
from market_intelligence.price.provider import StaticPriceProvider


def _client(handler) -> HttpClient:
    return HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=0,
        backoff_base_seconds=0,
    )


@pytest.mark.asyncio
async def test_coingecko_global_provider_and_regime() -> None:
    now = datetime.now(timezone.utc)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/global"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "total_market_cap": {"usd": 3_200_000_000_000},
                        "market_cap_change_percentage_24h_usd": 1.25,
                        "market_cap_percentage": {"btc": 54.0},
                        "updated_at": int(now.timestamp()),
                    }
                },
            )
        if request.url.path.endswith("/coins/markets"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "bitcoin",
                        "current_price": 90_000,
                        "price_change_percentage_1h_in_currency": 0.2,
                        "price_change_percentage_24h_in_currency": 2.1,
                    },
                    {
                        "id": "ethereum",
                        "current_price": 3_200,
                        "price_change_percentage_1h_in_currency": 0.1,
                        "price_change_percentage_24h_in_currency": 1.4,
                    },
                ],
            )
        return httpx.Response(404)

    history = StaticPriceProvider(
        {
            "BTC": make_price_series(token="BTC", count=30, start_price=90_000, step=10),
            "HBAR": make_price_series(token="HBAR", count=30),
        }
    )
    settings = Settings(coingecko_base_url="https://cg.test")
    http = _client(handler)
    provider = CoinGeckoGlobalMarketProvider(settings, http, history_provider=history)

    snapshot = await provider.get_global_snapshot(
        target_token="HBAR", time_range="24h"
    )
    assert snapshot.source == "coingecko"
    assert snapshot.btc_price_usd == 90_000
    assert snapshot.eth_price_usd == 3_200
    assert snapshot.total_market_cap_usd == 3_200_000_000_000
    assert snapshot.btc_dominance_pct == 54.0
    assert snapshot.market_volatility_pct is not None
    assert len(snapshot.btc_prices) == 30
    assert len(snapshot.target_prices) == 30

    service = GlobalMarketService(settings, http, TTLCache(), provider)
    response = await service.get_global_market_regime(
        target_token="HBAR", time_range="24h"
    )
    assert response.status.value in {"success", "partial"}
    data = response.data
    assert data is not None
    assert data.target_btc_correlation is not None
    assert data.correlation_sample_size and data.correlation_sample_size >= 20
    assert data.regime in {
        MarketRegime.RISK_ON,
        MarketRegime.NEUTRAL,
        MarketRegime.HIGH_VOLATILITY,
    }
    await http.close()
