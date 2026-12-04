"""Liquidity & order-flow models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class MarketType(str, Enum):
    CEX_ORDERBOOK = "cex_orderbook"
    AMM = "amm"


class OrderBookLevel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price_usd: float
    size_base: Optional[float] = None
    size_usd: Optional[float] = None


class OrderBookSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bids: List[OrderBookLevel] = Field(default_factory=list)
    asks: List[OrderBookLevel] = Field(default_factory=list)
    timestamp: Optional[datetime] = None


class SwapQuote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_in: str
    token_out: str
    amount_in: float
    amount_out: float
    execution_price: Optional[float] = None
    price_impact_pct: Optional[float] = None
    slippage_pct: Optional[float] = None


class PoolReserves(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token0: str
    token1: str
    reserve0: float
    reserve1: float


class AMMSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_in: str
    token_out: str
    reserve_in: float
    reserve_out: float
    fee_bps: float = 30.0
    token_in_price_usd: Optional[float] = None
    tvl_usd: Optional[float] = None
    volume_24h_usd: Optional[float] = None
    liquidity_change_24h_pct: Optional[float] = None


class LiquiditySnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    venue: str
    pair: str
    market_type: MarketType
    timestamp: Optional[datetime] = None
    best_bid_usd: Optional[float] = None
    best_ask_usd: Optional[float] = None
    order_book: Optional[OrderBookSnapshot] = None
    pool: Optional[AMMSnapshot] = None
    quote: Optional[SwapQuote] = None
    trade_size_usd: Optional[float] = None
    buy_volume_24h_usd: Optional[float] = None
    sell_volume_24h_usd: Optional[float] = None
    volume_24h_usd: Optional[float] = None
    available_liquidity_usd: Optional[float] = None
    liquidity_change_24h_pct: Optional[float] = None


class LiquidityData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    venue: str
    pair: str
    market_type: MarketType
    trade_size_usd: Optional[float] = None

    best_bid_usd: Optional[float] = None
    best_ask_usd: Optional[float] = None
    spread_bps: Optional[float] = None
    bid_depth_usd: Optional[float] = None
    ask_depth_usd: Optional[float] = None
    order_book_imbalance: Optional[float] = None

    buy_volume_24h_usd: Optional[float] = None
    sell_volume_24h_usd: Optional[float] = None
    buy_sell_volume_ratio: Optional[float] = None
    volume_24h_usd: Optional[float] = None

    estimated_slippage_pct: Optional[float] = None
    slippage_buy_pct: Optional[float] = None
    slippage_sell_pct: Optional[float] = None
    price_impact_pct: Optional[float] = None
    available_liquidity_usd: Optional[float] = None
    liquidity_change_24h_pct: Optional[float] = None

    pool_reserves: Optional[PoolReserves] = None
    pool_tvl_usd: Optional[float] = None
    pool_volume_24h_usd: Optional[float] = None
    swap_quote: Optional[SwapQuote] = None
