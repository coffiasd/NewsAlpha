# NewsAlpha

**Autonomous, news-driven DeFi trading agent on Hedera.**

NewsAlpha turns real-time news into an explainable BUY / SELL / HOLD decision,
executes it through a guarded on-chain vault on SaucerSwap, and writes one
verifiable audit message to Hedera Consensus Service (HCS) after each trade.

![NewsAlpha flow](docs/newsalpha-flow.png)

## Demo

[`docs/newsalpha-demo.mp4`](docs/newsalpha-demo.mp4) — 2:02 narrated walkthrough:
GitHub flow and the five-dimension layer → live testnet run → HashScan
transaction → HCS audit. Chapter timings and rebuild steps are in
[`docs/DEMO.md`](docs/DEMO.md).

## What happens in one tick

```text
EQN News + 5-minute heartbeat
  -> 5-dimension market intelligence
  -> BUY / SELL / HOLD
  -> map the signal to the testnet-tradable WHBAR proxy
  -> NewsAlphaVault.buy / sell on SaucerSwap V2
  -> one HCS TRADE_EXECUTED message
```

1. **Ingest** — EQN News channel 11 is polled every second; a scheduled
   heartbeat also runs every 5 minutes.
2. **Understand** — the planner selects the dimensions it needs, then six tools
   collect news, price, liquidity, on-chain and macro data in parallel.
3. **Decide** — analyst + critic + weighted score produce a BUY / SELL / HOLD
   with size, confidence and invalidation rules.
4. **Execute** — the signal is mapped to WHBAR and sent to `NewsAlphaVault`,
   which enforces roles, limits and pause before calling SaucerSwap V2.
5. **Audit** — one HCS message records the decision, the execution result and
   the BTC → WHBAR mapping. HOLD writes nothing.

## Why BTC data, WHBAR trade?

Hedera testnet only has a usable SaucerSwap WHBAR/USDC pool. The demo therefore
separates **analysis** from **execution**:

| Role | Asset | Why |
|---|---|---|
| Analysis | BTC | deep, reliable market data |
| On-chain | HBAR | Hedera Mirror Node flows |
| Execution | WHBAR | the token actually tradable on testnet |
| Quote | USDC | SaucerSwap testnet pair |

The HCS payload makes this explicit with a `mapping` block:

```json
{
  "schema": "newsalpha.trade.v1",
  "event": "TRADE_EXECUTED",
  "asset": "WHBAR",
  "action": "SELL",
  "mapping": {
    "signal_asset": "BTC",
    "signal_action": "SELL",
    "signal_score": -0.3229,
    "trade_asset": "WHBAR"
  }
}
```

## The five-dimension intelligence layer

![Intelligence layer](docs/newsalpha-intelligence.png)

| Dimension | Question | Provider | Weight |
|---|---|---|---|
| News | What happened? | EQN News | 20% |
| Price | Is the market confirming? | Binance → Kraken / OKX | 30% |
| Liquidity | Can we execute cleanly? | Binance order book | 20% |
| On-chain | Who is moving size? | Hedera Mirror Node | 15% |
| Global | Is the backdrop supportive? | CoinGecko | 15% |

Each dimension returns a status (`success`, `partial`, `unavailable`). Stale data
counts as partial, and the weighted coverage becomes `data_quality`, which gates
every trade.

## Tech stack

| Layer | Technology |
|---|---|
| Language | Python 3.9+ |
| Agent runtime | Custom async state machine (no LangGraph dependency) |
| Schemas / validation | Pydantic v2 |
| HTTP | httpx (retries, timeouts, TTL cache) |
| News | EQN News REST + optional WebSocket |
| Price / liquidity | Binance public API, Kraken / OKX fallback |
| On-chain data | Hedera Mirror Node |
| Macro | CoinGecko `/global` + `/coins/markets` |
| Smart contract | Solidity 0.8.26, Foundry |
| DEX | SaucerSwap V2 (`exactInput`, 0.30% pool) |
| Optional AMM venue | Uniswap v3 WBTC/USDC (Ethereum mainnet, read-only pool + QuoterV2) |
| Chain | Hedera Testnet (chain ID 296, Hashio RPC) |
| HCS | `hiero-sdk-python` + ECDSA signing patch (`pycryptodome`) |
| Executor | Foundry `cast` subprocess |
| Storage | SQLite (decision memory / cooldown), local JSONL |
| Tests | pytest, Foundry + real SaucerSwap fork test |

## Live testnet deployment

| Item | Value |
|---|---|
| Vault | `0.0.11724244` — [`0x0155...e8b2`](https://hashscan.io/testnet/contract/0.0.11724244) |
| HCS topic | [`0.0.11724376`](https://hashscan.io/testnet/topic/0.0.11724376) |
| Real trade | [`0x0150a2...8b59`](https://hashscan.io/testnet/transaction/0x0150a23d705a00cc8aa7dc2d62ef4c76484a860b1e27188d5eaf3a1ecc8f8b59) |
| Pool | SaucerSwap V2 WHBAR/USDC, fee `3000` |

The first live tick produced:

```text
BTC SELL (score -0.32, quality 0.93)
  -> WHBAR SELL 10
  -> 23.17 USDC received
  -> HCS sequence 1
```

## Uniswap v3 integration (optional)

The liquidity dimension can use the Uniswap v3 **WBTC/USDC 0.3%** pool on
Ethereum mainnet instead of a CEX order book. The provider reads `slot0`,
`liquidity`, token decimals and pool balances, then asks QuoterV2 for an
executable quote at the requested trade size:

```bash
# print spot, TVL, $1k sell quote and price impact
python -m market_intelligence.liquidity.uniswap_v3

# run one dry heartbeat with the Uniswap venue
DEMO_EXECUTE=false LIQUIDITY_PROVIDER=uniswap_v3 python -m demo.heartbeat --once
```

Defaults are unchanged (`LIQUIDITY_PROVIDER=binance`), and the Hedera execution
path never depends on Uniswap. This is an additive venue adapter for the BTC
analysis side, not a replacement for SaucerSwap.

- Provider: [`market_intelligence/liquidity/uniswap_v3.py`](market_intelligence/liquidity/uniswap_v3.py#L139)
- Selector: [`market_intelligence/app.py`](market_intelligence/app.py#L123)
- Tests: [`tests/test_liquidity_uniswap_v3.py`](tests/test_liquidity_uniswap_v3.py)
- Feedback for the Uniswap prize: [`FEEDBACK.md`](FEEDBACK.md)

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # add Hedera keys, vault address, HCS topic
```

Run one heartbeat, then the 5-minute loop:

```bash
python -m demo.heartbeat --once
python -m demo.heartbeat
```

Other entry points:

```bash
python main.py                       # raw EQN news stream
python -m demo.run_demo              # local dashboard demo
python -m agent.hcs_cli record-demo  # deterministic BUY + HCS
```

Create a new HCS topic:

```bash
python -m agent.hcs_cli create-topic --write-env
```

## Smart contract

`contract/src/NewsAlphaVault.sol`

- **Admin** — deposit / withdraw, set pairs, set per-token limits, set bot, pause.
- **Bot** — can only call `buy()` and `sell()`.
- **Limits** — per trade and per UTC day, expressed in each input token.
- **Execution** — SaucerSwap V2 `exactInput`; emits
  `Trade(decisionId, tokenIn, tokenOut, amountIn, amountOut, bot)`.
- **Custody** — funds live in the vault; only the admin can withdraw, and the
  bot key can only trade within limits.

```bash
cd contract
forge test
RUN_FORK_TESTS=true forge test \
  --match-contract NewsAlphaVaultSaucerSwapForkTest \
  --fork-url https://testnet.hashio.io/api
```

## Project layout

```text
agent/                 planner, evidence, analyst, critic, controller, HCS, executor
market_intelligence/   5 dimensions, 6 tools, providers, cache
contract/              NewsAlphaVault + Foundry tests
demo/                  heartbeat loop + dashboard demo
docs/                  flow diagrams and render scripts
main.py                EQN news collector
tests/                 Python tests
```

More detail: [`agent/README.md`](agent/README.md),
[`contract/README.md`](contract/README.md),
[`demo/README.md`](demo/README.md).

## Verified

```text
Python:            96 passed, 2 skipped
Foundry:           20 passed, 2 skipped
SaucerSwap fork:   3 passed (real router + pool)
Live HCS:          topic created, messages submitted and read back
Live vault swap:   WHBAR -> USDC executed on Hedera testnet
```

## Known testnet limitations

- The testnet WHBAR/USDC pool is mispriced versus mainnet; amounts are
  demo-realistic, not production prices.
- The demo uses `minAmountOut = 1`. Production must use a fresh SaucerSwap
  QuoterV2 quote plus slippage.
- `wrapHBAR()` inside the vault fails on testnet because the WHBAR wrapper
  cannot transfer HTS tokens to a contract (`INVALID_RECEIVING_NODE_ACCOUNT`).
  Workaround: wrap at the admin EOA, then transfer WHBAR into the vault.
- The on-chain dimension is v1: native HBAR transfers only; DEX flows, new
  holders and LP changes are not yet included.
- The testnet deployment uses one key for both admin and bot for convenience;
  production should separate the admin (cold) and bot (hot) keys.
- Automatic take-profit / stop-loss position management is the next milestone.
