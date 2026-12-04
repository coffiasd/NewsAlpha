from __future__ import annotations

import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.fixtures import make_amm_snapshot, make_orderbook_snapshot
from market_intelligence.liquidity import amm, orderbook
from market_intelligence.liquidity.models import OrderBookLevel
from market_intelligence.liquidity.provider import StaticLiquidityProvider, StubLiquidityProvider
from market_intelligence.liquidity.service import LiquidityService


def _service(provider) -> LiquidityService:
    return LiquidityService(Settings(), None, TTLCache(), provider)  # type: ignore[arg-type]


def test_spread_depth_and_imbalance() -> None:
    assert orderbook.spread_bps(100, 101) == pytest.approx(99.5025, rel=1e-4)
    assert orderbook.spread_bps(None, 101) is None
    assert orderbook.spread_bps(0, 101) is None

    levels = [
        OrderBookLevel(price_usd=100, size_usd=1_000),
        OrderBookLevel(price_usd=99, size_usd=2_000),
    ]
    assert orderbook.depth_usd(levels) == 3_000
    assert orderbook.order_book_imbalance(3_000, 1_000) == pytest.approx(0.5)
    assert orderbook.order_book_imbalance(None, 1_000) is None


def test_simulate_market_order_walks_levels() -> None:
    asks = [
        OrderBookLevel(price_usd=100, size_usd=1_000),
        OrderBookLevel(price_usd=101, size_usd=2_000),
    ]
    result = orderbook.simulate_market_order(asks, side="buy", trade_size_usd=2_500)
    assert result is not None
    assert result["filled_usd"] == 2_500
    assert result["fully_filled"] == 1.0
    assert result["slippage_pct"] > 0
    assert result["average_price_usd"] > 100


def test_simulate_market_order_partial_fill() -> None:
    asks = [OrderBookLevel(price_usd=100, size_usd=500)]
    result = orderbook.simulate_market_order(asks, side="buy", trade_size_usd=1_000)
    assert result is not None
    assert result["filled_usd"] == 500
    assert result["fully_filled"] == 0.0


def test_constant_product_quote() -> None:
    quote = amm.constant_product_quote(
        reserve_in=1_000_000, reserve_out=2_000_000, amount_in=1_000, fee_bps=30
    )
    assert quote is not None
    assert quote["amount_out"] == pytest.approx(1_992.02, rel=1e-4)
    assert quote["spot_price"] == pytest.approx(2.0)
    assert quote["price_impact_pct"] > 0
    assert amm.constant_product_quote(
        reserve_in=0, reserve_out=1, amount_in=1, fee_bps=30
    ) is None


@pytest.mark.asyncio
async def test_cex_liquidity_service() -> None:
    service = _service(StaticLiquidityProvider({"HBAR": make_orderbook_snapshot()}))
    response = await service.get_market_liquidity(token="HBAR", trade_size_usd=50_000)

    assert response.status.value == "success"
    data = response.data
    assert data is not None
    assert data.market_type.value == "cex_orderbook"
    assert data.best_bid_usd is not None
    assert data.best_ask_usd is not None
    assert data.spread_bps is not None
    assert data.bid_depth_usd is not None
    assert data.ask_depth_usd is not None
    assert data.order_book_imbalance is not None
    assert data.buy_sell_volume_ratio is not None
    assert data.estimated_slippage_pct is not None
    assert data.estimated_slippage_pct > 0
    assert data.pool_reserves is None


@pytest.mark.asyncio
async def test_amm_liquidity_service() -> None:
    service = _service(StaticLiquidityProvider({"HBAR": make_amm_snapshot()}))
    response = await service.get_market_liquidity(token="HBAR", trade_size_usd=1_000)

    assert response.status.value == "success"
    data = response.data
    assert data is not None
    assert data.market_type.value == "amm"
    assert data.best_bid_usd is None
    assert data.best_ask_usd is None
    assert data.order_book_imbalance is None
    assert data.pool_reserves is not None
    assert data.swap_quote is not None
    assert data.estimated_slippage_pct is not None
    assert data.price_impact_pct is not None
    assert data.pool_tvl_usd is not None


@pytest.mark.asyncio
async def test_amm_without_quote_or_price_is_partial() -> None:
    snapshot = make_amm_snapshot()
    assert snapshot.pool is not None
    snapshot.pool.token_in_price_usd = None
    service = _service(StaticLiquidityProvider({"HBAR": snapshot}))
    response = await service.get_market_liquidity(token="HBAR", trade_size_usd=1_000)

    assert response.status.value == "partial"
    assert response.data is not None
    assert response.data.swap_quote is None
    assert any(error.code == "swap_quote_unavailable" for error in response.errors)


@pytest.mark.asyncio
async def test_stub_liquidity_is_unavailable() -> None:
    service = _service(StubLiquidityProvider())
    response = await service.get_market_liquidity(token="HBAR", trade_size_usd=100)
    assert response.status.value == "unavailable"
    assert response.errors[0].code == "provider_not_configured"


@pytest.mark.asyncio
async def test_invalid_trade_size() -> None:
    service = _service(StubLiquidityProvider())
    response = await service.get_market_liquidity(token="HBAR", trade_size_usd=-1)
    assert response.status.value == "error"
