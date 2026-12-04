"""On-chain provider interfaces and fixture/stub implementations."""

from __future__ import annotations

from typing import Dict

from ..errors import ProviderError
from .models import OnchainSnapshot


class OnchainProvider:
    name = "onchain_provider"

    async def get_token_activity(
        self, *, token: str, time_range: str, network: str
    ) -> OnchainSnapshot:  # pragma: no cover - interface
        raise NotImplementedError


class StubOnchainProvider(OnchainProvider):
    name = "stub_onchain"

    async def get_token_activity(
        self, *, token: str, time_range: str, network: str
    ) -> OnchainSnapshot:
        raise ProviderError(
            "provider_not_configured",
            "No on-chain provider configured. Implement the Hedera Mirror Node "
            "adapter (see onchain/hedera.py) or another network adapter.",
            source=self.name,
        )


class StaticOnchainProvider(OnchainProvider):
    """Fixture provider for tests, examples and offline development."""

    name = "fixture_onchain"

    def __init__(self, snapshots: Dict[str, OnchainSnapshot]) -> None:
        self._snapshots = {key.upper(): value for key, value in snapshots.items()}

    async def get_token_activity(
        self, *, token: str, time_range: str, network: str
    ) -> OnchainSnapshot:
        snapshot = self._snapshots.get(token.upper())
        if snapshot is None:
            raise ProviderError(
                "no_data",
                f"no fixture on-chain data for {token.upper()}",
                source=self.name,
            )
        return snapshot
