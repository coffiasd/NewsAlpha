# NewsAlphaVault

Foundry project for the NewsAlpha custody + execution vault on Hedera.

The vault holds the trading funds and lets an AI bot execute `buy` / `sell`
against SaucerSwap, while the admin keeps control of limits, pairs, pause and
withdrawals. The bot never holds the vault's private key and can never withdraw.

## Roles

| Role | Can do | Cannot do |
|---|---|---|
| `admin` | deposit/withdraw tokens and HBAR, wrap/unwrap HBAR, set bot, set per-trade + daily limits, set pairs/fees, pause, transfer admin | — |
| `bot` | `buy()` and `sell()` through SaucerSwap, within limits | withdraw, change limits, change pairs, change bot, pause |

Admin transfer is two-step (`transferAdmin` → `acceptAdmin`).

## Limits

Limits are stored **per input token** and expressed in the token's smallest
unit. This avoids an on-chain price oracle:

| Call | `amountIn` token | Limit used |
|---|---|---|
| `buy(asset, ...)` | `quoteToken` (USDC) | `limits[USDC]` |
| `sell(asset, ...)` | `asset` (e.g. WHBAR) | `limits[asset]` |

Example for testnet USDC (6 decimals) and WHBAR (8 decimals):

```text
perTrade USDC = 5_000000      (5 USDC)
daily    USDC = 50_000000     (50 USDC)
perTrade WHBAR = 500_000000   (5 WHBAR)
daily    WHBAR = 5_000_000_000 (50 WHBAR)
```

The daily counter resets at UTC midnight (`block.timestamp / 1 days`).

## Flow

```text
Admin ──deposit──> Vault (holds USDC / WHBAR)
                      │
AI bot ──buy/sell────>│──limit check──> SaucerSwap V2 Router
                      │                     │
                      │<──── tokens ────────┘
                      │
                      └── emits Trade(decisionId, ...)
```

`decisionId` is a `bytes32` supplied by the bot (for example, the HCS
decision ID or a hash of it) and is emitted in the trade event.

## SaucerSwap / Hedera testnet addresses

| Item | Hedera ID | EVM address |
|---|---|---|
| SaucerSwap V2 SwapRouter | `0.0.1414040` | `0x0000000000000000000000000000000000159398` |
| SaucerSwap V2 QuoterV2 | `0.0.1390002` | use `0.0.1390002` off-chain for quotes |
| USDC | `0.0.5449` | `0x0000000000000000000000000000000000001549` |
| WHBAR token | `0.0.15058` | `0x0000000000000000000000000000000000003ad2` |
| WHBAR wrapper | `0.0.15057` | `0x0000000000000000000000000000000000003ad1` |
| USDC/WHBAR pool | `0.0.9283328` | fee tier `3000` |

USDC has 6 decimals. WHBAR has 8 decimals (same as HBAR tinybars).

## Build & test

```bash
cd contract
forge build
forge test -vv
```

Current suite: 20 tests covering limits, daily reset, access control, pause,
slippage, deadlines, deposits, withdrawals, HBAR wrap/unwrap, HBAR withdrawal
and admin transfer.

## Deploy

```bash
cd contract
cp .env.example .env
# edit .env: PRIVATE_KEY, BOT_ADDRESS, limits...
forge script script/Deploy.s.sol:Deploy \
  --rpc-url hedera_testnet \
  --broadcast \
  --skip-simulation
```

`--skip-simulation` is required when `ASSOCIATE=true`, because Foundry cannot
simulate the Hedera HTS precompile (`0x167`) locally.

### Token association (important on Hedera)

A contract must be **associated** with an HTS token before it can hold it.
The vault exposes:

```solidity
function associateToken(address token) external onlyAdmin;
```

Either set `ASSOCIATE=true` during deploy, or run after deployment. Association
costs HBAR, paid by the vault account, so fund it with `HBAR_FUND` (tinybars,
1 HBAR = 100,000,000) or via `depositHBAR` before calling `associateToken`:

```bash
cast send $VAULT "depositHBAR()" --value 500000000 \
  --rpc-url https://testnet.hashio.io/api --private-key $ADMIN_KEY

cast send $VAULT "associateToken(address)" $USDC \
  --rpc-url https://testnet.hashio.io/api --private-key $ADMIN_KEY

cast send $VAULT "associateToken(address)" $WHBAR \
  --rpc-url https://testnet.hashio.io/api --private-key $ADMIN_KEY
```

Response code `22` = success, `194` = already associated; both are accepted.

## Admin examples

```bash
export RPC=https://testnet.hashio.io/api
export VAULT=0x...
export USDC=0x0000000000000000000000000000000000001549
export WHBAR=0x0000000000000000000000000000000000003ad2
export ADMIN_KEY=0x...

# deposit 10 USDC
cast send $USDC "approve(address,uint256)" $VAULT 10000000 --rpc-url $RPC --private-key $ADMIN_KEY
cast send $VAULT "deposit(address,uint256)" $USDC 10000000 --rpc-url $RPC --private-key $ADMIN_KEY

# set limits: 5 USDC per trade / 50 USDC per day
cast send $VAULT "setLimit(address,uint256,uint256)" $USDC 5000000 50000000 \
  --rpc-url $RPC --private-key $ADMIN_KEY

# set pair fee: USDC -> WHBAR and WHBAR -> USDC, 0.30%
cast send $VAULT "setPair(address,address,uint24)" $USDC $WHBAR 3000 \
  --rpc-url $RPC --private-key $ADMIN_KEY
cast send $VAULT "setPair(address,address,uint24)" $WHBAR $USDC 3000 \
  --rpc-url $RPC --private-key $ADMIN_KEY

# withdraw 5 USDC
cast send $VAULT "withdraw(address,address,uint256)" $USDC $ADMIN_ADDRESS 5000000 \
  --rpc-url $RPC --private-key $ADMIN_KEY

# withdraw 1 HBAR
cast send $VAULT "withdrawHBAR(address,uint256)" $ADMIN_ADDRESS 100000000 \
  --rpc-url $RPC --private-key $ADMIN_KEY

# pause trading (withdrawals still work)
cast send $VAULT "setPaused(bool)" true --rpc-url $RPC --private-key $ADMIN_KEY
```

## Bot examples

The bot must compute `minAmountOut` off-chain with SaucerSwap QuoterV2
(`0.0.1390002`) and leave a slippage buffer. Never pass `0`.

```bash
export BOT_KEY=0x...
export DEADLINE=$(( $(date +%s) + 120 ))
export DECISION_ID=0x$(openssl rand -hex 32)

# buy WHBAR with 1 USDC, minimum 0.9 WHBAR out
cast send $VAULT "buy(address,uint256,uint256,uint256,bytes32)" \
  $WHBAR 1000000 90000000 $DEADLINE $DECISION_ID \
  --rpc-url $RPC --private-key $BOT_KEY

# sell 1 WHBAR, minimum 0.9 USDC out
cast send $VAULT "sell(address,uint256,uint256,uint256,bytes32)" \
  $WHBAR 100000000 900000 $DEADLINE $DECISION_ID \
  --rpc-url $RPC --private-key $BOT_KEY

# check remaining daily budget
cast call $VAULT "remainingDaily(address)(uint256)" $USDC --rpc-url $RPC
```

The on-chain trade only succeeds if:

- `msg.sender == bot` and the vault is not paused;
- the pair is enabled (`setPair` with a non-zero fee);
- `amountIn` is within `perTrade` and the remaining daily budget;
- `deadline` is between `now` and `now + maxDeadlineSeconds` (default 300 s);
- SaucerSwap returns at least `minAmountOut`.

## Fork test (Hedera testnet)

The fixed mock BUY/SELL signals are exercised against a Hedera testnet fork:

```bash
cd contract
RUN_FORK_TESTS=true forge test --match-contract NewsAlphaVaultSaucerSwapForkTest \
  --fork-url https://testnet.hashio.io/api -vvv
```

This is the primary fork test. It:

- forks Hedera testnet (chain id `296`);
- uses the **real SaucerSwap V2 router and USDC/WHBAR pool bytecode/state**;
- replaces HTS token storage with local ERC20 mocks and shims `0x167` so the
  real pool can perform its `transferToken` call;
- deploys `NewsAlphaVault`, configures pairs/limits, and executes:
  - `BUY 1 USDC -> WHBAR`
  - `SELL 1 WHBAR -> USDC`
- asserts balances, daily limit accounting and a BUY→SELL round trip.

The token/HTS shim is explicit: the vault and router logic are real, but this is
not a real testnet token transfer. A real SaucerSwap swap remains a separate
integration check.

`NewsAlphaVaultForkTest` is an additional pure-vault fallback that uses a mock
router on the same testnet fork:

```bash
RUN_FORK_TESTS=true forge test --match-contract NewsAlphaVaultForkTest \
  --fork-url https://testnet.hashio.io/api -vvv
```

The matching fixed signal format is in `agent/signals.py` and
`examples/signals/mock_buy.json` / `mock_sell.json`.

## Security notes

- **Admin key is powerful**: it can withdraw everything. Use a multisig or a
  dedicated testnet key for the hackathon. The contract is not upgradeable.
- **Bot key is hot**: it can only trade within limits and cannot withdraw.
  Rotate it with `setBot` if leaked. Fund the vault, not the bot wallet.
- **Slippage is bot-supplied**: the contract enforces `minAmountOut > 0` and
  the router enforces it, but the contract cannot know a fair market price
  without an oracle. The off-chain bot must quote via QuoterV2 and apply a
  conservative buffer. Per-trade/daily limits cap the damage.
- **Per-token limits are not USD-normalized**. Set both USDC and asset limits.
- **Hedera specifics**:
  - HTS tokens must be associated with the vault (`associateToken`).
  - Use the WHBAR **wrapper** (`0.0.15057`) for wrap/unwrap and the WHBAR
    **token** (`0.0.15058`) as the swap asset.
  - Contracts can hold HBAR; `withdrawHBAR` and `receive` handle native HBAR.
  - **Testnet limitation**: `wrapHBAR()` reverts on testnet when the vault calls
    the wrapper's `deposit()`. Hedera returns
    `INVALID_RECEIVING_NODE_ACCOUNT` because the recipient is a contract. Wrap
    at the admin EOA, then transfer or deposit WHBAR into the vault. The
    `buy()` / `sell()` swap path itself works against the real testnet pool.
- **Testnet only** for now. Get testnet HBAR from the Hedera portal.

## Known limitations / next steps

- Single quote token (USDC). Adding more quote tokens requires a redeploy or a
  new version.
- No on-chain oracle / max-slippage enforcement beyond `minAmountOut`.
- No keeper or strategy logic in the contract; the AI bot decides when to call.
- No fee/performance accounting; `Trade` events + HCS are the audit trail.
- Not audited.
