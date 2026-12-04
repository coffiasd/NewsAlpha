from __future__ import annotations

import pytest
from pydantic import ValidationError

from market_intelligence.fixtures import build_fixture_app
from market_intelligence.tools.registry import GetTokenMarketDataInput


@pytest.mark.asyncio
async def test_registry_lists_all_tools() -> None:
    app = build_fixture_app()
    names = app.registry.names()
    assert names == [
        "get_recent_crypto_news",
        "get_news_details",
        "get_token_market_data",
        "get_market_liquidity",
        "get_token_onchain_activity",
        "get_global_market_regime",
    ]

    schemas = app.openai_tools()
    assert len(schemas) == 6
    assert all(schema["type"] == "function" for schema in schemas)
    assert all("parameters" in schema["function"] for schema in schemas)
    await app.close()


@pytest.mark.asyncio
async def test_registry_calls_tool_by_name() -> None:
    app = build_fixture_app()
    response = await app.call_tool(
        "get_token_market_data", token="HBAR", timeframe="1h", lookback="24h"
    )
    assert response.tool == "get_token_market_data"
    assert response.status.value == "success"
    await app.close()


@pytest.mark.asyncio
async def test_registry_invalid_arguments() -> None:
    app = build_fixture_app()
    response = await app.call_tool("get_recent_crypto_news", limit=0)
    assert response.status.value == "error"
    assert response.errors[0].code == "invalid_arguments"
    await app.close()


@pytest.mark.asyncio
async def test_registry_unknown_tool() -> None:
    app = build_fixture_app()
    response = await app.call_tool("does_not_exist")
    assert response.status.value == "error"
    assert response.errors[0].code == "unknown_tool"
    await app.close()


def test_timeframe_validation() -> None:
    with pytest.raises(ValidationError):
        GetTokenMarketDataInput(token="HBAR", timeframe="2h")


@pytest.mark.asyncio
async def test_langchain_adapter_is_optional() -> None:
    pytest.importorskip("langchain_core")
    app = build_fixture_app()
    tools = app.langchain_tools()
    assert len(tools) == 6
    await app.close()
