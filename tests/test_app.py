from __future__ import annotations

import pytest

from market_intelligence.app import MarketIntelligence
from market_intelligence.config import Settings
from market_intelligence.fixtures import build_fixture_app


@pytest.mark.asyncio
async def test_default_app_stubs_return_unavailable() -> None:
    app = MarketIntelligence(settings=Settings())
    response = await app.call_tool("get_token_market_data", token="HBAR")
    assert response.status.value == "unavailable"
    assert response.errors[0].code == "provider_not_configured"
    await app.close()


@pytest.mark.asyncio
async def test_fixture_app_all_dimensions() -> None:
    app = build_fixture_app()

    news = await app.call_tool("get_recent_crypto_news", token="HBAR", time_range="24h")
    details = await app.call_tool("get_news_details", news_id="eqn_fixture_1")
    price = await app.call_tool("get_token_market_data", token="HBAR")
    liquidity = await app.call_tool("get_market_liquidity", token="HBAR", trade_size_usd=50_000)
    onchain = await app.call_tool("get_token_onchain_activity", token="HBAR")
    regime = await app.call_tool("get_global_market_regime", target_token="HBAR")

    assert news.status.value == "success"
    assert details.status.value == "success"
    assert price.status.value == "success"
    assert liquidity.status.value == "success"
    assert onchain.status.value == "partial"
    assert regime.status.value == "success"

    await app.close()
