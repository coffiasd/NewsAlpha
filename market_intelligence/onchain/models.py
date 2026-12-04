"""On-chain intelligence models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field


class OnchainSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    network: str
    token: str
    time_range: str
    timestamp: Optional[datetime] = None
    total_transfer_count: Optional[int] = None
    sampled_transfer_count: Optional[int] = None
    large_transfer_count: Optional[int] = None
    large_transfer_threshold_token: Optional[float] = None
    large_transfer_threshold_usd: Optional[float] = None
    large_transfer_volume_token: Optional[float] = None
    large_transfer_volume_usd: Optional[float] = None
    whale_netflow_usd: Optional[float] = None
    dex_buy_volume_usd: Optional[float] = None
    dex_sell_volume_usd: Optional[float] = None
    active_traders: Optional[int] = None
    new_holders: Optional[int] = None
    liquidity_additions_usd: Optional[float] = None
    liquidity_removals_usd: Optional[float] = None
    lp_liquidity_change_usd: Optional[float] = None
    methodology: Dict[str, Any] = Field(default_factory=dict)


class OnchainActivityData(OnchainSnapshot):
    pass
