# ETHGlobal Agentic Markets — submission pack

Copy each block into the matching field. Video is intentionally omitted.

---

## Project title

```text
NewsAlpha
```

## Tagline / one-liner

```text
Autonomous news-driven trading agent with on-chain guardrails and an HCS audit trail.
```

## Short description

```text
NewsAlpha turns real-time news and five-dimensional market intelligence into BUY / SELL / HOLD signals, executes them through a guarded Hedera vault on SaucerSwap, and records each trade as one HCS message. BTC is the analysis asset; WHBAR is the testnet execution proxy.
```

## Description

```text
NewsAlpha is an autonomous agent for agentic markets. Every five minutes it runs a heartbeat: EQN news, price action, liquidity, Hedera on-chain flows and macro regime are collected in parallel, then an analyst, a critic and a weighted score produce a BUY, SELL or HOLD with confidence and data-quality gates.

Execution is constrained by design. The bot can only call buy / sell; the admin controls deposits, limits and pause; per-trade and daily limits are enforced on-chain by NewsAlphaVault before SaucerSwap V2 executes. On testnet, BTC is analyzed and WHBAR is traded because it is the liquid pair.

After each fill, one HCS message records the decision, the execution result and the BTC -> WHBAR mapping. HOLD writes nothing. A live testnet run has already executed a real WHBAR -> USDC swap and written it to HCS.
```

## How it's made

```text
Python 3.9 async state machine (planner -> evidence -> analyst -> critic -> controller), Pydantic schemas, httpx with TTL cache and provider fallbacks. Data: EQN News, Binance (Kraken / OKX fallback), CoinGecko, Hedera Mirror Node. Contract: Solidity 0.8.26 + Foundry; NewsAlphaVault enforces roles and per-token limits, then calls SaucerSwap V2 exactInput. Audit: hiero-sdk-python HCS with an ECDSA keccak signing patch. Execution: Foundry cast. Tests: 96 Python, 20 Foundry, 3 real-router fork tests.
```

## Built with

```text
Python, Pydantic, httpx, Solidity, Foundry, Hedera, HCS, HTS, Smart Contract Service, Mirror Node, SaucerSwap V2, EQN News, Binance, CoinGecko, SQLite
```

## GitHub repository

```text
https://github.com/coffiasd/NewsAlpha
```

## Demo video

```text
docs/newsalpha-demo.mp4 — 2:02, 1470x900, narrated, subtitles burned in
Chapters: 0:00 GitHub/flow, 0:49 live run, 1:32 HashScan tx, 1:52 HCS audit
```

## Live demo / on-chain evidence

```text
HCS topic:   https://hashscan.io/testnet/topic/0.0.11724376
Vault:       https://hashscan.io/testnet/contract/0.0.11724244
Latest run:  HCS sequence 7 (decision + execution + BTC -> WHBAR mapping)
Swap tx:     https://hashscan.io/testnet/transaction/0x0150a23d705a00cc8aa7dc2d62ef4c76484a860b1e27188d5eaf3a1ecc8f8b59
```

Run locally:

```bash
python -m demo.heartbeat --once
```

## Team

```text
<name> — <role>
<name> — <role>
```

## Partner prize — Hedera ($15K)

```text
NewsAlpha uses Hedera end-to-end:
- HCS: one TRADE_EXECUTED message per trade, readable on Mirror Node and HashScan.
- HTS: WHBAR and USDC transfers, plus vault token association.
- Smart Contract Service: NewsAlphaVault enforces roles, pause, per-trade and daily limits before calling SaucerSwap.
- Mirror Node: powers the on-chain intelligence dimension.
- Hashio RPC: transaction execution on testnet.

Live evidence: vault 0.0.11724244, HCS topic 0.0.11724376, real swap 0x0150a2... All verifiable on HashScan.
```

## Partner prize — Uniswap Foundation

```text
NewsAlpha integrates Uniswap v3 as an optional AMM venue for its liquidity dimension.
The provider reads the WBTC/USDC 0.3% pool on Ethereum mainnet (slot0, liquidity,
token decimals and pool balances) and calls QuoterV2.quoteExactInputSingle for an
executable price / price-impact quote at the requested trade size.

Defaults are unchanged: the Hedera demo uses Binance for liquidity and SaucerSwap
for execution. Opt in with LIQUIDITY_PROVIDER=uniswap_v3.

Code:
- market_intelligence/liquidity/uniswap_v3.py (pool reader + QuoterV2 quote, L139/L226)
- market_intelligence/app.py (selector, L123)
- tests/test_liquidity_uniswap_v3.py (mocked RPC + price math)
- FEEDBACK.md (integration notes and docs feedback)

Run:
python -m market_intelligence.liquidity.uniswap_v3
DEMO_EXECUTE=false LIQUIDITY_PROVIDER=uniswap_v3 python -m demo.heartbeat --once

Uniswap Developer Feedback Form: submitted 2026-12-06 with FEEDBACK.md linked.
```

## Tracks to select

```text
Hedera
Uniswap Foundation
```

## What's next (if the form asks)

```text
QuoterV2-based minAmountOut, live take-profit / stop-loss position management, and multi-asset signal mapping.
```

---

## Submission checklist

- [ ] Repo is public: `https://github.com/coffiasd/NewsAlpha`
- [ ] All local work is committed and pushed (remote currently only has the initial commit)
- [ ] `.env` is not committed (it is gitignored)
- [ ] HCS topic / vault / tx links open on HashScan
- [ ] Video field filled separately
- [ ] Partner prize: Hedera selected
- [ ] Team members added
