"""Price action & technical data service."""

from __future__ import annotations

from datetime import timedelta
from typing import Dict, List, Optional, Sequence, Tuple

from ..base import BaseService, ensure_utc, parse_duration, utcnow
from ..cache.manager import make_cache_key
from ..errors import ProviderError
from ..schemas import ToolError, ToolResponse
from . import indicators
from .models import OHLCVSeries, PriceCandle, TokenMarketData
from .provider import PriceProvider

TIMEFRAME_SECONDS: Dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


def _dedupe_errors(errors: List[ToolError]) -> List[ToolError]:
    seen = set()
    result: List[ToolError] = []
    for error in errors:
        if error.code in seen:
            continue
        seen.add(error.code)
        result.append(error)
    return result


class PriceService(BaseService):
    tool_name = "get_token_market_data"

    def __init__(self, settings, http, cache, provider: PriceProvider) -> None:
        super().__init__(settings, http, cache)
        self.provider = provider

    async def get_token_market_data(
        self,
        *,
        token: str,
        timeframe: str = "1h",
        lookback: str = "24h",
        include_ohlcv: bool = False,
    ) -> ToolResponse[TokenMarketData]:
        token = (token or "").strip().upper()
        timeframe = (timeframe or "").strip().lower()
        lookback = (lookback or "").strip().lower()

        if not token:
            return self._error(
                token=None,
                source=self.provider.name,
                message="token is required",
                code="invalid_arguments",
            )
        if timeframe not in TIMEFRAME_SECONDS:
            return self._error(
                token=token,
                source=self.provider.name,
                message=f"unsupported timeframe {timeframe!r}",
                code="invalid_arguments",
            )
        try:
            lookback_delta = parse_duration(lookback)
        except ValueError as exc:
            return self._error(
                token=token,
                source=self.provider.name,
                message=str(exc),
                code="invalid_arguments",
            )

        tf_seconds = TIMEFRAME_SECONDS[timeframe]
        # We need at least 48h for the volume change and ~60 candles of warmup
        # for EMA50 / RSI14 / ATR14.
        needed_seconds = max(lookback_delta.total_seconds(), 48 * 3600)
        fetch_limit = max(120, int(needed_seconds / tf_seconds) + 60)
        fetch_limit = min(fetch_limit, 1000)

        cache_key = make_cache_key(
            "price", self.provider.name, token, timeframe, lookback
        )
        try:
            cached = await self.cache.get_or_create(
                cache_key,
                self.settings.cache_ttl_price_seconds,
                lambda: self.provider.get_ohlcv(
                    token=token, timeframe=timeframe, limit=fetch_limit
                ),
            )
        except ProviderError as exc:
            return self._from_provider_error(exc, token=token, source=self.provider.name)
        except Exception as exc:
            return self._error(
                token=token,
                source=self.provider.name,
                message=f"price provider failed: {exc}",
                code="provider_error",
            )

        series: OHLCVSeries = cached.value
        candles, errors = self._validate_candles(series.candles, tf_seconds)
        if not candles:
            return self._unavailable(
                token=token,
                source=series.source or self.provider.name,
                message="no valid OHLCV candles returned",
                code="no_data",
                extra={"cache_hit": cached.cache_hit},
            )

        now = candles[-1].close_time
        current_price = candles[-1].close_usd

        windows = {
            "1h": timedelta(hours=1),
            "4h": timedelta(hours=4),
            "24h": timedelta(hours=24),
        }
        changes: Dict[str, Optional[float]] = {}
        for label, delta in windows.items():
            if tf_seconds > delta.total_seconds():
                changes[label] = None
                errors.append(
                    ToolError(
                        code=f"metric_unavailable_change_{label}",
                        message=(
                            f"{timeframe} candles are too coarse for a {label} change"
                        ),
                        source=series.source,
                    )
                )
                continue
            past_price = self._price_at_or_before(candles, now - delta)
            changes[label] = (
                indicators.pct_change(current_price, past_price)
                if past_price is not None
                else None
            )
            if changes[label] is None:
                errors.append(
                    ToolError(
                        code=f"metric_unavailable_change_{label}",
                        message=f"not enough candles to calculate {label} change",
                        source=series.source,
                    )
                )

        last_24h = [
            candle
            for candle in candles
            if now - timedelta(hours=24) < candle.close_time <= now
        ]
        previous_24h = [
            candle
            for candle in candles
            if now - timedelta(hours=48) < candle.close_time <= now - timedelta(hours=24)
        ]

        high_24h = max((candle.high_usd for candle in last_24h), default=None)
        low_24h = min((candle.low_usd for candle in last_24h), default=None)
        volume_24h = self._sum_quote_volume(last_24h)
        volume_previous = self._sum_quote_volume(previous_24h)

        if high_24h is None or low_24h is None:
            errors.append(
                ToolError(
                    code="metric_unavailable_high_low_24h",
                    message="no candles inside the 24h window",
                    source=series.source,
                )
            )
        if volume_24h is None:
            errors.append(
                ToolError(
                    code="metric_unavailable_volume_24h",
                    message="quote volume is missing for one or more 24h candles",
                    source=series.source,
                )
            )
        if volume_previous is None or volume_24h is None:
            errors.append(
                ToolError(
                    code="metric_unavailable_volume_change",
                    message="need 48h of quote volume to calculate the 24h volume change",
                    source=series.source,
                )
            )
            volume_change = None
        else:
            volume_change = indicators.pct_change(volume_24h, volume_previous)
            if volume_change is None:
                errors.append(
                    ToolError(
                        code="metric_unavailable_volume_change",
                        message="previous 24h volume is zero",
                        source=series.source,
                    )
                )

        closes = [candle.close_usd for candle in candles]
        rsi_14 = indicators.rsi(closes, 14)
        ema_20 = indicators.ema(closes, 20)
        ema_50 = indicators.ema(closes, 50)
        atr_14 = indicators.atr(candles, 14)

        lookback_candles = [
            candle
            for candle in candles
            if now - lookback_delta < candle.close_time <= now
        ]
        vwap = indicators.vwap(lookback_candles)

        for name, value in (
            ("rsi_14", rsi_14),
            ("ema_20", ema_20),
            ("ema_50", ema_50),
            ("atr_14", atr_14),
            ("vwap", vwap),
        ):
            if value is None:
                errors.append(
                    ToolError(
                        code=f"metric_unavailable_{name}",
                        message=f"not enough valid candles to calculate {name}",
                        source=series.source,
                    )
                )

        stale = (
            utcnow() - ensure_utc(now)
        ).total_seconds() > max(2 * tf_seconds, 120)

        data = TokenMarketData(
            token=token,
            timeframe=timeframe,
            lookback=lookback,
            quote_currency=series.quote_currency,
            current_price_usd=current_price,
            change_1h_pct=changes["1h"],
            change_4h_pct=changes["4h"],
            change_24h_pct=changes["24h"],
            high_24h_usd=high_24h,
            low_24h_usd=low_24h,
            volume_24h_usd=volume_24h,
            volume_change_24h_pct=volume_change,
            rsi_14=rsi_14,
            ema_20_usd=ema_20,
            ema_50_usd=ema_50,
            atr_14_usd=atr_14,
            vwap_usd=vwap,
            candle_count=len(candles),
            ohlcv=candles if include_ohlcv else None,
        )

        return self._success(
            data,
            token=token,
            source=series.source,
            data_timestamp=now,
            stale=stale,
            extra={
                "cache_hit": cached.cache_hit,
                "cache_age_seconds": cached.age_seconds,
                "timeframe": timeframe,
                "lookback": lookback,
                "candle_count": len(candles),
                "quote_currency": series.quote_currency,
                "include_ohlcv": include_ohlcv,
            },
            errors=_dedupe_errors(errors),
        )

    @staticmethod
    def _validate_candles(
        candles: Sequence[PriceCandle], tf_seconds: int
    ) -> Tuple[List[PriceCandle], List[ToolError]]:
        errors: List[ToolError] = []
        cleaned: List[PriceCandle] = []
        seen = set()
        invalid_count = 0

        for candle in candles:
            try:
                open_time = ensure_utc(candle.open_time)
                close_time = ensure_utc(candle.close_time)
            except (TypeError, ValueError):
                invalid_count += 1
                continue

            values = (
                candle.open_usd,
                candle.high_usd,
                candle.low_usd,
                candle.close_usd,
            )
            if any(value <= 0 for value in values):
                invalid_count += 1
                continue
            if candle.high_usd < max(candle.open_usd, candle.close_usd):
                invalid_count += 1
                continue
            if candle.low_usd > min(candle.open_usd, candle.close_usd):
                invalid_count += 1
                continue
            if candle.high_usd < candle.low_usd:
                invalid_count += 1
                continue
            if open_time in seen:
                invalid_count += 1
                continue
            seen.add(open_time)
            cleaned.append(
                candle.model_copy(
                    update={"open_time": open_time, "close_time": close_time}
                )
            )

        cleaned.sort(key=lambda item: item.open_time)

        if invalid_count:
            errors.append(
                ToolError(
                    code="invalid_candles",
                    message=f"dropped {invalid_count} invalid or duplicate candles",
                    source=None,
                )
            )

        for previous, current in zip(cleaned, cleaned[1:]):
            gap = (current.open_time - previous.open_time).total_seconds()
            if gap > tf_seconds * 1.5:
                errors.append(
                    ToolError(
                        code="candle_gap",
                        message="OHLCV series contains missing candles",
                        source=None,
                    )
                )
                break

        return cleaned, _dedupe_errors(errors)

    @staticmethod
    def _price_at_or_before(
        candles: Sequence[PriceCandle], target
    ) -> Optional[float]:
        for candle in reversed(candles):
            if candle.close_time <= target:
                return candle.close_usd
        return None

    @staticmethod
    def _sum_quote_volume(candles: Sequence[PriceCandle]) -> Optional[float]:
        if not candles:
            return None
        total = 0.0
        for candle in candles:
            if candle.volume_quote_usd is None:
                return None
            total += candle.volume_quote_usd
        return total
