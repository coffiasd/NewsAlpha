from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.http.client import HttpClient
from market_intelligence.liquidity.binance import BinanceLiquidityProvider
from market_intelligence.liquidity.saucerswap import SaucerSwapLiquidityProvider
from market_intelligence.liquidity.service import LiquidityService


def _client(handler) -> HttpClient:
    return HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=0,
        backoff_base_seconds=0,
    )


def _depth() -> dict:
    return {
        "lastUpdateId": 1,
        "bids": [["0.1000", "1000"], ["0.0999", "2000"]],
        "asks": [["0.1001", "1500"], ["0.1002", "2500"]],
    }


def _ticker() -> dict:
    return {
        "symbol": "HBARUSDT",
        "quoteVolume": "1000000",
        "volume": "10000000",
        "bidPrice": "0.1000",
        "askPrice": "0.1001",
        "closeTime": int(datetime.now(timezone.utc).timestamp() * 1000),
    }


def _klines() -> list:
    return [
        [
            1700000000000,
            "0.1",
            "0.11",
            "0.09",
            "0.10",
            "1000",
            1700003599999,
            "500000",
            10,
            "400000",
            "200000",
            "0",
        ]
    ] * 24


@pytest.mark.asyncio
async def test_binance_liquidity_provider() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/depth"):
            return httpx.Response(200, json=_depth())
        if request.url.path.endswith("/ticker/24hr"):
            return httpx.Response(200, json=_ticker())
        if request.url.path.endswith("/klines"):
            return httpx.Response(200, json=_klines())
        return httpx.Response(404)

    settings = Settings(binance_base_url="https://binance.test")
    http = _client(handler)
    provider = BinanceLiquidityProvider(settings, http)
    snapshot = await provider.get_liquidity(
        token="HBAR", trade_size_usd=150.0, venue=None
    )

    assert snapshot.market_type.value == "cex_orderbook"
    assert snapshot.venue == "binance_spot"
    assert snapshot.best_bid_usd == 0.1
    assert snapshot.best_ask_usd == 0.1001
    assert snapshot.buy_volume_24h_usd == pytest.approx(200000 * 24)
    assert snapshot.sell_volume_24h_usd == pytest.approx((500000 - 200000) * 24)
    assert snapshot.volume_24h_usd == pytest.approx(500000 * 24)
    assert snapshot.order_book is not None
    assert len(snapshot.order_book.bids) == 2
    await http.close()


@pytest.mark.asyncio
async def test_liquidity_service_computes_spread_and_slippage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/depth"):
            return httpx.Response(200, json=_depth())
        if request.url.path.endswith("/ticker/24hr"):
            return httpx.Response(200, json=_ticker())
        if request.url.path.endswith("/klines"):
            return httpx.Response(200, json=_klines())
        return httpx.Response(404)

    settings = Settings(binance_base_url="https://binance.test")
    http = _client(handler)
    provider = BinanceLiquidityProvider(settings, http)
    service = LiquidityService(settings, http, TTLCache(), provider)

    response = await service.get_market_liquidity(
        token="HBAR", trade_size_usd=150.0
    )
    assert response.status.value == "success"
    data = response.data
    assert data is not None
    assert data.spread_bps == pytest.approx((0.0001 / 0.10005) * 10000, rel=1e-4)
    assert data.bid_depth_usd == pytest.approx(1000 * 0.1 + 2000 * 0.0999)
    assert data.ask_depth_usd == pytest.approx(1500 * 0.1001 + 2500 * 0.1002)
    assert data.order_book_imbalance is not None
    assert data.estimated_slippage_pct is not None
    await http.close()


def _saucer_pool() -> dict:
    return {
        "id": 91,
        "contractId": "0.0.9283328",
        "tokenA": {
            "id": "0.0.5449",
            "name": "USD Coin",
            "decimals": 6,
            "priceUsd": 1.0,
            "symbol": "USDC",
            "dueDiligenceComplete": 1,
        },
        "tokenB": {
            "id": "0.0.15058",
            "name": "WHBAR",
            "decimals": 8,
            "priceUsd": 0.05,
            "symbol": "HBAR",
            "dueDiligenceComplete": 1,
        },
        "amountA": "29033502112",
        "amountB": "786852517154",
        "fee": 3000,
        "liquidity": "120043203390",
        "inTopPools": True,
    }


@pytest.mark.asyncio
async def test_saucerswap_liquidity_provider_uses_real_quote() -> None:
    calls = {"pools": 0, "rpc": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/v2/pools"):
            calls["pools"] += 1
            return httpx.Response(200, json=[_saucer_pool()])
        if request.url.path == "/" or request.url.path.endswith("/api"):
            calls["rpc"] += 1
            # quoteExactInput returns (uint256, uint160[], uint32[], uint256);
            # word 0 is the amount out (5 USDC = 5_000_000 base units).
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": "0x"
                    + f"{5_000_000:064x}"
                    + f"{0:064x}"
                    + f"{0:064x}"
                    + f"{0:064x}",
                },
            )
        return httpx.Response(404)

    settings = Settings(
        saucerswap_api_url="https://saucerswap.test",
        saucerswap_quoter_contract_id="0.0.1390002",
        hedera_rpc_url="https://rpc.test/api",
    )
    http = _client(handler)
    provider = SaucerSwapLiquidityProvider(settings, http)
    snapshot = await provider.get_liquidity(
        token="HBAR", trade_size_usd=5.0, venue=None
    )

    assert calls == {"pools": 1, "rpc": 1}
    assert snapshot.market_type.value == "amm"
    assert snapshot.best_bid_usd is None
    assert snapshot.best_ask_usd is None
    assert snapshot.pool is not None
    assert snapshot.pool.reserve_in == pytest.approx(7868.52517154)
    assert snapshot.quote is not None
    assert snapshot.quote.amount_out == pytest.approx(5.0)
    assert snapshot.quote.slippage_pct == pytest.approx(0.0)
    await http.close()
