"""Deterministic fixtures for tests, examples and offline development.

These are explicitly labeled as fixture data. They are never used by the
default providers and must not be mistaken for live market data.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from .config import Settings
from .global_market.models import GlobalSnapshot, PricePoint
from .global_market.provider import StaticGlobalMarketProvider
from .liquidity.models import (
    AMMSnapshot,
    LiquiditySnapshot,
    MarketType,
    OrderBookLevel,
    OrderBookSnapshot,
)
from .liquidity.provider import StaticLiquidityProvider
from .news.models import NewsDetails, NewsItem
from .news.provider import StaticNewsProvider
from .onchain.models import OnchainSnapshot
from .onchain.provider import StaticOnchainProvider
from .price.models import OHLCVSeries, PriceCandle
from .price.provider import StaticPriceProvider

TIMEFRAME_DELTAS = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "30m": timedelta(minutes=30),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
}


def make_price_series(
    token: str = "HBAR",
    timeframe: str = "1h",
    count: int = 120,
    start_price: float = 0.10,
    step: float = 0.0001,
    end_time: Optional[datetime] = None,
) -> OHLCVSeries:
    delta = TIMEFRAME_DELTAS[timeframe]
    end_time = (end_time or datetime.now(timezone.utc)).replace(
        minute=0, second=0, microsecond=0
    )
    candles: List[PriceCandle] = []
    for index in range(count):
        close_time = end_time - delta * (count - 1 - index)
        open_time = close_time - delta
        close = start_price + step * index + 0.002 * math.sin(index / 5.0)
        open_price = close - step / 2.0
        high = max(open_price, close) + 0.0015
        low = min(open_price, close) - 0.0015
        volume_base = 10_000.0 + (index % 9) * 500.0
        candles.append(
            PriceCandle(
                open_time=open_time,
                close_time=close_time,
                open_usd=round(open_price, 8),
                high_usd=round(high, 8),
                low_usd=round(low, 8),
                close_usd=round(close, 8),
                volume_base=volume_base,
                volume_quote_usd=volume_base * close,
            )
        )
    return OHLCVSeries(
        token=token.upper(),
        timeframe=timeframe,
        quote_currency="USD",
        source="fixture_price",
        candles=candles,
    )


def make_orderbook_snapshot() -> LiquiditySnapshot:
    now = datetime.now(timezone.utc)
    bids = [
        OrderBookLevel(price_usd=0.0990, size_base=100_000, size_usd=9_900),
        OrderBookLevel(price_usd=0.0989, size_base=200_000, size_usd=19_780),
        OrderBookLevel(price_usd=0.0988, size_base=300_000, size_usd=29_640),
    ]
    asks = [
        OrderBookLevel(price_usd=0.0991, size_base=120_000, size_usd=11_892),
        OrderBookLevel(price_usd=0.0992, size_base=180_000, size_usd=17_856),
        OrderBookLevel(price_usd=0.0993, size_base=250_000, size_usd=24_825),
    ]
    return LiquiditySnapshot(
        venue="fixture_cex",
        pair="HBAR/USDT",
        market_type=MarketType.CEX_ORDERBOOK,
        timestamp=now,
        best_bid_usd=bids[0].price_usd,
        best_ask_usd=asks[0].price_usd,
        order_book=OrderBookSnapshot(bids=bids, asks=asks, timestamp=now),
        buy_volume_24h_usd=1_200_000,
        sell_volume_24h_usd=900_000,
        volume_24h_usd=2_100_000,
        available_liquidity_usd=sum(level.size_usd or 0 for level in bids + asks),
        liquidity_change_24h_pct=3.2,
    )


def make_amm_snapshot() -> LiquiditySnapshot:
    now = datetime.now(timezone.utc)
    return LiquiditySnapshot(
        venue="fixture_saucerswap_v2",
        pair="HBAR/USDC",
        market_type=MarketType.AMM,
        timestamp=now,
        pool=AMMSnapshot(
            token_in="HBAR",
            token_out="USDC",
            reserve_in=10_000_000.0,
            reserve_out=1_000_000.0,
            fee_bps=30.0,
            token_in_price_usd=0.1,
            tvl_usd=2_000_000.0,
            volume_24h_usd=500_000.0,
            liquidity_change_24h_pct=1.2,
        ),
        buy_volume_24h_usd=280_000.0,
        sell_volume_24h_usd=220_000.0,
        volume_24h_usd=500_000.0,
        available_liquidity_usd=2_000_000.0,
        liquidity_change_24h_pct=1.2,
    )


def make_onchain_snapshot() -> OnchainSnapshot:
    now = datetime.now(timezone.utc)
    return OnchainSnapshot(
        network="hedera",
        token="HBAR",
        time_range="24h",
        timestamp=now - timedelta(minutes=1),
        total_transfer_count=12_500,
        large_transfer_count=14,
        large_transfer_threshold_usd=100_000,
        large_transfer_volume_token=8_500_000,
        large_transfer_volume_usd=850_000,
        whale_netflow_usd=None,
        dex_buy_volume_usd=420_000,
        dex_sell_volume_usd=310_000,
        active_traders=2_350,
        new_holders=480,
        liquidity_additions_usd=120_000,
        liquidity_removals_usd=45_000,
        lp_liquidity_change_usd=75_000,
        methodology={
            "large_transfer_threshold_usd": 100_000,
            "whale_labels": "not available; transfer direction is not buy/sell",
            "dex_source": "fixture",
        },
    )


def make_global_snapshot(target_token: str = "HBAR") -> GlobalSnapshot:
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    snapshot_time = datetime.now(timezone.utc)
    btc = 90_000.0
    target = 0.10
    btc_points: List[PricePoint] = []
    target_points: List[PricePoint] = []

    for index in range(48):
        ret = 0.0015 * math.sin(index / 4.0) + 0.0008
        btc *= 1.0 + ret
        target *= 1.0 + ret * 1.15
        timestamp = now - timedelta(hours=47 - index)
        btc_points.append(PricePoint(timestamp=timestamp, price_usd=btc))
        target_points.append(PricePoint(timestamp=timestamp, price_usd=target))

    btc_start = btc_points[0].price_usd
    btc_end = btc_points[-1].price_usd
    target_start = target_points[0].price_usd
    target_end = target_points[-1].price_usd

    return GlobalSnapshot(
        source="fixture_global_market",
        timestamp=snapshot_time,
        btc_price_usd=btc_end,
        btc_change_1h_pct=0.12,
        btc_change_24h_pct=((btc_end - btc_start) / btc_start) * 100.0,
        eth_price_usd=3_200.0,
        eth_change_1h_pct=0.08,
        eth_change_24h_pct=1.4,
        total_market_cap_usd=3_200_000_000_000.0,
        total_market_cap_change_24h_pct=1.1,
        btc_dominance_pct=54.2,
        btc_dominance_change_24h_pct=0.15,
        market_volatility_pct=2.4,
        target_token=target_token.upper(),
        target_prices=target_points,
        btc_prices=btc_points,
    )


def make_fixture_news() -> List[NewsItem]:
    now = datetime.now(timezone.utc)
    return [
        NewsItem(
            news_id="eqn_fixture_1",
            title="HBAR ecosystem partnership announced",
            content="A new HBAR ecosystem partnership was announced.",
            source="fixture_news",
            published_at=now - timedelta(minutes=20),
            url="https://example.invalid/news/1",
            related_tokens=["HBAR"],
            related_protocols=["example_protocol"],
            event_type="partnership",
            retrieved_at=now,
            channels=["main"],
        ),
        NewsItem(
            news_id="eqn_fixture_2",
            title="HBAR ecosystem partnership announced",
            content="Duplicate syndicated headline.",
            source="fixture_syndicate",
            published_at=now - timedelta(minutes=25),
            url="https://example.invalid/news/1?utm_source=syndicate",
            related_tokens=["HBAR"],
            related_protocols=[],
            event_type="partnership",
            retrieved_at=now,
            channels=["main"],
        ),
        NewsItem(
            news_id="eqn_fixture_3",
            title="HBAR deposit/withdrawal suspension",
            content="A Korean exchange temporarily suspended HBAR deposits.",
            source="fixture_exchange",
            published_at=now - timedelta(hours=2),
            url="https://example.invalid/news/3",
            related_tokens=["HBAR"],
            related_protocols=[],
            event_type="wallet",
            retrieved_at=now,
            channels=["korea"],
        ),
    ]


def build_fixture_app():
    """MarketIntelligence wired to deterministic fixture providers."""

    from .app import MarketIntelligence

    price = make_price_series()
    news = make_fixture_news()
    details = {
        "eqn_fixture_1": NewsDetails(
            **news[0].model_dump(),
            body="Full fixture article body.",
            source_url="https://example.invalid/source/1",
            images=[],
            telegram=[],
            structured_data={"fixture": True},
            ai=None,
        )
    }

    return MarketIntelligence(
        settings=Settings(),
        news_provider=StaticNewsProvider(news, details),
        price_provider=StaticPriceProvider({"HBAR": price}),
        liquidity_provider=StaticLiquidityProvider({"HBAR": make_orderbook_snapshot()}),
        onchain_provider=StaticOnchainProvider({"HBAR": make_onchain_snapshot()}),
        global_provider=StaticGlobalMarketProvider(
            {"HBAR": make_global_snapshot("HBAR"), "GLOBAL": make_global_snapshot("HBAR")}
        ),
    )
