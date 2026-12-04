"""Hedera Mirror Node on-chain provider (HBAR native, v1).

The Mirror Node does not expose a per-token aggregate transfer count. For v1
we sample recent CRYPTOTRANSFER transactions, paginate up to a bounded number
of pages, and label every sampled metric in `methodology`.

This deliberately does NOT:
- call large transfers "buys" or "sells"
- invent exchange/whale labels
- claim a sampled count is the complete 24h total

DEX buy/sell volume and LP changes require SaucerSwap swap/LP event data and
stay null for now.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..base import parse_duration, utcnow
from ..config import Settings
from ..errors import ProviderError
from ..http.client import HttpClient
from .models import OnchainSnapshot
from .provider import OnchainProvider

HBAR_TINYBARS = 100_000_000.0
MAX_PAGES = 10
MAX_TRANSACTIONS_PER_PAGE = 100


class HederaMirrorOnchainProvider(OnchainProvider):
    name = "hedera_mirror"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http

    async def get_token_activity(
        self, *, token: str, time_range: str, network: str
    ) -> OnchainSnapshot:
        target = token.strip().upper()
        if target not in {"HBAR"}:
            raise ProviderError(
                "unsupported_token",
                "Hedera Mirror v1 provider currently supports native HBAR only; "
                "HTS token transfer aggregation is the next step.",
                source=self.name,
            )

        is_testnet = "test" in (network or "").lower()
        mirror = (
            self.settings.hedera_testnet_mirror_url
            if is_testnet
            else self.settings.hedera_mirror_url
        )
        cutoff = int((utcnow() - parse_duration(time_range)).timestamp())

        transactions, complete = await self._fetch_transactions(mirror, cutoff)
        threshold = self.settings.hedera_large_transfer_token

        large_count = 0
        large_volume_tinybars = 0
        active_accounts = set()
        last_timestamp: Optional[datetime] = None

        for transaction in transactions:
            if transaction.get("result") != "SUCCESS":
                continue
            transfers = transaction.get("transfers") or []
            positives = [
                (str(item.get("account")), int(item.get("amount") or 0))
                for item in transfers
                if isinstance(item, dict) and int(item.get("amount") or 0) > 0
            ]
            if not positives:
                continue

            max_account, max_amount = max(positives, key=lambda item: item[1])
            if max_amount / HBAR_TINYBARS >= threshold:
                large_count += 1
                large_volume_tinybars += max_amount
                active_accounts.add(max_account)

            timestamp = transaction.get("consensus_timestamp")
            if timestamp:
                try:
                    last_timestamp = datetime.fromtimestamp(
                        float(timestamp), tz=timezone.utc
                    )
                except (TypeError, ValueError):
                    pass

        sampled_count = len(transactions)
        total_count = sampled_count if complete else None
        large_volume_token = large_volume_tinybars / HBAR_TINYBARS

        return OnchainSnapshot(
            network="hedera_testnet" if is_testnet else "hedera_mainnet",
            token=target,
            time_range=time_range,
            timestamp=last_timestamp or utcnow(),
            total_transfer_count=total_count,
            sampled_transfer_count=sampled_count,
            large_transfer_count=large_count,
            large_transfer_threshold_token=threshold,
            large_transfer_threshold_usd=None,
            large_transfer_volume_token=large_volume_token,
            large_transfer_volume_usd=None,
            whale_netflow_usd=None,
            dex_buy_volume_usd=None,
            dex_sell_volume_usd=None,
            active_traders=len(active_accounts),
            new_holders=None,
            liquidity_additions_usd=None,
            liquidity_removals_usd=None,
            lp_liquidity_change_usd=None,
            methodology={
                "source": "hedera_mirror",
                "endpoint": "/api/v1/transactions?transactiontype=cryptotransfer",
                "sampled": not complete,
                "sample_size": sampled_count,
                "max_pages": MAX_PAGES,
                "large_transfer_threshold_token": threshold,
                "large_transfer_threshold_usd": "requires reference price",
                "active_traders_scope": (
                    "unique recipients of positive transfers >= threshold"
                ),
                "total_transfer_count": (
                    "complete" if complete else "null because sampling was truncated"
                ),
                "dex_flows": "null until SaucerSwap swap-level data is added",
                "whale_netflow": "null; no reliable address labels",
                "new_holders": "null; holder-delta methodology not implemented",
                "lp_changes": "null until SaucerSwap LP event data is added",
            },
        )

    async def _fetch_transactions(
        self, mirror: str, cutoff: int
    ) -> Tuple[List[Dict[str, Any]], bool]:
        url = f"{mirror}/api/v1/transactions"
        params: Optional[Dict[str, Any]] = {
            "transactiontype": "cryptotransfer",
            "timestamp": f"gte:{cutoff}",
            "limit": MAX_TRANSACTIONS_PER_PAGE,
            "order": "asc",
        }
        transactions: List[Dict[str, Any]] = []
        complete = False

        for _ in range(MAX_PAGES):
            payload = await self.http.get_json(url, params=params, source=self.name)
            if not isinstance(payload, dict):
                raise ProviderError(
                    "invalid_response",
                    "Hedera Mirror Node returned a non-object response",
                    source=self.name,
                )
            page = payload.get("transactions") or []
            transactions.extend(item for item in page if isinstance(item, dict))
            next_link = (payload.get("links") or {}).get("next")
            if not next_link:
                complete = True
                break
            url = mirror + next_link
            params = None

        return transactions, complete
