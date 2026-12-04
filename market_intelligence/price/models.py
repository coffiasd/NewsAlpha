"""Price action and technical data models."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class PriceCandle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    open_time: datetime
    close_time: datetime
    open_usd: float
    high_usd: float
    low_usd: float
    close_usd: float
    volume_base: Optional[float] = None
    volume_quote_usd: Optional[float] = None


class OHLCVSeries(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
    timeframe: str
    quote_currency: str = "USD"
    source: str
    candles: List[PriceCandle] = Field(default_factory=list)


class TokenMarketData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
    timeframe: str
    lookback: str
    quote_currency: str = "USD"

    current_price_usd: Optional[float] = None
    change_1h_pct: Optional[float] = None
    change_4h_pct: Optional[float] = None
    change_24h_pct: Optional[float] = None
    high_24h_usd: Optional[float] = None
    low_24h_usd: Optional[float] = None

    volume_24h_usd: Optional[float] = None
    volume_change_24h_pct: Optional[float] = None

    rsi_14: Optional[float] = None
    ema_20_usd: Optional[float] = None
    ema_50_usd: Optional[float] = None
    atr_14_usd: Optional[float] = None
    vwap_usd: Optional[float] = None

    candle_count: int = 0
    ohlcv: Optional[List[PriceCandle]] = None
