from __future__ import annotations

import httpx
import pytest

from market_intelligence.cache.manager import TTLCache
from market_intelligence.config import Settings
from market_intelligence.http.client import HttpClient
from market_intelligence.onchain.hedera import HederaMirrorOnchainProvider
from market_intelligence.onchain.service import OnchainService


def _client(handler) -> HttpClient:
    return HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=0,
        backoff_base_seconds=0,
    )


def _transactions() -> dict:
    return {
        "transactions": [
            {
                "result": "SUCCESS",
                "consensus_timestamp": "1796350000.000000000",
                "node": "0.0.42",
                "transfers": [
                    {"account": "0.0.1001", "amount": 200_000_000_000},
                    {"account": "0.0.1002", "amount": -200_000_001_000},
                    {"account": "0.0.42", "amount": 1_000},
                ],
            },
            {
                "result": "SUCCESS",
                "consensus_timestamp": "1796350100.000000000",
                "node": "0.0.42",
                "transfers": [
                    {"account": "0.0.1003", "amount": 50_000_000_00},
                    {"account": "0.0.1004", "amount": -50_000_001_000},
                    {"account": "0.0.42", "amount": 1_000},
                ],
            },
        ],
        "links": {"next": None},
    }


@pytest.mark.asyncio
async def test_hedera_onchain_provider_samples_transfers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/transactions"
        assert request.url.params.get("transactiontype") == "cryptotransfer"
        return httpx.Response(200, json=_transactions())

    settings = Settings(
        hedera_mirror_url="https://mirror.test",
        hedera_large_transfer_token=1_000,
    )
    http = _client(handler)
    provider = HederaMirrorOnchainProvider(settings, http)
    snapshot = await provider.get_token_activity(
        token="HBAR", time_range="1h", network="hedera"
    )

    assert snapshot.total_transfer_count == 2
    assert snapshot.sampled_transfer_count == 2
    assert snapshot.large_transfer_count == 1
    assert snapshot.large_transfer_volume_token == pytest.approx(2000.0)
    assert snapshot.active_traders == 1
    assert snapshot.whale_netflow_usd is None
    assert snapshot.dex_buy_volume_usd is None
    assert snapshot.methodology["sampled"] is False
    await http.close()


@pytest.mark.asyncio
async def test_onchain_service_marks_partial_for_unavailable_metrics() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_transactions())

    settings = Settings(hedera_mirror_url="https://mirror.test", hedera_large_transfer_token=1_000)
    http = _client(handler)
    provider = HederaMirrorOnchainProvider(settings, http)
    service = OnchainService(settings, http, TTLCache(), provider)
    response = await service.get_token_onchain_activity(
        token="HBAR", time_range="1h", network="hedera"
    )

    assert response.status.value == "partial"
    assert response.data is not None
    assert response.data.large_transfer_count == 1
    assert response.data.whale_netflow_usd is None
    assert any(error.code == "whale_labels_unavailable" for error in response.errors)
    await http.close()
