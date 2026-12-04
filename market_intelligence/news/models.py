"""Normalized news models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class NewsItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    news_id: str
    title: str
    content: Optional[str] = None
    source: str
    published_at: datetime
    url: Optional[str] = None
    related_tokens: List[str] = Field(default_factory=list)
    related_protocols: List[str] = Field(default_factory=list)
    event_type: Optional[str] = None
    retrieved_at: datetime
    channels: List[str] = Field(default_factory=list)


class NewsDetails(NewsItem):
    body: Optional[str] = None
    source_url: Optional[str] = None
    images: List[str] = Field(default_factory=list)
    telegram: List[str] = Field(default_factory=list)
    structured_data: Optional[Dict[str, Any]] = None
    ai: Optional[Dict[str, Any]] = None


class NewsListData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: List[NewsItem] = Field(default_factory=list)
    count: int = 0
    requested_limit: int = 20
    time_range: str = "24h"
    deduplicated_count: int = 0
