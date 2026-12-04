"""Shared response schemas for all five market intelligence tools."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, Generic, List, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class ToolStatus(str, Enum):
    SUCCESS = "success"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


class ToolError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    retryable: bool = False
    source: Optional[str] = None


class Metadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    retrieved_at: datetime
    data_timestamp: Optional[datetime] = None
    stale: bool = False
    age_seconds: Optional[float] = None
    extra: Dict[str, Any] = Field(default_factory=dict)


DataT = TypeVar("DataT")


class ToolResponse(BaseModel, Generic[DataT]):
    """Consistent envelope returned by every tool."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    status: ToolStatus
    token: Optional[str] = None
    data: Optional[DataT] = None
    metadata: Metadata
    errors: List[ToolError] = Field(default_factory=list)


class ToolDefinition(BaseModel):
    """Function-calling description of a tool."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    parameters: Dict[str, Any]
