# NewsAlpha Agent v1

A deliberately small, reproducible decision layer:

```text
NewsEvent
   ↓
Plan tools          (only the dimensions this event needs)
   ↓
Portfolio snapshot  (cash, positions, PnL, limits)
   ↓
Gather evidence     (5 dimensions, parallel, cached)
   ↓
Analyst             (rule-based by default; optional LLM)
   ↓
Critic              (tries to falsify the thesis)
   ↓
Deterministic score
   ↓
BUY / SELL / HOLD / REJECT
   ↓
DecisionMemory + optional Executor
```

The agent **does not** sign transactions or call SaucerSwap. It emits a
`Decision` signal. A separate executor (the vault client) can consume it later.

## Why not LangGraph yet

The node contract is the same as a LangGraph `StateGraph`:

```text
plan → portfolio → gather → analyze → critique → decide
```

The first version uses a tiny async state machine so it runs with zero extra
dependencies and is easy to demo. Wrapping these functions as LangGraph nodes
later is mechanical.

## Quick demo

```bash
python -m agent.demo --scenario buy
python -m agent.demo --scenario sell
python -m agent.demo --scenario hold

# Machine-readable signal only
python -m agent.demo --scenario buy --json-only

# Real news id (portfolio from AGENT_PORTFOLIO_PATH, or empty by default)
python -m agent.cli --news-id 19026 --asset HBAR
```

The demo uses deterministic market fixtures. `buy` emits a BUY, `sell` shows a
stop-loss exit, `hold` shows the no-cash case.

## The signal

```json
{
  "decision_id": "dec_...",
  "asset": "HBAR",
  "action": "BUY",
  "score": 0.58,
  "confidence": 0.85,
  "size_usd": 5.0,
  "size_asset": 45.47,
  "entry_price_usd": 0.1099,
  "stop_loss_pct": 4.16,
  "take_profit_pct": 8.32,
  "expected_edge_bps": 218,
  "valid_until": "2026-12-04T02:30:00Z",
  "regime": "risk_on",
  "data_quality": 0.92,
  "why": "bullish thesis; score=+0.58 >= +0.25; edge=218 bps; data_quality=0.92",
  "counter_evidence": [],
  "invalidation": "HBAR loses EMA20 with rising sell volume, or the regime flips risk-off.",
  "evidence_refs": ["eqn_...", "price:success", "liquidity:success"]
}
```

`Decision.to_hcs_payload()` produces the compact HCS audit payload. Full
evidence and thesis stay in SQLite / the decision log.

## What makes it "smart"

1. **Adaptive tool plan** — price-driven events skip a full news fetch; news
   events cross-check all five dimensions.
2. **Priced-in check** — compares the move since publication with the expected
   move and refuses to chase.
3. **Critic pass** — bullish thesis against risk-off, overbought RSI, DEX sell
   pressure, stale news, thin liquidity and low data quality are explicit
   contradictions.
4. **Data-quality awareness** — `success/partial/unavailable/error` and `stale`
   are converted into a quality score; low quality means HOLD, not a guess.
5. **Portfolio-aware** — cash, exposure, drawdown and contract limits cap the
   trade; SELL only closes an existing long (spot, no shorting).
6. **Risk sizing** — ATR-based stop, risk budget, max trade, daily limit,
   liquidity cap.
7. **Cooldown/memory** — a SQLite decision log prevents firing multiple trades
   from one news burst and is ready for outcome backfill/calibration.
8. **Optional LLM analyst** — the LLM only writes a qualitative `TradeThesis`;
   size, action and risk checks stay deterministic. If the LLM fails, the agent
   falls back to the rule-based analyst.

## Optional LLM analyst

```env
LLM_ENABLED=true
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
LLM_API_KEY=sk-...
```

The LLM receives the structured evidence pack and must return JSON:

```json
{
  "asset": "HBAR",
  "direction": "bullish",
  "impact": "high",
  "confidence": 0.72,
  "novelty": "new",
  "priced_in_probability": 0.3,
  "expected_move_pct": 3.0,
  "horizon": "hours",
  "evidence": [],
  "counter_evidence": [],
  "invalidation": "...",
  "reasoning": "...",
  "data_gaps": []
}
```

It cannot set size or emit BUY/SELL. The Controller does that.

## Portfolio input for v1

The practical bridge until the vault reader is wired:

```json
{
  "source": "vault_export",
  "equity_usd": 300,
  "cash_usd": 300,
  "positions": [],
  "daily_remaining_usd": 50,
  "max_trade_usd": 5,
  "max_open_positions": 3,
  "drawdown_pct": 0,
  "vault_paused": false
}
```

Set `AGENT_PORTFOLIO_PATH=./portfolio.json`.

An example is in `examples/portfolio.example.json`.

`VaultPortfolioProvider` is intentionally a scaffold. Next step: read
`tokenBalance`, `hbarBalance`, `limits`, `remainingDaily`, `paused` from
`NewsAlphaVault` via web3.py / hiero-sdk-python, then combine with the SQLite
position store for entry prices and TP/SL.

## Wiring an executor later

```python
class VaultExecutor:
    async def execute(self, decision):
        # 1. call vault.buy/sell(asset, size, minOut, deadline, decisionId)
        # 2. return ExecutionResult(status="filled", tx_id=...)
        # The TradingAgent then writes one HCS message with decision + execution.
        ...

result = await agent.run(event, "HBAR", execute=True)
```

The current `NullExecutor` returns `status="skipped"`, so the demo is safe.
`Decision.to_hcs_payload()` is ready for the HCS step.

## Tests

```bash
pytest -q tests/test_agent_*.py
```

Covered:

- planner selection by event type
- end-to-end BUY
- stop-loss SELL
- no-cash HOLD
- no-short HOLD
- priced-in HOLD
- cooldown
- executor opt-in
- LLM analyst success + fallback
- SQLite memory/cooldown/outcome backfill

## Executable signal format

`Decision` is the agent's internal signal. Before execution it is converted to
the fixed `VaultTradeSignal` schema (`agent/signals.py`):

```json
{
  "version": "1.0",
  "decision_id": "mock_buy_001",
  "decision_hash": "0xe0f5ad20...",
  "asset": "0x0000000000000000000000000000000000003aD2",
  "action": "BUY",
  "token_in": "USDC",
  "token_out": "HBAR",
  "amount_in_units": 1000000,
  "min_amount_out_units": 1,
  "deadline": 1796356451,
  "size_usd": 1.0,
  "entry_price_usd": 0.05,
  "take_profit_pct": 5.0,
  "stop_loss_pct": 2.5,
  "created_at": "2026-12-04T03:49:11Z"
}
```

Conversion:

```python
signal = result.to_vault_signal(
    min_amount_out_units=quote_out_units,  # from SaucerSwap QuoterV2
    config=VaultSignalConfig(),            # testnet USDC/WHBAR addresses
)
call = signal.vault_call()
# call == {
#   "function": "buy" | "sell",
#   "asset": "...",
#   "amount_in_units": ...,
#   "min_amount_out_units": ...,
#   "deadline": ...,
#   "decision_hash": "0x..."
# }
args = signal.call_args()
```

For the fixed mock signals:

```bash
python -m agent.signals
cat examples/signals/mock_buy.json
cat examples/signals/mock_sell.json
```

`min_amount_out_units` is intentionally `1` only for the fork test. A real
executor must use a fresh SaucerSwap QuoterV2 quote with a slippage buffer.
`decision_hash` links the vault `Trade` event to the HCS decision record.

## Fork test

`contract/test/NewsAlphaVaultSaucerSwapFork.t.sol` forks Hedera testnet
(chain id 296), uses the **real SaucerSwap V2 router and pool**, and runs the
fixed mock BUY/SELL signals:

```bash
cd contract
RUN_FORK_TESTS=true forge test --match-contract NewsAlphaVaultSaucerSwapForkTest \
  --fork-url https://testnet.hashio.io/api -vvv
```

The fork replaces HTS token storage with local ERC20 mocks and shims `0x167`
so the real pool can perform its `transferToken` call. The vault/router/pool
logic is real; the token/HTS layer is a test shim. A real testnet token swap is
a separate integration step. `NewsAlphaVaultForkTest` is an additional pure-vault
fallback with a mock router. See `contract/README.md`.

## Heartbeat demo (BTC analysis -> WHBAR execution)

`demo/heartbeat.py` runs the full loop every 5 minutes:

```text
BTC heartbeat -> 5-dim intelligence -> BUY / SELL / HOLD
  -> WHBAR testnet proxy -> NewsAlphaVault -> one HCS message
```

```bash
python -m demo.heartbeat --once      # one tick
python -m demo.heartbeat             # loop every DEMO_INTERVAL_SECONDS
```

BTC is the analysis asset, HBAR is the on-chain dimension, and WHBAR is the
testnet execution proxy. The HCS payload records `signal_asset: BTC` in its
`mapping` block so the audit trail explains the mapping. See `demo/README.md`
for the vault address, env vars and testnet constraints.

## HCS audit trail

HCS is Hedera's native consensus message service. One executed trade writes
one HCS message:

```text
Decision
  -> VaultExecutor.buy/sell
  -> HCS TRADE_EXECUTED (decision + execution in one payload)
```

Payloads use `schema: "newsalpha.trade.v1"` and `event: "TRADE_EXECUTED"`, with
the decision fields plus an `execution` object (`status`, `tx_id`,
`amount_out_units`, `message`). HOLD / skipped decisions write nothing.

Setup:

```env
HEDERA_ACCOUNT_ID=0.0.xxxxx
HEDERA_PRIVATE_KEY=0x...
HEDERA_NETWORK=testnet
HEDERA_KEY_TYPE=ecdsa
HCS_MIRROR_URL=https://testnet.mirrornode.hedera.com
HCS_TOPIC_ID=
```

`HEDERA_MIRROR_URL` remains the on-chain intelligence endpoint
(`https://mainnet-public.mirrornode.hedera.com` by default); HCS uses
`HCS_MIRROR_URL`.

`KEY_TYPE=ecdsa` is required for `0x...` secp256k1 keys. `hiero-sdk-python`
0.1.0 always signs as ed25519 with SHA-256 and defaults 32-byte keys to
ed25519, so `agent/hcs.py` patches `Transaction.sign` to use Hedera's ECDSA
scheme: `keccak256(bodyBytes)` plus a compact 64-byte low-S `r||s` signature
in the `ECDSA_secp256k1` field. That needs `pycryptodome` (already in
`requirements.txt`).

Create a topic and write its ID into `.env`:

```bash
python -m agent.hcs_cli create-topic --write-env
```

Run the deterministic agent BUY and submit the single audit message:

```bash
python -m agent.hcs_cli record-demo --scenario buy
```

The command prints `topic_id`, `sequence_number`, `transaction_id`, and a
HashScan URL. `HCS_TOPIC_CREATE_FEE_TINYBARS` (default `200000000`) and
`HCS_SUBMIT_FEE_TINYBARS` (default `100000000`) are max fees in tinybars; the
network charges the actual fee. Read the topic messages with:

```bash
curl "https://testnet.mirrornode.hedera.com/api/v1/topics/$HCS_TOPIC_ID/messages"
```

The topic message limit is 1024 bytes; the recorder rejects oversized payloads
instead of silently truncating. The local demo JSONL is still available when HCS
credentials are not configured. A funded testnet account and topic are required
for the real network path.

## Important limits

- All five dimensions now have a live provider, but on-chain v1 is partial:
  native HBAR transfer samples only; DEX flows, new holders, LP changes and
  whale netflow are `null`.
- The demo (`agent.demo`) uses deterministic fixtures; `agent.cli` uses the live
  news/price/liquidity/on-chain/global providers.
- SaucerSwap testnet pools can be heavily mispriced; default liquidity uses the
  Binance spot order book. Use `LIQUIDITY_PROVIDER=saucerswap` when you explicitly
  want the DEX AMM quote.
- The default app is a deterministic baseline, not a free-running LLM agent.
- No shorting: SELL only reduces an existing position.
- No HCS submission or DEX execution yet.
- Not investment advice.
