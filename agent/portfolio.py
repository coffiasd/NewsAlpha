"""Portfolio snapshot providers and mark-to-market."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Protocol

from market_intelligence.price.models import TokenMarketData

from .errors import AgentError
from .schemas import PortfolioSnapshot, Position


class PortfolioProvider(Protocol):
    async def get_portfolio(self, asset: str) -> PortfolioSnapshot:  # pragma: no cover
        ...


class StaticPortfolioProvider:
    """Fixture/JSON-free provider for demos and tests."""

    def __init__(self, snapshot: PortfolioSnapshot) -> None:
        self._snapshot = snapshot

    async def get_portfolio(self, asset: str) -> PortfolioSnapshot:
        return self._snapshot.model_copy(deep=True)


class JsonPortfolioProvider:
    """Read a portfolio snapshot from a JSON file.

    This is the practical v1 bridge until the vault read adapter is added.
    The file should validate against PortfolioSnapshot.
    """

    def __init__(self, path: str) -> None:
        self.path = Path(path)

    async def get_portfolio(self, asset: str) -> PortfolioSnapshot:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise AgentError(
                "portfolio_not_found", f"portfolio file not found: {self.path}"
            ) from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise AgentError(
                "portfolio_invalid", f"could not read portfolio: {exc}"
            ) from exc
        return PortfolioSnapshot.model_validate(payload)


class VaultPortfolioProvider:
    """Read-only vault adapter placeholder.

    Next step: use web3.py or hiero-sdk-python to call:
      tokenBalance(token), hbarBalance(), limits(token),
      remainingDaily(token), paused()
    and combine with the SQLite position store for entry prices / TP-SL.
    """

    def __init__(self, vault_address: str) -> None:
        self.vault_address = vault_address

    async def get_portfolio(self, asset: str) -> PortfolioSnapshot:
        raise AgentError(
            "portfolio_provider_not_implemented",
            "VaultPortfolioProvider is not wired yet; use JsonPortfolioProvider "
            "or StaticPortfolioProvider for the first version.",
        )


class PortfolioService:
    def __init__(self, provider: PortfolioProvider) -> None:
        self.provider = provider

    async def snapshot(self, asset: str) -> PortfolioSnapshot:
        return await self.provider.get_portfolio(asset)

    def mark_to_market(
        self,
        snapshot: PortfolioSnapshot,
        price: Optional[TokenMarketData],
    ) -> PortfolioSnapshot:
        """Mark the target asset using the price tool, then recompute weights."""

        positions = []
        for position in snapshot.positions:
            updated = position.model_copy(deep=True)
            if (
                price is not None
                and price.current_price_usd is not None
                and updated.asset.upper() == price.token.upper()
            ):
                updated.market_price_usd = price.current_price_usd

            if updated.market_price_usd is not None and updated.quantity is not None:
                updated.market_value_usd = updated.quantity * updated.market_price_usd

            if (
                updated.entry_price_usd
                and updated.entry_price_usd > 0
                and updated.market_price_usd is not None
            ):
                updated.unrealized_pnl_pct = (
                    (updated.market_price_usd / updated.entry_price_usd) - 1.0
                ) * 100.0

            positions.append(updated)

        equity = snapshot.cash_usd + sum(
            (position.market_value_usd or 0.0) for position in positions
        )
        if equity <= 0:
            equity = snapshot.equity_usd

        if equity > 0:
            positions = [
                position.model_copy(
                    update={
                        "weight_pct": (
                            (position.market_value_usd or 0.0) / equity * 100.0
                        )
                    }
                )
                for position in positions
            ]

        return snapshot.model_copy(
            update={
                "positions": positions,
                "equity_usd": equity,
                "source": f"{snapshot.source}+marked",
            }
        )
