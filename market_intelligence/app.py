"""MarketIntelligence facade: one object that owns the five services."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .cache.manager import TTLCache
from .config import Settings, get_settings
from .global_market.provider import (
    CoinGeckoGlobalMarketProvider,
    GlobalMarketProvider,
    StubGlobalMarketProvider,
)
from .global_market.service import GlobalMarketService
from .http.client import HttpClient
from .liquidity.binance import BinanceLiquidityProvider
from .liquidity.provider import LiquidityProvider, StubLiquidityProvider
from .liquidity.saucerswap import SaucerSwapLiquidityProvider
from .liquidity.service import LiquidityService
from .liquidity.uniswap_v3 import UniswapV3LiquidityProvider
from .news.provider import EqnNewsProvider, NewsProvider
from .news.service import NewsService
from .onchain.hedera import HederaMirrorOnchainProvider
from .onchain.provider import OnchainProvider, StubOnchainProvider
from .onchain.service import OnchainService
from .price.provider import (
    BinancePriceProvider,
    FallbackPriceProvider,
    KrakenPriceProvider,
    OKXPriceProvider,
    PriceProvider,
    StubPriceProvider,
)
from .price.service import PriceService
from .schemas import ToolDefinition, ToolResponse
from .tools.registry import ToolRegistry, build_registry


class MarketIntelligence:
    def __init__(
        self,
        *,
        settings: Optional[Settings] = None,
        http: Optional[HttpClient] = None,
        cache: Optional[TTLCache] = None,
        news_provider: Optional[NewsProvider] = None,
        price_provider: Optional[PriceProvider] = None,
        liquidity_provider: Optional[LiquidityProvider] = None,
        onchain_provider: Optional[OnchainProvider] = None,
        global_provider: Optional[GlobalMarketProvider] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._owns_http = http is None
        self.http = http or HttpClient(
            timeout_seconds=self.settings.http_timeout_seconds,
            max_retries=self.settings.http_max_retries,
            backoff_base_seconds=self.settings.http_backoff_base_seconds,
            backoff_max_seconds=self.settings.http_backoff_max_seconds,
            user_agent=self.settings.user_agent,
        )
        self.cache = cache or TTLCache()

        self.news = NewsService(
            self.settings,
            self.http,
            self.cache,
            news_provider or EqnNewsProvider(self.settings, self.http),
        )
        self.price = PriceService(
            self.settings,
            self.http,
            self.cache,
            price_provider or self._price_provider(),
        )
        self.liquidity = LiquidityService(
            self.settings,
            self.http,
            self.cache,
            liquidity_provider or self._liquidity_provider(),
        )
        self.onchain = OnchainService(
            self.settings,
            self.http,
            self.cache,
            onchain_provider or self._onchain_provider(),
        )
        self.global_market = GlobalMarketService(
            self.settings,
            self.http,
            self.cache,
            global_provider or self._global_provider(),
        )
        self.registry = build_registry(self)

    def _price_provider(self) -> PriceProvider:
        name = (self.settings.price_provider or "").strip().lower()
        if name in {"stub", ""}:
            return StubPriceProvider()
        if name == "binance":
            return BinancePriceProvider(self.settings, self.http)
        if name == "okx":
            return OKXPriceProvider(self.settings, self.http)
        if name == "kraken":
            return KrakenPriceProvider(self.settings, self.http)
        if name in {"auto", "binance_okx"}:
            return FallbackPriceProvider(
                [
                    BinancePriceProvider(self.settings, self.http),
                    KrakenPriceProvider(self.settings, self.http),
                    OKXPriceProvider(self.settings, self.http),
                ]
            )
        raise ValueError(f"price provider {name!r} is not implemented yet")

    def _liquidity_provider(self) -> LiquidityProvider:
        name = (self.settings.liquidity_provider or "").strip().lower()
        if name in {"stub", ""}:
            return StubLiquidityProvider()
        if name in {"binance", "binance_spot", "auto"}:
            return BinanceLiquidityProvider(self.settings, self.http)
        if name in {"saucerswap", "saucerswap_v2"}:
            return SaucerSwapLiquidityProvider(self.settings, self.http)
        if name in {"uniswap", "uniswap_v3"}:
            return UniswapV3LiquidityProvider(self.settings, self.http)
        raise ValueError(
            f"liquidity provider {name!r} is not implemented yet"
        )

    def _onchain_provider(self) -> OnchainProvider:
        name = (self.settings.onchain_provider or "").strip().lower()
        if name in {"stub", ""}:
            return StubOnchainProvider()
        if name in {"hedera", "hedera_mirror", "auto"}:
            return HederaMirrorOnchainProvider(self.settings, self.http)
        raise ValueError(
            f"onchain provider {name!r} is not implemented yet"
        )

    def _global_provider(self) -> GlobalMarketProvider:
        name = (self.settings.global_provider or "").strip().lower()
        if name in {"stub", ""}:
            return StubGlobalMarketProvider()
        if name in {"coingecko", "auto"}:
            return CoinGeckoGlobalMarketProvider(
                self.settings, self.http, history_provider=self.price.provider
            )
        raise ValueError(
            f"global provider {name!r} is not implemented yet"
        )

    def tool_definitions(self) -> List[ToolDefinition]:
        return self.registry.definitions()

    def openai_tools(self) -> List[Dict[str, Any]]:
        return self.registry.openai_tools()

    def langchain_tools(self) -> List[Any]:
        return self.registry.langchain_tools()

    async def call_tool(self, name: str, **kwargs: Any) -> ToolResponse[Any]:
        return await self.registry.call(name, **kwargs)

    async def close(self) -> None:
        if self._owns_http:
            await self.http.close()

    async def __aenter__(self) -> "MarketIntelligence":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()


def build_market_intelligence(**kwargs: Any) -> MarketIntelligence:
    return MarketIntelligence(**kwargs)
