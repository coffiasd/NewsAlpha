"""Global market regime models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class MarketRegime(str, Enum):
    RISK_ON = "risk_on"
    RISK_OFF = "risk_off"
    NEUTRAL = "neutral"
    HIGH_VOLATILITY = "high_volatility"


class PricePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: datetime
    price_usd: float


class GlobalSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Optional[str] = None
    timestamp: Optional[datetime] = None
    btc_price_usd: Optional[float] = None
    btc_change_1h_pct: Optional[float] = None
    btc_change_24h_pct: Optional[float] = None
    eth_price_usd: Optional[float] = None
    eth_change_1h_pct: Optional[float] = None
    eth_change_24h_pct: Optional[float] = None
    total_market_cap_usd: Optional[float] = None
    total_market_cap_change_24h_pct: Optional[float] = None
    btc_dominance_pct: Optional[float] = None
    btc_dominance_change_24h_pct: Optional[float] = None
    market_volatility_pct: Optional[float] = None
    target_token: Optional[str] = None
    target_prices: List[PricePoint] = Field(default_factory=list)
    btc_prices: List[PricePoint] = Field(default_factory=list)


class GlobalMarketData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_token: Optional[str] = None
    time_range: str = "24h"

    btc_price_usd: Optional[float] = None
    btc_change_1h_pct: Optional[float] = None
    btc_change_24h_pct: Optional[float] = None
    eth_price_usd: Optional[float] = None
    eth_change_1h_pct: Optional[float] = None
    eth_change_24h_pct: Optional[float] = None
    total_market_cap_usd: Optional[float] = None
    total_market_cap_change_24h_pct: Optional[float] = None
    btc_dominance_pct: Optional[float] = None
    btc_dominance_change_24h_pct: Optional[float] = None
    market_volatility_pct: Optional[float] = None

    target_btc_correlation: Optional[float] = None
    correlation_lookback: Optional[str] = None
    correlation_sample_size: Optional[int] = None
    target_relative_performance_pct: Optional[float] = None

    regime: Optional[MarketRegime] = None
    regime_reasons: List[str] = Field(default_factory=list)
    metrics_used: List[str] = Field(default_factory=list)
