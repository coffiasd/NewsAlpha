"""Global market provider interfaces and fixture/stub implementations.

Adapter TODO (CoinGecko example):
  GET /global                         -> market cap, BTC dominance, 24h change
  GET /coins/markets?ids=bitcoin,ethereum&vs_currency=usd
  GET /coins/{id}/market_chart?vs_currency=usd&days=1
Normalize histories to PricePoint with identical timestamps for correlation.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Dict, List, Optional

from ..base import parse_duration, utcnow
from ..config import Settings
from ..errors import ProviderError
from ..http.client import HttpClient
from ..price.models import PriceCandle
from ..price.provider import PriceProvider
from .models import GlobalSnapshot, PricePoint


class GlobalMarketProvider:
    name = "global_market_provider"

    async def get_global_snapshot(
        self, *, target_token: Optional[str], time_range: str
    ) -> GlobalSnapshot:  # pragma: no cover - interface
        raise NotImplementedError


class StubGlobalMarketProvider(GlobalMarketProvider):
    name = "stub_global_market"

    async def get_global_snapshot(
        self, *, target_token: Optional[str], time_range: str
    ) -> GlobalSnapshot:
        raise ProviderError(
            "provider_not_configured",
            "No global market provider configured. Set GLOBAL_PROVIDER=coingecko "
            "or add another market-cap provider adapter.",
            source=self.name,
        )




def _safe_float(value) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _points_from_candles(candles: List[PriceCandle]) -> List[PricePoint]:
    return [
        PricePoint(timestamp=candle.close_time, price_usd=candle.close_usd)
        for candle in candles
        if candle.close_usd > 0
    ]


def _change_from_candles(candles: List[PriceCandle], hours: float) -> Optional[float]:
    if len(candles) < 2:
        return None
    last = candles[-1]
    target = last.close_time.timestamp() - hours * 3600
    for candle in reversed(candles):
        if candle.close_time.timestamp() <= target:
            if candle.close_usd <= 0:
                return None
            return (last.close_usd / candle.close_usd - 1.0) * 100.0
    return None


def _realized_volatility(points: List[PricePoint], hours: int = 24) -> Optional[float]:
    if len(points) < 10:
        return None
    cutoff = points[-1].timestamp.timestamp() - hours * 3600
    window = [point.price_usd for point in points if point.timestamp.timestamp() >= cutoff]
    if len(window) < 10:
        return None
    returns = [
        math.log(window[index] / window[index - 1])
        for index in range(1, len(window))
        if window[index - 1] > 0 and window[index] > 0
    ]
    if len(returns) < 5:
        return None
    mean = sum(returns) / len(returns)
    variance = sum((value - mean) ** 2 for value in returns) / (len(returns) - 1)
    return math.sqrt(max(0.0, variance)) * math.sqrt(24.0) * 100.0


class CoinGeckoGlobalMarketProvider(GlobalMarketProvider):
    name = "coingecko"

    def __init__(
        self,
        settings: Settings,
        http: HttpClient,
        history_provider: Optional[PriceProvider] = None,
    ) -> None:
        self.settings = settings
        self.http = http
        self.history_provider = history_provider
        self.base_url = settings.coingecko_base_url.rstrip("/")

    def _headers(self) -> Optional[Dict[str, str]]:
        if self.settings.coingecko_api_key:
            return {"x-cg-demo-api-key": self.settings.coingecko_api_key}
        return None

    async def get_global_snapshot(
        self, *, target_token: Optional[str], time_range: str
    ) -> GlobalSnapshot:
        headers = self._headers()
        global_payload = await self.http.get_json(
            f"{self.base_url}/global", headers=headers, source=self.name
        )
        if not isinstance(global_payload, dict) or "data" not in global_payload:
            raise ProviderError(
                "invalid_response", "CoinGecko /global returned an invalid response", source=self.name
            )
        global_data = global_payload["data"] or {}

        markets_payload = None
        try:
            markets_payload = await self.http.get_json(
                f"{self.base_url}/coins/markets",
                params={
                    "vs_currency": "usd",
                    "ids": "bitcoin,ethereum",
                    "price_change_percentage": "1h,24h",
                },
                headers=headers,
                source=self.name,
            )
        except ProviderError:
            # Global metrics are still useful without BTC/ETH spot changes.
            markets_payload = None

        markets = {}
        if isinstance(markets_payload, list):
            markets = {
                item.get("id"): item
                for item in markets_payload
                if isinstance(item, dict) and item.get("id")
            }

        delta = parse_duration(time_range)
        history_limit = min(1000, max(24, int(delta.total_seconds() / 3600) + 6))
        btc_candles = await self._history("BTC", history_limit)
        btc_points = _points_from_candles(btc_candles)
        target_points: List[PricePoint] = []
        if target_token:
            target_points = _points_from_candles(
                await self._history(target_token.upper(), history_limit)
            )

        btc_market = markets.get("bitcoin") or {}
        eth_market = markets.get("ethereum") or {}
        btc_price = _safe_float(btc_market.get("current_price"))
        eth_price = _safe_float(eth_market.get("current_price"))
        btc_change_1h = _safe_float(btc_market.get("price_change_percentage_1h_in_currency"))
        btc_change_24h = _safe_float(
            btc_market.get("price_change_percentage_24h_in_currency")
        ) or _safe_float(btc_market.get("price_change_percentage_24h"))
        eth_change_1h = _safe_float(eth_market.get("price_change_percentage_1h_in_currency"))
        eth_change_24h = _safe_float(
            eth_market.get("price_change_percentage_24h_in_currency")
        ) or _safe_float(eth_market.get("price_change_percentage_24h"))

        if btc_price is None and btc_points:
            btc_price = btc_points[-1].price_usd
        if btc_change_1h is None:
            btc_change_1h = _change_from_candles(btc_candles, 1)
        if btc_change_24h is None:
            btc_change_24h = _change_from_candles(btc_candles, 24)

        total_market_cap = _safe_float(
            (global_data.get("total_market_cap") or {}).get("usd")
        )
        total_change = _safe_float(
            global_data.get("market_cap_change_percentage_24h_usd")
        )
        btc_dominance = _safe_float(
            (global_data.get("market_cap_percentage") or {}).get("btc")
        )
        updated_at = global_data.get("updated_at")
        try:
            timestamp = (
                datetime.fromtimestamp(float(updated_at), tz=timezone.utc)
                if updated_at is not None
                else utcnow()
            )
        except (TypeError, ValueError):
            timestamp = utcnow()

        return GlobalSnapshot(
            source=self.name,
            timestamp=timestamp,
            btc_price_usd=btc_price,
            btc_change_1h_pct=btc_change_1h,
            btc_change_24h_pct=btc_change_24h,
            eth_price_usd=eth_price,
            eth_change_1h_pct=eth_change_1h,
            eth_change_24h_pct=eth_change_24h,
            total_market_cap_usd=total_market_cap,
            total_market_cap_change_24h_pct=total_change,
            btc_dominance_pct=btc_dominance,
            btc_dominance_change_24h_pct=None,
            market_volatility_pct=_realized_volatility(btc_points),
            target_token=target_token.upper() if target_token else None,
            target_prices=target_points,
            btc_prices=btc_points,
        )

    async def _history(self, token: str, limit: int) -> List[PriceCandle]:
        if self.history_provider is None:
            return []
        try:
            series = await self.history_provider.get_ohlcv(
                token=token, timeframe="1h", limit=limit
            )
            return series.candles
        except ProviderError:
            return []
        except Exception:
            return []


class StaticGlobalMarketProvider(GlobalMarketProvider):
    """Fixture provider for tests, examples and offline development."""

    name = "fixture_global_market"

    def __init__(self, snapshots: Dict[str, GlobalSnapshot]) -> None:
        self._snapshots = {key.upper(): value for key, value in snapshots.items()}

    async def get_global_snapshot(
        self, *, target_token: Optional[str], time_range: str
    ) -> GlobalSnapshot:
        key = (target_token or "GLOBAL").upper()
        snapshot = self._snapshots.get(key) or self._snapshots.get("GLOBAL")
        if snapshot is None:
            raise ProviderError(
                "no_data",
                f"no fixture global snapshot for {key}",
                source=self.name,
            )
        return snapshot
