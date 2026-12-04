"""Global market regime service."""

from __future__ import annotations

from typing import List, Optional

from ..base import BaseService, ensure_utc, parse_duration, utcnow
from ..cache.manager import make_cache_key
from ..errors import ProviderError
from ..schemas import ToolError, ToolResponse
from .models import GlobalMarketData, GlobalSnapshot
from .provider import GlobalMarketProvider
from .regime import calculate_correlation, classify_regime, relative_performance


def _dedupe_errors(errors: List[ToolError]) -> List[ToolError]:
    seen = set()
    result: List[ToolError] = []
    for error in errors:
        if error.code in seen:
            continue
        seen.add(error.code)
        result.append(error)
    return result


class GlobalMarketService(BaseService):
    tool_name = "get_global_market_regime"

    def __init__(self, settings, http, cache, provider: GlobalMarketProvider) -> None:
        super().__init__(settings, http, cache)
        self.provider = provider

    async def get_global_market_regime(
        self,
        *,
        target_token: Optional[str] = None,
        time_range: str = "24h",
    ) -> ToolResponse[GlobalMarketData]:
        target_token = target_token.strip().upper() if target_token else None
        try:
            parse_duration(time_range)
        except ValueError as exc:
            return self._error(
                token=target_token,
                source=self.provider.name,
                message=str(exc),
                code="invalid_arguments",
            )

        cache_key = make_cache_key(
            "global", self.provider.name, target_token or "GLOBAL", time_range
        )
        try:
            cached = await self.cache.get_or_create(
                cache_key,
                self.settings.cache_ttl_global_seconds,
                lambda: self.provider.get_global_snapshot(
                    target_token=target_token, time_range=time_range
                ),
            )
        except ProviderError as exc:
            return self._from_provider_error(
                exc, token=target_token, source=self.provider.name
            )
        except Exception as exc:
            return self._error(
                token=target_token,
                source=self.provider.name,
                message=f"global market provider failed: {exc}",
                code="provider_error",
            )

        snapshot: GlobalSnapshot = cached.value
        errors: List[ToolError] = []

        correlation = None
        sample_size = 0
        relative = None
        if target_token:
            lookback_delta = parse_duration(time_range)
            anchor = (
                ensure_utc(snapshot.timestamp)
                if snapshot.timestamp is not None
                else utcnow()
            )
            cutoff = anchor - lookback_delta
            target_prices = [
                point
                for point in snapshot.target_prices
                if ensure_utc(point.timestamp) >= cutoff
            ]
            btc_prices = [
                point
                for point in snapshot.btc_prices
                if ensure_utc(point.timestamp) >= cutoff
            ]
            correlation, sample_size = calculate_correlation(
                target_prices, btc_prices
            )
            if correlation is None:
                errors.append(
                    ToolError(
                        code="correlation_unavailable",
                        message=(
                            "not enough synchronized target/BTC observations "
                            f"for correlation (sample_size={sample_size})"
                        ),
                        source=snapshot.source or self.provider.name,
                    )
                )
            relative = relative_performance(target_prices, btc_prices)
            if relative is None:
                errors.append(
                    ToolError(
                        code="relative_performance_unavailable",
                        message="target/BTC price history is insufficient",
                        source=snapshot.source or self.provider.name,
                    )
                )

        metrics = {
            "btc_change_24h_pct": snapshot.btc_change_24h_pct,
            "eth_change_24h_pct": snapshot.eth_change_24h_pct,
            "total_market_cap_change_24h_pct": snapshot.total_market_cap_change_24h_pct,
            "market_volatility_pct": snapshot.market_volatility_pct,
        }
        regime, reasons, used = classify_regime(metrics)
        if regime is None:
            errors.append(
                ToolError(
                    code="regime_unavailable",
                    message=(
                        "not enough independent metrics to classify the market "
                        "regime; this is not a neutral classification"
                    ),
                    source=snapshot.source or self.provider.name,
                )
            )

        key_values = [
            snapshot.btc_price_usd,
            snapshot.btc_change_24h_pct,
            snapshot.eth_price_usd,
            snapshot.eth_change_24h_pct,
            snapshot.total_market_cap_usd,
            snapshot.btc_dominance_pct,
        ]
        if all(value is None for value in key_values):
            data = self._to_data(
                snapshot,
                target_token,
                time_range,
                correlation,
                sample_size,
                relative,
                regime,
                reasons,
                used,
            )
            return self._unavailable(
                token=target_token,
                source=snapshot.source or self.provider.name,
                message="global market data is unavailable",
                code="no_data",
                data=data,
                extra={"cache_hit": cached.cache_hit},
            )

        data = self._to_data(
            snapshot,
            target_token,
            time_range,
            correlation,
            sample_size,
            relative,
            regime,
            reasons,
            used,
        )

        if snapshot.timestamp is None:
            data_timestamp = None
            stale = False
        else:
            data_timestamp = ensure_utc(snapshot.timestamp)
            stale = (
                utcnow() - data_timestamp
            ).total_seconds() > max(300.0, self.settings.cache_ttl_global_seconds * 2)

        return self._success(
            data,
            token=target_token,
            source=snapshot.source or self.provider.name,
            data_timestamp=data_timestamp,
            stale=stale,
            extra={
                "cache_hit": cached.cache_hit,
                "cache_age_seconds": cached.age_seconds,
                "provider": self.provider.name,
                "time_range": time_range,
                "correlation_lookback": time_range if target_token else None,
                "correlation_sample_size": sample_size if target_token else None,
            },
            errors=_dedupe_errors(errors),
        )

    @staticmethod
    def _to_data(
        snapshot: GlobalSnapshot,
        target_token: Optional[str],
        time_range: str,
        correlation: Optional[float],
        sample_size: int,
        relative: Optional[float],
        regime,
        reasons: List[str],
        used: List[str],
    ) -> GlobalMarketData:
        return GlobalMarketData(
            target_token=target_token,
            time_range=time_range,
            btc_price_usd=snapshot.btc_price_usd,
            btc_change_1h_pct=snapshot.btc_change_1h_pct,
            btc_change_24h_pct=snapshot.btc_change_24h_pct,
            eth_price_usd=snapshot.eth_price_usd,
            eth_change_1h_pct=snapshot.eth_change_1h_pct,
            eth_change_24h_pct=snapshot.eth_change_24h_pct,
            total_market_cap_usd=snapshot.total_market_cap_usd,
            total_market_cap_change_24h_pct=snapshot.total_market_cap_change_24h_pct,
            btc_dominance_pct=snapshot.btc_dominance_pct,
            btc_dominance_change_24h_pct=snapshot.btc_dominance_change_24h_pct,
            market_volatility_pct=snapshot.market_volatility_pct,
            target_btc_correlation=correlation,
            correlation_lookback=time_range if target_token else None,
            correlation_sample_size=sample_size if target_token else None,
            target_relative_performance_pct=relative,
            regime=regime,
            regime_reasons=reasons,
            metrics_used=used,
        )
