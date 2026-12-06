"""Environment-backed settings.

All endpoints and TTLs are configurable; credentials are never hardcoded.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional


def _env_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return value.strip() if value is not None and value.strip() else default


def _env_optional(name: str) -> Optional[str]:
    value = os.getenv(name)
    return value.strip() if value is not None and value.strip() else None


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return float(raw)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # News (reuse the existing EQN News API)
    eqn_rest_url: str = "https://api.eqn.news/public/v1"
    eqn_news_channel: str = "all"
    user_agent: str = "NewsAlpha-MarketIntelligence/0.1"

    # HTTP behaviour
    http_timeout_seconds: float = 20.0
    http_max_retries: int = 3
    http_backoff_base_seconds: float = 0.5
    http_backoff_max_seconds: float = 8.0

    # TTL caches (seconds)
    cache_ttl_news_seconds: float = 45.0
    cache_ttl_price_seconds: float = 20.0
    cache_ttl_liquidity_seconds: float = 10.0
    cache_ttl_onchain_seconds: float = 45.0
    cache_ttl_global_seconds: float = 45.0

    # Provider selection. Default is "stub": no fabricated data.
    price_provider: str = "stub"
    liquidity_provider: str = "stub"
    onchain_provider: str = "stub"
    global_provider: str = "stub"

    # Future provider endpoints (safe placeholders, no credentials)
    hedera_mirror_url: str = "https://mainnet-public.mirrornode.hedera.com"
    hedera_testnet_mirror_url: str = "https://testnet.mirrornode.hedera.com"
    hedera_rpc_url: str = "https://testnet.hashio.io/api"
    hedera_network: str = "hedera"
    saucerswap_api_url: str = "https://test-api.saucerswap.finance"
    saucerswap_quoter_contract_id: str = "0.0.1390002"
    hedera_large_transfer_token: float = 100_000.0
    coingecko_base_url: str = "https://api.coingecko.com/api/v3"

    # Optional provider credentials (read from env, never logged)
    binance_api_key: Optional[str] = None
    coingecko_api_key: Optional[str] = None
    binance_base_url: str = "https://data-api.binance.vision"
    okx_base_url: str = "https://www.okx.com"

    # Optional Uniswap v3 venue (Ethereum mainnet, read-only + QuoterV2)
    uniswap_rpc_url: str = "https://ethereum-rpc.publicnode.com"
    uniswap_pool_address: str = "0x99ac8cA7087fA4A2A1FB6357269965A2014ABc35"
    uniswap_quoter_address: str = "0x61fFE014bA17989E743c5F6cB21bF9697530B21e"
    uniswap_fee: int = 3000
    uniswap_wbtc_address: str = "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599"
    uniswap_usdc_address: str = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"

    @classmethod
    def from_env(cls) -> "Settings":
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:  # pragma: no cover - dotenv is a declared dependency
            pass

        return cls(
            eqn_rest_url=_env_str("EQN_REST_URL", "https://api.eqn.news/public/v1").rstrip("/"),
            eqn_news_channel=_env_str("EQN_NEWS_CHANNEL", "all"),
            user_agent=_env_str("NEWSALPHA_USER_AGENT", "NewsAlpha-MarketIntelligence/0.1"),
            http_timeout_seconds=_env_float("HTTP_TIMEOUT_SECONDS", 20.0),
            http_max_retries=_env_int("HTTP_MAX_RETRIES", 3),
            http_backoff_base_seconds=_env_float("HTTP_BACKOFF_BASE_SECONDS", 0.5),
            http_backoff_max_seconds=_env_float("HTTP_BACKOFF_MAX_SECONDS", 8.0),
            cache_ttl_news_seconds=_env_float("CACHE_TTL_NEWS_SECONDS", 45.0),
            cache_ttl_price_seconds=_env_float("CACHE_TTL_PRICE_SECONDS", 20.0),
            cache_ttl_liquidity_seconds=_env_float("CACHE_TTL_LIQUIDITY_SECONDS", 10.0),
            cache_ttl_onchain_seconds=_env_float("CACHE_TTL_ONCHAIN_SECONDS", 45.0),
            cache_ttl_global_seconds=_env_float("CACHE_TTL_GLOBAL_SECONDS", 45.0),
            price_provider=_env_str("PRICE_PROVIDER", "stub").lower(),
            liquidity_provider=_env_str("LIQUIDITY_PROVIDER", "stub").lower(),
            onchain_provider=_env_str("ONCHAIN_PROVIDER", "stub").lower(),
            global_provider=_env_str("GLOBAL_PROVIDER", "stub").lower(),
            hedera_mirror_url=_env_str(
                "HEDERA_MIRROR_URL", "https://mainnet-public.mirrornode.hedera.com"
            ).rstrip("/"),
            hedera_testnet_mirror_url=_env_str(
                "HEDERA_TESTNET_MIRROR_URL", "https://testnet.mirrornode.hedera.com"
            ).rstrip("/"),
            hedera_rpc_url=_env_str(
                "HEDERA_RPC_URL", "https://testnet.hashio.io/api"
            ).rstrip("/"),
            hedera_network=_env_str("HEDERA_NETWORK", "hedera").lower(),
            saucerswap_api_url=_env_str(
                "SAUCERSWAP_API_URL", "https://test-api.saucerswap.finance"
            ).rstrip("/"),
            saucerswap_quoter_contract_id=_env_str(
                "SAUCERSWAP_QUOTER_CONTRACT_ID", "0.0.1390002"
            ),
            hedera_large_transfer_token=_env_float(
                "HEDERA_LARGE_TRANSFER_TOKEN", 100_000.0
            ),
            coingecko_base_url=_env_str(
                "COINGECKO_BASE_URL", "https://api.coingecko.com/api/v3"
            ).rstrip("/"),
            binance_api_key=_env_optional("BINANCE_API_KEY"),
            coingecko_api_key=_env_optional("COINGECKO_API_KEY"),
            binance_base_url=_env_str("BINANCE_BASE_URL", "https://data-api.binance.vision").rstrip("/"),
            okx_base_url=_env_str("OKX_BASE_URL", "https://www.okx.com").rstrip("/"),
            uniswap_rpc_url=_env_str(
                "UNISWAP_RPC_URL", "https://ethereum-rpc.publicnode.com"
            ).rstrip("/"),
            uniswap_pool_address=_env_str(
                "UNISWAP_POOL_ADDRESS",
                "0x99ac8cA7087fA4A2A1FB6357269965A2014ABc35",
            ),
            uniswap_quoter_address=_env_str(
                "UNISWAP_QUOTER_ADDRESS",
                "0x61fFE014bA17989E743c5F6cB21bF9697530B21e",
            ),
            uniswap_fee=_env_int("UNISWAP_FEE", 3000),
            uniswap_wbtc_address=_env_str(
                "UNISWAP_WBTC_ADDRESS",
                "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599",
            ),
            uniswap_usdc_address=_env_str(
                "UNISWAP_USDC_ADDRESS",
                "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
            ),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
