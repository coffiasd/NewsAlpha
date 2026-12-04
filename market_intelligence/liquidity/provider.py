"""Liquidity provider interfaces and fixture/stub implementations.

Adapter TODO:
- CEX: fetch L2 order book, normalize bids/asks to OrderBookLevel.
- SaucerSwap V2: fetch pool reserves/TVL from the REST API and request a
  QuoterV2 quote for the requested trade size. Do not infer an order book for
  an AMM, and do not estimate slippage from TVL alone.
"""

from __future__ import annotations

from typing import Dict, Optional

from ..errors import ProviderError
from .models import LiquiditySnapshot


class LiquidityProvider:
    name = "liquidity_provider"

    async def get_liquidity(
        self,
        *,
        token: str,
        trade_size_usd: Optional[float],
        venue: Optional[str],
    ) -> LiquiditySnapshot:  # pragma: no cover - interface
        raise NotImplementedError


class StubLiquidityProvider(LiquidityProvider):
    name = "stub_liquidity"

    async def get_liquidity(
        self,
        *,
        token: str,
        trade_size_usd: Optional[float],
        venue: Optional[str],
    ) -> LiquiditySnapshot:
        raise ProviderError(
            "provider_not_configured",
            "No liquidity provider configured. Add a CEX order-book or "
            "SaucerSwap AMM provider adapter.",
            source=self.name,
        )


class StaticLiquidityProvider(LiquidityProvider):
    """Fixture provider for tests, examples and offline development."""

    name = "fixture_liquidity"

    def __init__(self, snapshots: Dict[str, LiquiditySnapshot]) -> None:
        self._snapshots = {key.upper(): value for key, value in snapshots.items()}

    async def get_liquidity(
        self,
        *,
        token: str,
        trade_size_usd: Optional[float],
        venue: Optional[str],
    ) -> LiquiditySnapshot:
        snapshot = self._snapshots.get(token.upper())
        if snapshot is None:
            raise ProviderError(
                "no_data",
                f"no fixture liquidity for {token.upper()}",
                source=self.name,
            )
        if venue and snapshot.venue.lower() != venue.lower():
            raise ProviderError(
                "no_data",
                f"fixture venue {snapshot.venue!r} does not match {venue!r}",
                source=self.name,
            )
        return snapshot
