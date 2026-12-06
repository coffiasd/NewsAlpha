from __future__ import annotations

import httpx
import pytest

from market_intelligence.config import Settings
from market_intelligence.errors import ProviderError
from market_intelligence.http.client import HttpClient
from market_intelligence.liquidity.models import MarketType
from market_intelligence.liquidity.uniswap_v3 import (
    Q96,
    UniswapV3LiquidityProvider,
    encode_quote_exact_input_single,
    sqrt_price_x96_to_price,
)

WBTC = "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599"
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
POOL = "0x99ac8cA7087fA4A2A1FB6357269965A2014ABc35"
QUOTER = "0x61fFE014bA17989E743c5F6cB21bF9697530B21e"


def _word(value: int) -> str:
    return f"{value:064x}"


def _address(value: str) -> str:
    return value.lower().replace("0x", "").rjust(64, "0")


def _client(handler) -> HttpClient:
    return HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=0,
        backoff_base_seconds=0,
    )


def test_sqrt_price_conversion() -> None:
    # sqrtPriceX96 = 20 * 2^96 -> raw 400; 8 vs 6 decimals -> $40,000.
    assert sqrt_price_x96_to_price(20 * Q96, 8, 6) == pytest.approx(40_000.0)


def test_quote_encoding_has_selector_and_words() -> None:
    data = encode_quote_exact_input_single(WBTC, USDC, 2_500_000, 3000)
    assert data.startswith("0xc6a5026a")
    body = data[10:]
    assert len(body) == 64 * 5
    assert int(body[64:128], 16) == int(USDC, 16)
    assert int(body[128:192], 16) == 2_500_000


@pytest.mark.asyncio
async def test_uniswap_v3_provider_reads_pool_and_quotes() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = request.content.decode()
        import json

        body = json.loads(payload)
        to = body["params"][0]["to"].lower()
        data = body["params"][0]["data"]
        calls.append(data[:10])

        if to == POOL.lower() and data.startswith("0x0dfe1681"):
            result = _address(WBTC)
        elif to == POOL.lower() and data.startswith("0xd21220a7"):
            result = _address(USDC)
        elif to == WBTC.lower() and data.startswith("0x313ce567"):
            result = _word(8)
        elif to == USDC.lower() and data.startswith("0x313ce567"):
            result = _word(6)
        elif to == POOL.lower() and data.startswith("0x3850c7bd"):
            result = _word(20 * Q96) + _word(0) * 6
        elif to == POOL.lower() and data.startswith("0x1a686502"):
            result = _word(10**18)
        elif to == WBTC.lower() and data.startswith("0x70a08231"):
            result = _word(100 * 10**8)
        elif to == USDC.lower() and data.startswith("0x70a08231"):
            result = _word(4_000_000 * 10**6)
        elif to == QUOTER.lower() and data.startswith("0xc6a5026a"):
            # $1,000 at $40k = 0.025 WBTC -> 999 USDC (0.1% impact).
            result = _word(999 * 10**6) + _word(0) * 3
        else:  # pragma: no cover - surfaces unexpected calls
            return httpx.Response(500, json={"error": "unexpected call"})

        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "result": "0x" + result}
        )

    settings = Settings(
        uniswap_rpc_url="https://rpc.test",
        uniswap_pool_address=POOL,
        uniswap_quoter_address=QUOTER,
        uniswap_wbtc_address=WBTC,
        uniswap_usdc_address=USDC,
        uniswap_fee=3000,
    )
    http = _client(handler)
    provider = UniswapV3LiquidityProvider(settings, http)

    snapshot = await provider.get_liquidity(
        token="BTC", trade_size_usd=1000.0, venue=None
    )

    assert snapshot.venue == "uniswap_v3_mainnet"
    assert snapshot.market_type == MarketType.AMM
    assert snapshot.pair == "WBTC/USDC"
    assert snapshot.pool is not None
    assert snapshot.pool.token_in_price_usd == pytest.approx(40_000.0)
    assert snapshot.pool.reserve_in == pytest.approx(100.0)
    assert snapshot.pool.reserve_out == pytest.approx(4_000_000.0)
    assert snapshot.pool.tvl_usd == pytest.approx(8_000_000.0)
    assert snapshot.quote is not None
    assert snapshot.quote.amount_in == pytest.approx(0.025)
    assert snapshot.quote.amount_out == pytest.approx(999.0)
    assert snapshot.quote.price_impact_pct == pytest.approx(-0.1)
    assert snapshot.quote.slippage_pct == pytest.approx(0.1)
    assert "0xc6a5026a" in calls
    await http.close()


@pytest.mark.asyncio
async def test_uniswap_v3_provider_rejects_other_tokens() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        return httpx.Response(500)

    http = _client(handler)
    provider = UniswapV3LiquidityProvider(Settings(), http)

    with pytest.raises(ProviderError) as exc:
        await provider.get_liquidity(token="HBAR", trade_size_usd=10.0, venue=None)
    assert exc.value.code == "no_data"
    await http.close()
