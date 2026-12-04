from __future__ import annotations

import os

import pytest

from market_intelligence.app import MarketIntelligence

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_TESTS") != "1",
    reason="set RUN_LIVE_TESTS=1 to call the real EQN News API",
)


@pytest.mark.asyncio
async def test_eqn_live_news_and_details() -> None:
    async with MarketIntelligence() as app:
        listing = await app.call_tool(
            "get_recent_crypto_news", token="HBAR", time_range="30d", limit=3
        )
        assert listing.status.value in {"success", "partial"}
        assert listing.data is not None

        if listing.data.items:
            details = await app.call_tool(
                "get_news_details", news_id=listing.data.items[0].news_id
            )
            assert details.status.value in {"success", "partial"}

        price = await app.call_tool(
            "get_token_market_data", token="HBAR", timeframe="1h", lookback="24h"
        )
        assert price.status.value in {"success", "partial"}
        assert price.data is not None
        assert price.data.current_price_usd is not None

        liquidity = await app.call_tool(
            "get_market_liquidity", token="HBAR", trade_size_usd=5
        )
        assert liquidity.status.value in {"success", "partial"}
        assert liquidity.data is not None

        onchain = await app.call_tool(
            "get_token_onchain_activity", token="HBAR", time_range="1h"
        )
        assert onchain.status.value in {"success", "partial"}
        assert onchain.data is not None
