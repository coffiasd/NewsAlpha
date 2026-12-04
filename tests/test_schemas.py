from __future__ import annotations

import json
from datetime import datetime, timezone

from market_intelligence.schemas import (
    Metadata,
    ToolError,
    ToolResponse,
    ToolStatus,
)


def test_tool_response_serializes_utc_iso() -> None:
    response: ToolResponse[dict] = ToolResponse(
        tool="demo",
        status=ToolStatus.SUCCESS,
        token="HBAR",
        data={"price_usd": 0.1},
        metadata=Metadata(
            source="test",
            retrieved_at=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
        ),
        errors=[],
    )
    payload = response.model_dump(mode="json")
    assert payload["status"] == "success"
    assert payload["metadata"]["retrieved_at"] == "2026-12-04T10:00:00Z"

    # Must be JSON-compatible.
    encoded = json.dumps(payload)
    assert "HBAR" in encoded


def test_partial_status_with_errors() -> None:
    response = ToolResponse(
        tool="demo",
        status=ToolStatus.PARTIAL,
        data=None,
        metadata=Metadata(source="test", retrieved_at=datetime.now(timezone.utc)),
        errors=[ToolError(code="metric_unavailable", message="missing")],
    )
    assert response.errors[0].code == "metric_unavailable"
    assert response.status.value == "partial"
