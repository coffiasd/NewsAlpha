"""Binance spot order-book liquidity provider (free, no key).

Uses the public market-data host by default:
  GET /api/v3/depth?symbol=HBARUSDT&limit=100
  GET /api/v3/ticker/24hr?symbol=HBARUSDT

This is a real CEX order book, so bid/ask, depth, imbalance and slippage are
computed from actual levels. SaucerSwap remains a separate AMM provider.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from ..config import Settings
from ..errors import ProviderError
from ..http.client import HttpClient
from .models import (
    LiquiditySnapshot,
    MarketType,
    OrderBookLevel,
    OrderBookSnapshot,
)
from .provider import LiquidityProvider


def _binance_symbol(token: str) -> str:
    raw = token.strip().upper().replace("/", "").replace("-", "")
    if raw.endswith("USDT") or raw.endswith("USDC"):
        return raw
    return f"{raw}USDT"


def _level_rows(rows: Any) -> list:
    levels = []
    if not isinstance(rows, list):
        return levels
    for row in rows:
        try:
            price = float(row[0])
            quantity = float(row[1])
            if price <= 0 or quantity <= 0:
                continue
            levels.append(
                OrderBookLevel(
                    price_usd=price,
                    size_base=quantity,
                    size_usd=price * quantity,
                )
            )
        except (TypeError, ValueError, IndexError):
            continue
    return levels


class BinanceLiquidityProvider(LiquidityProvider):
    name = "binance_spot"

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        self.base_url = settings.binance_base_url.rstrip("/")

    async def get_liquidity(
        self,
        *,
        token: str,
        trade_size_usd: Optional[float],
        venue: Optional[str],
    ) -> LiquiditySnapshot:
        symbol = _binance_symbol(token)
        try:
            depth, ticker, klines = await asyncio.gather(
                self.http.get_json(
                    f"{self.base_url}/api/v3/depth",
                    params={"symbol": symbol, "limit": 100},
                    source=self.name,
                ),
                self.http.get_json(
                    f"{self.base_url}/api/v3/ticker/24hr",
                    params={"symbol": symbol},
                    source=self.name,
                ),
                self.http.get_json(
                    f"{self.base_url}/api/v3/klines",
                    params={"symbol": symbol, "interval": "1h", "limit": 24},
                    source=self.name,
                ),
            )
        except ProviderError:
            raise

        if not isinstance(depth, dict):
            raise ProviderError(
                "invalid_response", "Binance depth response was invalid", source=self.name
            )
        bids = _level_rows(depth.get("bids"))
        asks = _level_rows(depth.get("asks"))
        if not bids or not asks:
            raise ProviderError(
                "no_data", f"Binance returned no order book for {symbol}", source=self.name
            )

        ticker = ticker if isinstance(ticker, dict) else {}
        quote_volume = _float_or_none(ticker.get("quoteVolume"))
        taker_buy_quote = _float_or_none(ticker.get("takerBuyQuoteAssetVolume"))
        buy_volume = taker_buy_quote
        sell_volume = (
            max(0.0, quote_volume - taker_buy_quote)
            if quote_volume is not None and taker_buy_quote is not None
            else None
        )

        # The single-symbol 24hr ticker may omit taker-buy fields. Klines row 7
        # is quote volume and row 10 is taker-buy quote volume.
        if isinstance(klines, list) and klines:
            quote_sum = 0.0
            taker_sum = 0.0
            valid = True
            for row in klines:
                try:
                    quote_sum += float(row[7])
                    taker_sum += float(row[10])
                except (TypeError, ValueError, IndexError):
                    valid = False
                    break
            if valid and quote_sum > 0:
                quote_volume = quote_sum
                buy_volume = taker_sum
                sell_volume = max(0.0, quote_sum - taker_sum)

        best_bid = _float_or_none(ticker.get("bidPrice"))
        best_ask = _float_or_none(ticker.get("askPrice"))

        now = datetime.now(timezone.utc)
        close_ms = ticker.get("closeTime")
        try:
            timestamp = (
                datetime.fromtimestamp(float(close_ms) / 1000.0, tz=timezone.utc)
                if close_ms is not None
                else now
            )
        except (TypeError, ValueError):
            timestamp = now

        available = sum((level.size_usd or 0.0) for level in bids + asks)
        return LiquiditySnapshot(
            venue="binance_spot",
            pair=symbol,
            market_type=MarketType.CEX_ORDERBOOK,
            timestamp=timestamp,
            best_bid_usd=best_bid or bids[0].price_usd,
            best_ask_usd=best_ask or asks[0].price_usd,
            order_book=OrderBookSnapshot(
                bids=bids,
                asks=asks,
                timestamp=timestamp,
            ),
            trade_size_usd=trade_size_usd,
            buy_volume_24h_usd=buy_volume,
            sell_volume_24h_usd=sell_volume,
            volume_24h_usd=quote_volume,
            available_liquidity_usd=available,
            liquidity_change_24h_pct=None,
        )


def _float_or_none(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
