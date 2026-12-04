# Fixed mock signals

`mock_buy.json` and `mock_sell.json` are generated from `agent/signals.py`.

The `deadline` is an absolute Unix timestamp with a short 300s TTL, so these
files are format examples; regenerate them before use:

```bash
python -m agent.signals
# or
python - <<'PY'
from agent.signals import mock_buy_signal, mock_sell_signal
print(mock_buy_signal().to_json())
print(mock_sell_signal().to_json())
PY
```

`VaultTradeSignal.vault_call()` returns the exact function name and positional
arguments for `NewsAlphaVault.buy` / `sell`. `min_amount_out_units` is `1` only
for the fork test; a production executor must replace it with a fresh
SaucerSwap QuoterV2 result and a slippage buffer.
