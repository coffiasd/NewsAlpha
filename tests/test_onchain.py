from __future__ import annotations

import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.fixtures import make_onchain_snapshot
from market_intelligence.onchain.models import OnchainSnapshot
from market_intelligence.onchain.provider import StaticOnchainProvider, StubOnchainProvider
from market_intelligence.onchain.service import OnchainService


def _service(provider) -> OnchainService:
    return OnchainService(Settings(), None, TTLCache(), provider)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_onchain_partial_preserves_nulls() -> None:
    service = _service(StaticOnchainProvider({"HBAR": make_onchain_snapshot()}))
    response = await service.get_token_onchain_activity(token="HBAR")

    assert response.status.value == "partial"
    assert response.data is not None
    assert response.data.total_transfer_count == 12_500
    assert response.data.whale_netflow_usd is None
    assert any(error.code == "whale_labels_unavailable" for error in response.errors)
    assert response.data.methodology["large_transfer_threshold_usd"] == 100_000


@pytest.mark.asyncio
async def test_onchain_all_null_is_unavailable() -> None:
    snapshot = OnchainSnapshot(network="hedera", token="HBAR", time_range="24h")
    service = _service(StaticOnchainProvider({"HBAR": snapshot}))
    response = await service.get_token_onchain_activity(token="HBAR")

    assert response.status.value == "unavailable"
    assert response.errors[0].code == "no_reliable_metrics"


@pytest.mark.asyncio
async def test_onchain_stub_is_unavailable() -> None:
    service = _service(StubOnchainProvider())
    response = await service.get_token_onchain_activity(token="HBAR")
    assert response.status.value == "unavailable"
    assert response.errors[0].code == "provider_not_configured"
