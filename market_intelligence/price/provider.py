"""Price provider interfaces and free live adapters.

Primary: Binance public spot klines (no API key).
Fallback: OKX public candles (no API key) because Binance can return HTTP 451
in some regions.

Both providers normalize to the same OHLCVSeries contract. Indicators are
calculated locally by PriceService.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from ..config import Settings
from ..errors import ProviderError
from ..http.client import HttpClient
from .models import OHLCVSeries, PriceCandle

TIMEFRAME_DELTAS = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "30m": timedelta(minutes=30),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
}
BINANCE_INTERVALS = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "1h",
    "4h": "4h",
    "1d": "1d",
}
OKX_BARS = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "1H",
    "4h": "4H",
    "1d": "1D",
}
KRAKEN_INTERVALS = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "4h": 240,
    "1d": 1440,
}


def _binance_symbol(token: str) -> str:
    raw = token.strip().upper().replace("/", "").replace("-", "")
    if raw.endswith("USDT") or raw.endswith("USDC"):
        return raw
    return f"{raw}USDT"


def _okx_inst_id(token: str) -> str:
    raw = token.strip().upper().replace("/", "-")
    if "-" in raw:
        return raw
    for quote in ("USDT", "USDC"):
        if raw.endswith(quote):
            return f"{raw[:-len(quote)]}-{quote}"
    return f"{raw}-USDT"


def _kraken_pair(token: str) -> str:
    raw = token.strip().upper().replace("/", "").replace("-", "")
    base = raw
    for quote in ("USDT", "USDC", "USD"):
        if raw.endswith(quote):
            base = raw[:-len(quote)]
            break
    if base == "BTC":
        base = "XBT"
    return f"{base}USD"


def _float(value) -> float:
    return float(value)


def _close_time(open_time: datetime, delta: timedelta, now: datetime) -> datetime:
    nominal = open_time + delta
    if nominal > now:
        return now if now > open_time else nominal
    return nominal


class PriceProvider:
    name = "price_provider"

    async def get_ohlcv(
        self, *, token: str, timeframe: str, limit: int
    ) -> OHLCVSeries:  # pragma: no cover - interface
        raise NotImplementedError


class StubPriceProvider(PriceProvider):
    name = "stub_price"

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        raise ProviderError(
            "provider_not_configured",
            "No price provider configured. Set PRICE_PROVIDER=auto (Binance with "
            "OKX fallback) or pass a provider instance.",
            source=self.name,
        )


class BinancePriceProvider(PriceProvider):
    name = "binance"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        self.base_url = settings.binance_base_url.rstrip("/")

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        interval = BINANCE_INTERVALS.get(timeframe)
        if interval is None:
            raise ProviderError(
                "unsupported_timeframe",
                f"unsupported timeframe {timeframe!r}",
                source=self.name,
            )

        limit = max(1, min(int(limit), 1000))
        payload = await self.http.get_json(
            f"{self.base_url}/api/v3/klines",
            params={
                "symbol": _binance_symbol(token),
                "interval": interval,
                "limit": limit,
            },
            source=self.name,
        )
        if not isinstance(payload, list) or not payload:
            raise ProviderError(
                "no_data",
                f"Binance returned no klines for {token}",
                source=self.name,
            )

        candles: List[PriceCandle] = []
        now = datetime.now(timezone.utc)
        delta = TIMEFRAME_DELTAS[timeframe]
        for row in payload:
            try:
                open_time = datetime.fromtimestamp(int(row[0]) / 1000.0, tz=timezone.utc)
                close_time = _close_time(open_time, delta, now)
                candle = PriceCandle(
                    open_time=open_time,
                    close_time=close_time,
                    open_usd=_float(row[1]),
                    high_usd=_float(row[2]),
                    low_usd=_float(row[3]),
                    close_usd=_float(row[4]),
                    volume_base=_float(row[5]),
                    volume_quote_usd=_float(row[7]),
                )
                candles.append(candle)
            except (TypeError, ValueError, IndexError):
                continue

        if not candles:
            raise ProviderError(
                "no_data",
                f"Binance returned no valid klines for {token}",
                source=self.name,
            )

        candles.sort(key=lambda candle: candle.open_time)
        return OHLCVSeries(
            token=token.upper(),
            timeframe=timeframe,
            quote_currency="USDT",
            source=self.name,
            candles=candles,
        )


class OKXPriceProvider(PriceProvider):
    name = "okx"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        self.base_url = settings.okx_base_url.rstrip("/")

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        bar = OKX_BARS.get(timeframe)
        if bar is None:
            raise ProviderError(
                "unsupported_timeframe",
                f"unsupported timeframe {timeframe!r}",
                source=self.name,
            )

        limit = max(1, min(int(limit), 300))
        payload = await self.http.get_json(
            f"{self.base_url}/api/v5/market/candles",
            params={"instId": _okx_inst_id(token), "bar": bar, "limit": limit},
            source=self.name,
        )
        if not isinstance(payload, dict) or payload.get("code") != "0":
            message = payload.get("msg") if isinstance(payload, dict) else "invalid response"
            raise ProviderError(
                "http_error",
                f"OKX error: {message}",
                source=self.name,
            )

        rows = payload.get("data")
        if not isinstance(rows, list) or not rows:
            raise ProviderError(
                "no_data",
                f"OKX returned no candles for {token}",
                source=self.name,
            )

        candles: List[PriceCandle] = []
        now = datetime.now(timezone.utc)
        delta = TIMEFRAME_DELTAS[timeframe]
        for row in reversed(rows):  # OKX returns newest first
            try:
                open_time = datetime.fromtimestamp(int(row[0]) / 1000.0, tz=timezone.utc)
                close_time = _close_time(open_time, delta, now)
                candle = PriceCandle(
                    open_time=open_time,
                    close_time=close_time,
                    open_usd=_float(row[1]),
                    high_usd=_float(row[2]),
                    low_usd=_float(row[3]),
                    close_usd=_float(row[4]),
                    volume_base=_float(row[5]),
                    volume_quote_usd=_float(row[7]),
                )
                candles.append(candle)
            except (TypeError, ValueError, IndexError):
                continue

        if not candles:
            raise ProviderError(
                "no_data",
                f"OKX returned no valid candles for {token}",
                source=self.name,
            )

        candles.sort(key=lambda candle: candle.open_time)
        return OHLCVSeries(
            token=token.upper(),
            timeframe=timeframe,
            quote_currency="USDT",
            source=self.name,
            candles=candles,
        )


class KrakenPriceProvider(PriceProvider):
    """Kraken public OHLC fallback (no API key)."""

    name = "kraken"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        self.base_url = "https://api.kraken.com"

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        interval = KRAKEN_INTERVALS.get(timeframe)
        if interval is None:
            raise ProviderError(
                "unsupported_timeframe",
                f"unsupported timeframe {timeframe!r}",
                source=self.name,
            )

        pair = _kraken_pair(token)
        payload = await self.http.get_json(
            f"{self.base_url}/0/public/OHLC",
            params={"pair": pair, "interval": interval},
            source=self.name,
        )
        if not isinstance(payload, dict) or payload.get("error"):
            message = payload.get("error") if isinstance(payload, dict) else "invalid response"
            raise ProviderError(
                "http_error",
                f"Kraken error: {message}",
                source=self.name,
            )

        result = payload.get("result") or {}
        rows = result.get(pair)
        if rows is None:
            rows = next(
                (value for key, value in result.items() if key != "last"),
                None,
            )
        if not isinstance(rows, list) or not rows:
            raise ProviderError(
                "no_data",
                f"Kraken returned no OHLC for {pair}",
                source=self.name,
            )

        candles: List[PriceCandle] = []
        now = datetime.now(timezone.utc)
        delta = TIMEFRAME_DELTAS[timeframe]
        for row in rows[-max(1, int(limit)):]:
            try:
                open_time = datetime.fromtimestamp(int(row[0]), tz=timezone.utc)
                close_time = _close_time(open_time, delta, now)
                volume_base = _float(row[6])
                vwap = _float(row[5])
                close_price = _float(row[4])
                quote_volume = vwap * volume_base if vwap > 0 else close_price * volume_base
                candle = PriceCandle(
                    open_time=open_time,
                    close_time=close_time,
                    open_usd=_float(row[1]),
                    high_usd=_float(row[2]),
                    low_usd=_float(row[3]),
                    close_usd=close_price,
                    volume_base=volume_base,
                    volume_quote_usd=quote_volume,
                )
                candles.append(candle)
            except (TypeError, ValueError, IndexError):
                continue

        if not candles:
            raise ProviderError(
                "no_data",
                f"Kraken returned no valid OHLC for {pair}",
                source=self.name,
            )

        candles.sort(key=lambda candle: candle.open_time)
        return OHLCVSeries(
            token=token.upper(),
            timeframe=timeframe,
            quote_currency="USD",
            source=self.name,
            candles=candles,
        )


class FallbackPriceProvider(PriceProvider):
    """Try providers in order; useful for Binance geo-blocks / outages."""

    name = "auto_price"

    def __init__(self, providers: List[PriceProvider]) -> None:
        if not providers:
            raise ValueError("at least one provider is required")
        self.providers = providers

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        errors: List[str] = []
        for provider in self.providers:
            try:
                return await provider.get_ohlcv(
                    token=token, timeframe=timeframe, limit=limit
                )
            except ProviderError as exc:
                errors.append(f"{provider.name}:{exc.code}:{exc.message}")
            except Exception as exc:  # defensive; keep trying the next provider
                errors.append(f"{provider.name}:{type(exc).__name__}:{exc}")
        raise ProviderError(
            "no_data",
            "all price providers failed: " + " | ".join(errors),
            source=self.name,
        )


class StaticPriceProvider(PriceProvider):
    """Fixture provider for tests, examples and offline development."""

    name = "fixture_price"

    def __init__(self, series: Dict[str, OHLCVSeries]) -> None:
        self._series = {key.upper(): value for key, value in series.items()}

    async def get_ohlcv(self, *, token: str, timeframe: str, limit: int) -> OHLCVSeries:
        series = self._series.get(token.upper())
        if series is None:
            raise ProviderError(
                "no_data",
                f"no fixture OHLCV for {token.upper()}",
                source=self.name,
            )
        if series.timeframe != timeframe:
            raise ProviderError(
                "no_data",
                f"fixture timeframe {series.timeframe} does not match {timeframe}",
                source=self.name,
            )
        return series.model_copy(update={"candles": list(series.candles)[-limit:]})
