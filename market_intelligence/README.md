# Market Intelligence Tools

Five independently callable data tools for the NewsAlpha autonomous news-trading
agent. They provide **information**, not trading decisions: no BUY/SELL logic,
no wallet signing, and no LLM calls inside the tools.

## Status

| Dimension | Tool(s) | Status |
|---|---|---|
| 1. Crypto news | `get_recent_crypto_news`, `get_news_details` | Live — reuses the existing EQN News REST API |
| 2. Price action | `get_token_market_data` | Live — Binance public klines, Kraken/OKX fallback |
| 3. Liquidity & order flow | `get_market_liquidity` | Live — Binance spot order book; SaucerSwap V2 AMM provider available |
| 4. On-chain intelligence | `get_token_onchain_activity` | Live (partial) — Hedera Mirror Node native HBAR transfers |
| 5. Global market regime | `get_global_market_regime` | Live — CoinGecko global metrics + Binance/BTC history |

On-chain v1 reports real sampled HBAR CRYPTOTRANSFER data. Metrics that need
labeled addresses, holder deltas or SaucerSwap swap-level data stay `null`
with an explicit explanation. AMM order-book fields are never invented.

## Quick start

```bash
cd /path/to/NewsAlpha

python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # tests + optional LangChain adapter

cp .env.example .env                  # edit only if needed

# Offline demo (all five dimensions with deterministic fixtures)
python examples/run_tools.py --mock --tool all

# Live news and price
python examples/run_tools.py --tool get_recent_crypto_news --token HBAR --time-range 30d
python examples/run_tools.py --tool get_token_market_data --token HBAR

# Tests
pytest -q
```

> The code is compatible with Python 3.9+ (the current workspace interpreter);
> Python 3.11+ is recommended per the project requirements.

## Architecture

```text
market_intelligence/
├── app.py                  # MarketIntelligence facade
├── base.py                 # time parsing, metadata, response envelopes
├── config.py               # env-backed Settings
├── schemas.py              # ToolResponse / Metadata / ToolError
├── errors.py               # ProviderError
├── fixtures.py             # deterministic fixture providers (tests/examples)
├── cache/manager.py        # TTL cache with single-flight requests
├── http/client.py          # httpx client, retries, 429/5xx handling
├── news/
│   ├── models.py           # NewsItem / NewsDetails / NewsListData
│   ├── provider.py         # EQN provider + dedupe/filter helpers
│   └── service.py          # get_recent_crypto_news / get_news_details
├── price/
│   ├── models.py           # PriceCandle / OHLCVSeries / TokenMarketData
│   ├── indicators.py       # SMA, EMA, RSI, ATR, VWAP
│   ├── provider.py         # PriceProvider + Stub/Static
│   └── service.py          # get_token_market_data
├── liquidity/
│   ├── models.py           # order book / AMM / liquidity schemas
│   ├── orderbook.py        # spread, depth, imbalance, market-order simulation
│   ├── amm.py              # constant-product quote, price impact, slippage
│   ├── provider.py         # LiquidityProvider + Stub/Static
│   └── service.py          # get_market_liquidity
├── onchain/
│   ├── models.py           # OnchainSnapshot / OnchainActivityData
│   ├── provider.py         # OnchainProvider + Stub/Static
│   ├── hedera.py           # Mirror Node adapter scaffold
│   └── service.py          # get_token_onchain_activity
├── global_market/
│   ├── models.py           # GlobalSnapshot / GlobalMarketData / regime enum
│   ├── regime.py           # correlation, relative performance, classification
│   ├── provider.py         # GlobalMarketProvider + Stub/Static
│   └── service.py          # get_global_market_regime
└── tools/registry.py       # input schemas + LLM function-calling registry
```

Each dimension has the same separation:

1. **Provider** — where raw data comes from. Replaceable.
2. **Service** — validation, calculations, caching, normalized response.
3. **Tool registry** — Pydantic input schemas + descriptions for an LLM.

## Unified response

Every tool returns the same envelope:

```json
{
  "tool": "get_token_market_data",
  "status": "success",
  "token": "HBAR",
  "data": {
    "current_price_usd": 0.12,
    "change_24h_pct": -5.8,
    "rsi_14": 31.2
  },
  "metadata": {
    "source": "market_data_provider",
    "retrieved_at": "2026-12-04T10:00:00Z",
    "data_timestamp": "2026-12-04T09:59:00Z",
    "stale": false
  },
  "errors": []
}
```

Statuses:

- `success` — complete data
- `partial` — some reliable data, some metrics null (see `errors`)
- `unavailable` — provider not configured / no data / not found
- `error` — timeout, HTTP error, invalid JSON, invalid arguments

All timestamps are UTC ISO 8601. Money fields carry a unit suffix
(`_usd`, `_pct`, etc.). Missing values are `null`, never zero-filled.

## Tools

### `get_recent_crypto_news`

```json
{"token": "HBAR", "time_range": "24h", "limit": 20, "event_types": ["listing"]}
```

Returns deduplicated `NewsItem` records with `news_id`, `title`, `content`,
`source`, `published_at`, `url`, `related_tokens`, `related_protocols`,
`event_type`, `retrieved_at` and `channels`.

Deduplication uses normalized URL, normalized title, and Jaccard content
similarity. Publication time and retrieval time are separate. Repeated
syndicated articles are not treated as independent evidence.

### `get_news_details`

```json
{"news_id": "eqn_19026"}
```

Returns the full normalized record when EQN supports it, including `body`,
`source_url`, `images`, `telegram`, `structured_data` and `ai`.

### `get_token_market_data`

```json
{"token": "HBAR", "timeframe": "1h", "lookback": "24h", "include_ohlcv": false}
```

Returns current price, 1H/4H/24H changes, 24H high/low, 24H quote volume,
volume change, RSI(14), EMA(20), EMA(50), ATR(14), VWAP and candle count.
Raw candles are omitted unless `include_ohlcv=true`.

Indicators are calculated locally from validated OHLCV. Invalid candles and
gaps produce `partial` with explicit errors.

### `get_market_liquidity`

```json
{"token": "HBAR", "trade_size_usd": 50000, "venue": "saucerswap"}
```

CEX order-book response: best bid/ask, spread, bid/ask depth, imbalance,
buy/sell volume, volume ratio, 24H volume, simulated slippage for the requested
size, available liquidity and 24H liquidity change.

AMM response: pool reserves, TVL, 24H volume, swap quote, price impact and
slippage. An AMM is explicitly marked `market_type="amm"`; its bid/ask fields
remain `null`. Slippage comes from a book walk or an actual constant-product
quote, never from TVL alone.

### `get_token_onchain_activity`

```json
{"token": "HBAR", "time_range": "24h", "network": "hedera"}
```

Returns transfer counts, large-transfer counts/volume, DEX buy/sell volume,
active traders, new holders, LP additions/removals/change, and a methodology
object. `whale_netflow_usd` stays `null` unless reliable address labels exist.
Large transfers are not automatically classified as buys, sells or exchange
flows.

### `get_global_market_regime`

```json
{"target_token": "HBAR", "time_range": "24h"}
```

Returns BTC/ETH prices and changes, total market cap and change, BTC dominance
and change, volatility, target/BTC correlation, relative performance and a
regime: `risk_on`, `risk_off`, `neutral` or `high_volatility`.

Correlation uses synchronized observations inside the requested lookback.
Regime classification requires multiple independent metrics; missing data
returns `regime=null`, not `neutral`.

## Provider integration

`MarketIntelligence()` wires News to EQN, Price to Binance/Kraken/OKX based on
`PRICE_PROVIDER`, Liquidity to Binance or SaucerSwap, On-chain to Hedera Mirror,
and Global to CoinGecko.

Built-in price selection:

```env
# Binance public data, fallback Kraken, then OKX
PRICE_PROVIDER=auto

# Or force one source:
# PRICE_PROVIDER=binance
# PRICE_PROVIDER=kraken
# PRICE_PROVIDER=okx
```

To add a provider, implement its interface and pass an instance:

```python
from market_intelligence.app import MarketIntelligence
from market_intelligence.config import Settings
from market_intelligence.http.client import HttpClient
from market_intelligence.price.provider import PriceProvider
from market_intelligence.price.models import OHLCVSeries

class MyPriceProvider(PriceProvider):
    name = "my_provider"
    async def get_ohlcv(self, *, token, timeframe, limit) -> OHLCVSeries:
        ...  # fetch OHLCV and normalize into PriceCandle

settings = Settings()
http = HttpClient()
app = MarketIntelligence(
    settings=settings,
    http=http,
    price_provider=MyPriceProvider(),
)
```

Provider notes:

- **Price**: implemented with Binance public spot klines
  (`data-api.binance.vision`, no API key) and Kraken/OKX fallbacks. Binance may
  return HTTP 451 in some regions; `PRICE_PROVIDER=auto` tries the next source.
  `quote_currency` is `USDT` or `USD` depending on the source; `_usd` fields are
  USD-equivalent quote values for v1.
- **Liquidity**: CEX order book is live via Binance `/api/v3/depth`,
  `/api/v3/ticker/24hr` and 24h klines (taker-buy volume). SaucerSwap V2 is a
  separate AMM provider (`LIQUIDITY_PROVIDER=saucerswap`); it uses pool reserves
  and a real QuoterV2 `eth_call`, and keeps bid/ask fields `null`.
  Testnet SaucerSwap pools can be heavily mispriced; use mainnet/configurable
  endpoints for market context, or keep CEX liquidity as the default.
- **On-chain**: live v1 for native HBAR via Mirror Node
  `/api/v1/transactions?transactiontype=cryptotransfer`. It samples at most
  10 pages x 100 transactions and labels counts as sampled/truncated. DEX flows,
  new holders, LP changes and whale netflow remain `null` until the relevant
  SaucerSwap/label data exists.
- **Global**: live via CoinGecko `/global` + `/coins/markets`; BTC/target hourly
  history comes from the price provider for correlation and volatility. BTC
  dominance change is `null` because CoinGecko's market-cap history endpoint is
  PRO-only.

### Free price data sources

| Source | Endpoint | Key | Notes |
|---|---|---|---|
| Binance public data | `data-api.binance.vision/api/v3/klines` | No | Primary; 1m–1d, up to 1000 candles |
| Kraken | `api.kraken.com/0/public/OHLC` | No | Fallback; USD pairs, 720 candles |
| OKX | `okx.com/api/v5/market/candles` | No | Fallback; USDT pairs, max 300 |
| CoinGecko | `api.coingecko.com/api/v3/...` | Optional demo key | Broad token coverage; OHLC granularity is coarse |
| Coinbase Exchange | `api.exchange.coinbase.com/products/{pair}/candles` | No | Alternative; 60–86400s granularity |

All price calls honor the shared TTL cache, timeout and retry policy.

### Free liquidity / on-chain / global sources

| Dimension | Source | Notes |
|---|---|---|
| Liquidity (CEX) | Binance `/api/v3/depth`, `/api/v3/ticker/24hr`, 24h klines | Best bid/ask, depth, imbalance, taker-buy volume |
| Liquidity (AMM) | SaucerSwap `/v2/pools` + QuoterV2 `eth_call` | Real quote; no fake order book |
| On-chain | Hedera Mirror Node `/api/v1/transactions` | Sampled native HBAR transfers |
| Global | CoinGecko `/global`, `/coins/markets` | Market cap, dominance, BTC/ETH changes |

## Caching and resilience

- TTL cache with per-key single-flight: concurrent identical calls share one
  in-flight request.
- TTLs are configurable: news 45s, price 20s, liquidity 10s, on-chain 45s,
  global 45s.
- HTTP retries with exponential backoff on timeout, network errors, 429 and
  5xx; `Retry-After` is respected.
- Request timeout defaults to 20s.
- Provider errors are converted to `unavailable`/`error` envelopes; raw
  exceptions never reach the agent.

## LLM / Agent integration

OpenAI-compatible function schemas:

```python
app = MarketIntelligence()
tools = app.openai_tools()
```

LangChain / Hedera Agent Kit compatible StructuredTools:

```python
tools = app.langchain_tools()
```

Combining with the Hedera Agent Kit (Python) read-only plugins:

```python
import os

from hedera_agent_kit.langchain.toolkit import HederaLangchainToolkit
from hedera_agent_kit.plugins import (
    core_account_query_plugin,
    core_consensus_query_plugin,
    core_misc_query_plugin,
)
from hedera_agent_kit.shared.configuration import (
    AgentMode, Configuration, Context,
)
from hiero_sdk_python import AccountId, Client, Network, PrivateKey
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI

client = Client(Network(network="testnet"))
account_id = AccountId.from_string(os.environ["ACCOUNT_ID"])
client.set_operator(account_id, PrivateKey.from_string(os.environ["PRIVATE_KEY"]))

hedera_toolkit = HederaLangchainToolkit(
    client=client,
    configuration=Configuration(
        tools=[],
        plugins=[
            core_account_query_plugin,
            core_consensus_query_plugin,
            core_misc_query_plugin,
        ],
        context=Context(mode=AgentMode.RETURN_BYTES, account_id=str(account_id)),
    ),
)

async with MarketIntelligence() as app:
    agent = create_agent(
        model=ChatOpenAI(model="gpt-4o-mini"),
        tools=hedera_toolkit.get_tools() + app.langchain_tools(),
        system_prompt=(
            "You are a market analyst. Call only the tools you need. "
            "Never invent missing data; report nulls and tool errors."
        ),
    )
```

Use read-only Hedera plugins at this stage; `RETURN_BYTES` is the safer mode
once write tools are introduced. The market intelligence package itself does
not execute transactions.

Install the Agent Kit side per its quickstart:

```bash
pip install hedera-agent-kit langchain langchain-openai
```

The agent chooses tools per news event. The registry does not force all five
tools to run.

## Configuration

See `.env.example`:

| Variable | Default | Purpose |
|---|---|---|
| `EQN_REST_URL` | `https://api.eqn.news/public/v1` | Existing EQN endpoint; a trailing `/news` is also accepted |
| `EQN_NEWS_CHANNEL` | `all` | News channel filter |
| `PRICE_PROVIDER` | `auto` in `.env.example` | `auto` / `binance` / `kraken` / `okx` / `stub` |
| `LIQUIDITY_PROVIDER` | `binance` in `.env.example` | `binance` / `saucerswap` / `stub` |
| `ONCHAIN_PROVIDER` | `hedera_mirror` in `.env.example` | `hedera_mirror` / `stub` |
| `GLOBAL_PROVIDER` | `coingecko` in `.env.example` | `coingecko` / `stub` |
| `BINANCE_BASE_URL` | `https://data-api.binance.vision` | Public klines/depth endpoint |
| `OKX_BASE_URL` | `https://www.okx.com` | OKX fallback endpoint |
| `SAUCERSWAP_API_URL` | `https://test-api.saucerswap.finance` | SaucerSwap pools API |
| `SAUCERSWAP_QUOTER_CONTRACT_ID` | `0.0.1390002` | QuoterV2 testnet contract |
| `HEDERA_RPC_URL` | `https://testnet.hashio.io/api` | Quoter `eth_call` RPC |
| `HEDERA_MIRROR_URL` | mainnet mirror | On-chain provider endpoint |
| `HEDERA_LARGE_TRANSFER_TOKEN` | `100000` | HBAR threshold for large transfers |
| `HTTP_TIMEOUT_SECONDS` | `20` | Request timeout |
| `HTTP_MAX_RETRIES` | `3` | Retry count |
| `CACHE_TTL_*_SECONDS` | see above | Cache TTLs |

No API keys are hardcoded. Optional provider credentials are read from
`BINANCE_API_KEY` / `COINGECKO_API_KEY` and are never logged.

## Tests and examples

```bash
pytest -q
RUN_LIVE_TESTS=1 pytest tests/test_integration_live.py -q
python examples/run_tools.py --mock --tool all
```

`examples/example_outputs/` contains JSON for all five dimensions generated
with fixture providers (clearly marked `fixture_*` sources). They demonstrate
the schema, not live market data.

Test coverage includes:

- response schema/status serialization
- TTL expiry and concurrent single-flight
- HTTP retries, 429 `Retry-After`, 404, invalid JSON, timeouts
- news normalization, time/event filtering, dedupe, details, 404
- indicator correctness (EMA/RSI/ATR/VWAP)
- order-book spread/depth/imbalance/slippage
- AMM constant-product quote and price impact
- on-chain null preservation / unavailable metrics
- correlation, relative performance and all regime outcomes
- tool registry validation and LangChain adapter

## Constraints

- No BUY/SELL decisions, position sizing or execution.
- No wallet signing or contract calls.
- No LLM calls inside data tools.
- No fabricated defaults: absent data is `null` with an explanation.
- Fixture providers are for development only.
