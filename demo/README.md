# NewsAlpha heartbeat demo

Runs the full NewsAlpha loop on a schedule:

```text
BTC market heartbeat (live)
  -> 5-dimension intelligence
  -> BUY / SELL / HOLD
  -> map the BTC signal to the testnet-tradable WHBAR proxy
  -> NewsAlphaVault.buy / sell on Hedera testnet
  -> one HCS TRADE_EXECUTED message
```

One tick runs immediately; later ticks run every `DEMO_INTERVAL_SECONDS`
(default `300` = 5 minutes).

## Why BTC data but WHBAR trades

Hedera testnet only has a usable SaucerSwap WHBAR/USDC pool, so BTC is the
**analysis asset** and WHBAR is the **execution proxy**:

```text
analysis asset: BTC     price / liquidity / global / news
on-chain asset: HBAR    Hedera Mirror Node flows
trade asset:    WHBAR   NewsAlphaVault on SaucerSwap testnet
quote token:    USDC
```

The mapping is explicit in the HCS payload:

```json
{
  "schema": "newsalpha.trade.v1",
  "event": "TRADE_EXECUTED",
  "asset": "WHBAR",
  "action": "SELL",
  "mapping": {
    "signal_asset": "BTC",
    "signal_action": "SELL",
    "signal_score": -0.325,
    "signal_confidence": 0.68,
    "trade_asset": "WHBAR",
    "mapping": "BTC signal -> WHBAR testnet proxy"
  }
}
```

## Commands

```bash
# one tick (useful for a recorded demo)
python -m demo.heartbeat --once

# continuous heartbeat, default 5 minutes
python -m demo.heartbeat

# faster heartbeat for a live demo
python -m demo.heartbeat --interval 60

# paper execution (analysis + HCS only, no vault call)
DEMO_EXECUTE=false python -m demo.heartbeat --once
```

Reset the demo position before recording a fresh entry:

```bash
echo '{"btc_position_open": true}' > demo/heartbeat_state.json
```

After a filled SELL the state is set to `false`, so later bearish ticks HOLD
instead of repeatedly draining the vault.

## Configuration

```env
VAULT_ADDRESS=0x01550899747d1d54C68F5CF53BbDD0F410DCe8b2
DEMO_ANALYSIS_ASSET=BTC
DEMO_TRADE_ASSET=WHBAR
DEMO_ONCHAIN_ASSET=HBAR
DEMO_INTERVAL_SECONDS=300
DEMO_POSITION_USD=5
DEMO_MAX_TRADE_USD=2
DEMO_MAX_BUY_USDC=0.9
DEMO_MAX_SELL_ASSET=10
DEMO_EXECUTE=true
```

Trade sizes are capped by the vault balance, the per-trade limits and these
demo caps. `DEMO_MAX_BUY_USDC` stays below the vault's 1 USDC per-trade quote
limit.

## Current testnet deployment

| Item | Value |
|---|---|
| Vault | `0x01550899747d1d54C68F5CF53BbDD0F410DCe8b2` (`0.0.11724244`) |
| HCS topic | `0.0.11724376` |
| WHBAR token | `0.0.15058` (`0x...3aD2`) |
| USDC token | `0.0.5449` (`0x...1549`) |
| Router | `0.0.1414040` (`0x...159398`) |
| Pool fee | `3000` |

The vault was funded with 100 HBAR, 50 HBAR was wrapped at the admin EOA and
40 WHBAR was transferred to the vault. A test SELL of 1 WHBAR produced
2.33 USDC, confirming the real SaucerSwap path.

## Known testnet constraints

- `wrapHBAR()` inside the vault fails on testnet: the WHBAR wrapper calls HTS
  with a contract recipient and Hedera returns
  `INVALID_RECEIVING_NODE_ACCOUNT`. Workaround: wrap at the admin EOA, then
  transfer/deposit WHBAR into the vault.
- The testnet WHBAR/USDC pool is mispriced relative to mainnet; sizes and
  `amount_out` are demo-realistic, not production prices.
- `minAmountOut` is `1` for the testnet demo. Production should use a fresh
  SaucerSwap quote plus slippage.
- One HCS message is written per executed trade; HOLD writes nothing.
