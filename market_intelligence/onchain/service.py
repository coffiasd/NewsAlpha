"""On-chain intelligence service."""

from __future__ import annotations

from typing import List

from ..base import BaseService, ensure_utc, utcnow
from ..cache.manager import make_cache_key
from ..errors import ProviderError
from ..schemas import ToolError, ToolResponse
from .models import OnchainActivityData, OnchainSnapshot
from .provider import OnchainProvider


def _dedupe_errors(errors: List[ToolError]) -> List[ToolError]:
    seen = set()
    result: List[ToolError] = []
    for error in errors:
        if error.code in seen:
            continue
        seen.add(error.code)
        result.append(error)
    return result


class OnchainService(BaseService):
    tool_name = "get_token_onchain_activity"

    def __init__(self, settings, http, cache, provider: OnchainProvider) -> None:
        super().__init__(settings, http, cache)
        self.provider = provider

    async def get_token_onchain_activity(
        self,
        *,
        token: str,
        time_range: str = "24h",
        network: str = "hedera",
    ) -> ToolResponse[OnchainActivityData]:
        token = (token or "").strip().upper()
        network = (network or "hedera").strip().lower()
        if not token:
            return self._error(
                token=None,
                source=self.provider.name,
                message="token is required",
                code="invalid_arguments",
            )

        cache_key = make_cache_key(
            "onchain", self.provider.name, token, time_range, network
        )
        try:
            cached = await self.cache.get_or_create(
                cache_key,
                self.settings.cache_ttl_onchain_seconds,
                lambda: self.provider.get_token_activity(
                    token=token, time_range=time_range, network=network
                ),
            )
        except ProviderError as exc:
            return self._from_provider_error(exc, token=token, source=self.provider.name)
        except Exception as exc:
            return self._error(
                token=token,
                source=self.provider.name,
                message=f"on-chain provider failed: {exc}",
                code="provider_error",
            )

        snapshot: OnchainSnapshot = cached.value
        errors = self._missing_metric_errors(snapshot)
        data = OnchainActivityData(**snapshot.model_dump())

        metric_values = [
            snapshot.total_transfer_count,
            snapshot.sampled_transfer_count,
            snapshot.large_transfer_count,
            snapshot.large_transfer_volume_usd,
            snapshot.dex_buy_volume_usd,
            snapshot.dex_sell_volume_usd,
            snapshot.active_traders,
            snapshot.new_holders,
            snapshot.liquidity_additions_usd,
            snapshot.liquidity_removals_usd,
            snapshot.lp_liquidity_change_usd,
        ]
        if all(value is None for value in metric_values):
            return self._unavailable(
                token=token,
                source=snapshot.network,
                message=(
                    "no reliable on-chain metrics available; the provider "
                    "returned only null values"
                ),
                code="no_reliable_metrics",
                data=data,
                extra={
                    "cache_hit": cached.cache_hit,
                    "network": network,
                    "methodology": snapshot.methodology,
                },
            )

        if snapshot.timestamp is None:
            data_timestamp = None
            stale = False
        else:
            data_timestamp = ensure_utc(snapshot.timestamp)
            stale = (
                utcnow() - data_timestamp
            ).total_seconds() > max(300.0, self.settings.cache_ttl_onchain_seconds * 2)

        return self._success(
            data,
            token=token,
            source=snapshot.network,
            data_timestamp=data_timestamp,
            stale=stale,
            extra={
                "cache_hit": cached.cache_hit,
                "cache_age_seconds": cached.age_seconds,
                "provider": self.provider.name,
                "network": network,
                "methodology": snapshot.methodology,
            },
            errors=_dedupe_errors(errors),
        )

    @staticmethod
    def _missing_metric_errors(snapshot: OnchainSnapshot) -> List[ToolError]:
        errors: List[ToolError] = []

        if snapshot.whale_netflow_usd is None:
            errors.append(
                ToolError(
                    code="whale_labels_unavailable",
                    message=(
                        "whale netflow requires a defined, reliable address-label "
                        "methodology; it is not inferred from large transfers"
                    ),
                    source=snapshot.network,
                )
            )
        if snapshot.new_holders is None:
            errors.append(
                ToolError(
                    code="new_holders_unavailable",
                    message="new holder count could not be derived from reliable records",
                    source=snapshot.network,
                )
            )
        if snapshot.active_traders is None:
            errors.append(
                ToolError(
                    code="active_traders_unavailable",
                    message="active trader count is not available for this provider",
                    source=snapshot.network,
                )
            )
        if snapshot.large_transfer_count is None:
            errors.append(
                ToolError(
                    code="large_transfers_unavailable",
                    message="large-transfer metrics require a threshold and token data",
                    source=snapshot.network,
                )
            )
        return errors
