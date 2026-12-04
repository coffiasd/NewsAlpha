"""LLM function-calling tool registry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional, Type

from pydantic import BaseModel, Field, ValidationError, field_validator

from ..base import parse_duration, utcnow
from ..schemas import Metadata, ToolDefinition, ToolError, ToolResponse, ToolStatus


def _validate_duration(value: str) -> str:
    parse_duration(value)
    return value


class GetRecentNewsInput(BaseModel):
    token: Optional[str] = Field(
        default=None, description="Optional token symbol, e.g. HBAR or BTC."
    )
    time_range: str = Field(default="24h", description="Lookback, e.g. 1h, 24h, 7d.")
    limit: int = Field(default=20, ge=1, le=50, description="Maximum number of items.")
    event_types: Optional[List[str]] = Field(
        default=None, description="Optional event types such as listing or price_major_move."
    )

    @field_validator("time_range")
    @classmethod
    def _time_range(cls, value: str) -> str:
        return _validate_duration(value)

    @field_validator("token")
    @classmethod
    def _token(cls, value: Optional[str]) -> Optional[str]:
        return value.strip().upper() if value else None


class GetNewsDetailsInput(BaseModel):
    news_id: str = Field(
        min_length=1, description="News id, e.g. eqn_19026 or 19026."
    )


class GetTokenMarketDataInput(BaseModel):
    token: str = Field(min_length=1, description="Token symbol, e.g. HBAR.")
    timeframe: str = Field(
        default="1h", description="Candle timeframe: 1m, 5m, 15m, 30m, 1h, 4h, 1d."
    )
    lookback: str = Field(default="24h", description="Indicator lookback, e.g. 24h, 7d.")
    include_ohlcv: bool = Field(
        default=False, description="Include raw OHLCV candles in the response."
    )

    @field_validator("token")
    @classmethod
    def _token(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("timeframe")
    @classmethod
    def _timeframe(cls, value: str) -> str:
        allowed = {"1m", "5m", "15m", "30m", "1h", "4h", "1d"}
        value = value.strip().lower()
        if value not in allowed:
            raise ValueError(f"timeframe must be one of {sorted(allowed)}")
        return value

    @field_validator("lookback")
    @classmethod
    def _lookback(cls, value: str) -> str:
        return _validate_duration(value)


class GetMarketLiquidityInput(BaseModel):
    token: str = Field(min_length=1, description="Token symbol, e.g. HBAR.")
    trade_size_usd: Optional[float] = Field(
        default=None, gt=0, description="Optional trade size in USD for slippage simulation."
    )
    venue: Optional[str] = Field(
        default=None, description="Optional venue, e.g. saucerswap or a CEX name."
    )

    @field_validator("token")
    @classmethod
    def _token(cls, value: str) -> str:
        return value.strip().upper()


class GetTokenOnchainActivityInput(BaseModel):
    token: str = Field(min_length=1, description="Token symbol, e.g. HBAR.")
    time_range: str = Field(default="24h", description="Lookback, e.g. 24h.")
    network: str = Field(default="hedera", description="Network, initially hedera.")

    @field_validator("token")
    @classmethod
    def _token(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("time_range")
    @classmethod
    def _time_range(cls, value: str) -> str:
        return _validate_duration(value)

    @field_validator("network")
    @classmethod
    def _network(cls, value: str) -> str:
        return value.strip().lower()


class GetGlobalMarketRegimeInput(BaseModel):
    target_token: Optional[str] = Field(
        default=None, description="Optional token for BTC correlation/relative performance."
    )
    time_range: str = Field(default="24h", description="Lookback, e.g. 24h.")

    @field_validator("target_token")
    @classmethod
    def _target_token(cls, value: Optional[str]) -> Optional[str]:
        return value.strip().upper() if value else None

    @field_validator("time_range")
    @classmethod
    def _time_range(cls, value: str) -> str:
        return _validate_duration(value)


@dataclass
class ToolSpec:
    name: str
    description: str
    input_model: Type[BaseModel]
    handler: Callable[..., Awaitable[ToolResponse[Any]]]


class ToolRegistry:
    def __init__(self, tools: List[ToolSpec]) -> None:
        self._tools: Dict[str, ToolSpec] = {}
        for tool in tools:
            if tool.name in self._tools:
                raise ValueError(f"duplicate tool name: {tool.name}")
            self._tools[tool.name] = tool

    def names(self) -> List[str]:
        return list(self._tools.keys())

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"unknown tool: {name}") from exc

    def definitions(self) -> List[ToolDefinition]:
        return [
            ToolDefinition(
                name=spec.name,
                description=spec.description,
                parameters=spec.input_model.model_json_schema(),
            )
            for spec in self._tools.values()
        ]

    def openai_tools(self) -> List[Dict[str, Any]]:
        """OpenAI / compatible function-calling schema."""

        return [
            {
                "type": "function",
                "function": {
                    "name": definition.name,
                    "description": definition.description,
                    "parameters": definition.parameters,
                },
            }
            for definition in self.definitions()
        ]

    def langchain_tools(self) -> List[Any]:
        """LangChain StructuredTool list (optional dependency).

        This is the adapter used by the Hedera Agent Kit / LangChain agent.
        """

        try:
            from langchain_core.tools import StructuredTool
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise ImportError(
                "langchain-core is required for langchain_tools(); install it "
                "with `pip install langchain-core`."
            ) from exc

        tools: List[Any] = []
        for spec in self._tools.values():

            async def _run(_spec: ToolSpec = spec, **kwargs: Any) -> Dict[str, Any]:
                response = await self.call(_spec.name, **kwargs)
                return response.model_dump(mode="json")

            tools.append(
                StructuredTool.from_function(
                    coroutine=_run,
                    name=spec.name,
                    description=spec.description,
                    args_schema=spec.input_model,
                )
            )
        return tools

    async def call(self, name: str, **kwargs: Any) -> ToolResponse[Any]:
        try:
            spec = self.get(name)
        except KeyError as exc:
            return ToolResponse(
                tool=name,
                status=ToolStatus.ERROR,
                data=None,
                metadata=Metadata(source="tool_registry", retrieved_at=utcnow()),
                errors=[
                    ToolError(
                        code="unknown_tool",
                        message=str(exc),
                        source="tool_registry",
                    )
                ],
            )

        try:
            payload = spec.input_model(**kwargs)
        except ValidationError as exc:
            return ToolResponse(
                tool=name,
                status=ToolStatus.ERROR,
                token=kwargs.get("token") if isinstance(kwargs.get("token"), str) else None,
                data=None,
                metadata=Metadata(source="tool_registry", retrieved_at=utcnow()),
                errors=[
                    ToolError(
                        code="invalid_arguments",
                        message=exc.json(),
                        source="tool_registry",
                    )
                ],
            )

        try:
            return await spec.handler(**payload.model_dump())
        except Exception as exc:
            return ToolResponse(
                tool=name,
                status=ToolStatus.ERROR,
                token=getattr(payload, "token", None),
                data=None,
                metadata=Metadata(source="tool_registry", retrieved_at=utcnow()),
                errors=[
                    ToolError(
                        code="tool_execution_error",
                        message=f"{type(exc).__name__}: {exc}",
                        source="tool_registry",
                    )
                ],
            )


def build_registry(app: Any) -> ToolRegistry:
    """Wire the six tools to the MarketIntelligence services."""

    return ToolRegistry(
        [
            ToolSpec(
                name="get_recent_crypto_news",
                description=(
                    "Fetch recent crypto news, optionally filtered by token, "
                    "time range and event type. Returns deduplicated normalized items."
                ),
                input_model=GetRecentNewsInput,
                handler=app.news.get_recent_crypto_news,
            ),
            ToolSpec(
                name="get_news_details",
                description="Fetch full details for a single news item by id.",
                input_model=GetNewsDetailsInput,
                handler=app.news.get_news_details,
            ),
            ToolSpec(
                name="get_token_market_data",
                description=(
                    "Get current price, 1h/4h/24h changes, 24h high/low, volume, "
                    "RSI(14), EMA(20/50), ATR(14) and VWAP for a token."
                ),
                input_model=GetTokenMarketDataInput,
                handler=app.price.get_token_market_data,
            ),
            ToolSpec(
                name="get_market_liquidity",
                description=(
                    "Get order-book or AMM liquidity: spread, depth, imbalance, "
                    "buy/sell volume, slippage and price impact."
                ),
                input_model=GetMarketLiquidityInput,
                handler=app.liquidity.get_market_liquidity,
            ),
            ToolSpec(
                name="get_token_onchain_activity",
                description=(
                    "Get Hedera on-chain activity: transfers, large transfers, "
                    "DEX flows, active traders and LP changes where reliable."
                ),
                input_model=GetTokenOnchainActivityInput,
                handler=app.onchain.get_token_onchain_activity,
            ),
            ToolSpec(
                name="get_global_market_regime",
                description=(
                    "Get BTC/ETH/market-cap context, BTC correlation and a "
                    "risk_on/risk_off/neutral/high_volatility regime."
                ),
                input_model=GetGlobalMarketRegimeInput,
                handler=app.global_market.get_global_market_regime,
            ),
        ]
    )
