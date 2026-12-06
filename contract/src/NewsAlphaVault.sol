// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {IERC20} from "./interfaces/IERC20.sol";
import {IHederaTokenService} from "./interfaces/IHederaTokenService.sol";
import {ISaucerSwapV2Router} from "./interfaces/ISaucerSwapV2Router.sol";
import {IWHBAR} from "./interfaces/IWHBAR.sol";

/// @title NewsAlphaVault
/// @notice Custody + execution vault for the NewsAlpha AI trading bot.
///
/// Roles:
/// - admin: deposits/withdraws, sets the bot, limits, pairs, pauses the vault.
/// - bot:   can only call buy()/sell() against SaucerSwap, inside admin limits.
///
/// Funds live in this contract. The bot never holds the private key to the
/// vault's funds and can never withdraw.
///
/// Limits are per input token and expressed in the token's smallest unit:
/// - buy():  amountIn is quoteToken (USDC), so the quote limit applies.
/// - sell(): amountIn is the asset token (e.g. WHBAR), so the asset limit applies.
/// This avoids any on-chain price oracle: the admin simply configures a
/// conservative per-token budget.
contract NewsAlphaVault {
    // ---------------------------------------------------------------------
    // Hedera constants
    // ---------------------------------------------------------------------
    address public constant HTS_PRECOMPILE = address(0x167);
    int64 private constant HTS_SUCCESS = 22;
    int64 private constant HTS_TOKEN_ALREADY_ASSOCIATED = 194;

    // ---------------------------------------------------------------------
    // Roles & configuration
    // ---------------------------------------------------------------------
    address public admin;
    address public pendingAdmin;
    address public bot;

    /// @notice SaucerSwap V2 SwapRouter (immutable, set at deploy time).
    address public immutable router;

    /// @notice Quote token, e.g. testnet USDC (6 decimals).
    address public immutable quoteToken;

    /// @notice WHBAR wrapper contract, used only by wrapHBAR()/unwrapHBAR().
    ///         This is the wrapper contract, NOT the WHBAR token.
    address public immutable whbarContract;

    /// @notice Maximum allowed deadline distance from block.timestamp.
    uint256 public maxDeadlineSeconds;

    bool public paused;

    /// @notice fee tier for tokenIn => tokenOut. 0 means the pair is disabled.
    mapping(address => mapping(address => uint24)) public pairFee;

    struct Limit {
        uint256 perTrade; // max amountIn per trade, token smallest unit; 0 = disabled
        uint256 daily; // max cumulative amountIn per UTC day; 0 = disabled
        uint256 spent; // amountIn spent today
        uint256 day; // UTC day number (block.timestamp / 1 days)
    }

    mapping(address => Limit) public limits;

    // ---------------------------------------------------------------------
    // Events
    // ---------------------------------------------------------------------
    event AdminTransferStarted(address indexed currentAdmin, address indexed pendingAdmin);
    event AdminUpdated(address indexed admin);
    event BotUpdated(address indexed bot);
    event PausedUpdated(bool paused);
    event MaxDeadlineUpdated(uint256 seconds_);

    event PairUpdated(address indexed tokenIn, address indexed tokenOut, uint24 fee);
    event LimitUpdated(address indexed token, uint256 perTrade, uint256 daily);

    event Deposited(address indexed token, address indexed from, uint256 amount);
    event Withdrawn(address indexed token, address indexed to, uint256 amount);
    event Wrapped(uint256 amount);
    event Unwrapped(uint256 amount);
    event TokenAssociated(address indexed token, int64 responseCode);

    event Trade(
        bytes32 indexed decisionId,
        address indexed tokenIn,
        address indexed tokenOut,
        uint256 amountIn,
        uint256 amountOut,
        address bot
    );

    // ---------------------------------------------------------------------
    // Errors
    // ---------------------------------------------------------------------
    error NotAdmin();
    error NotBot();
    error EnforcedPause();
    error Reentrancy();
    error ZeroAddress();
    error ZeroAmount();
    error SameToken();
    error PairDisabled();
    error TradingDisabled();
    error PerTradeLimitExceeded();
    error DailyLimitExceeded();
    error BadDeadline();
    error ZeroMinAmountOut();
    error InsufficientOutput();
    error TokenCallFailed();
    error NotContract();
    error AssociateFailed(int64 responseCode);

    uint256 private _locked = 1;

    constructor(
        address admin_,
        address bot_,
        address router_,
        address quoteToken_,
        address whbarContract_,
        uint256 maxDeadlineSeconds_
    ) payable {
        if (admin_ == address(0) || bot_ == address(0)) revert ZeroAddress();
        if (router_ == address(0) || quoteToken_ == address(0)) revert ZeroAddress();

        admin = admin_;
        bot = bot_;
        router = router_;
        quoteToken = quoteToken_;
        whbarContract = whbarContract_;
        maxDeadlineSeconds = maxDeadlineSeconds_ == 0 ? 300 : maxDeadlineSeconds_;

        emit AdminUpdated(admin_);
        emit BotUpdated(bot_);
        emit MaxDeadlineUpdated(maxDeadlineSeconds);
    }

    // ---------------------------------------------------------------------
    // Modifiers
    // ---------------------------------------------------------------------
    modifier onlyAdmin() {
        if (msg.sender != admin) revert NotAdmin();
        _;
    }

    modifier onlyBot() {
        if (msg.sender != bot) revert NotBot();
        _;
    }

    modifier whenNotPaused() {
        if (paused) revert EnforcedPause();
        _;
    }

    modifier nonReentrant() {
        if (_locked != 1) revert Reentrancy();
        _locked = 2;
        _;
        _locked = 1;
    }

    // ---------------------------------------------------------------------
    // Admin: roles & safety
    // ---------------------------------------------------------------------
    function setBot(address bot_) external onlyAdmin {
        if (bot_ == address(0)) revert ZeroAddress();
        bot = bot_;
        emit BotUpdated(bot_);
    }

    function setPaused(bool paused_) external onlyAdmin {
        paused = paused_;
        emit PausedUpdated(paused_);
    }

    function setMaxDeadlineSeconds(uint256 seconds_) external onlyAdmin {
        if (seconds_ < 30 || seconds_ > 1 days) revert BadDeadline();
        maxDeadlineSeconds = seconds_;
        emit MaxDeadlineUpdated(seconds_);
    }

    /// @notice Two-step admin transfer. The new admin must call acceptAdmin().
    function transferAdmin(address newAdmin) external onlyAdmin {
        if (newAdmin == address(0)) revert ZeroAddress();
        pendingAdmin = newAdmin;
        emit AdminTransferStarted(admin, newAdmin);
    }

    function acceptAdmin() external {
        if (msg.sender != pendingAdmin) revert NotAdmin();
        admin = msg.sender;
        pendingAdmin = address(0);
        emit AdminUpdated(msg.sender);
    }

    // ---------------------------------------------------------------------
    // Admin: DEX configuration
    // ---------------------------------------------------------------------
    /// @notice Enable (fee > 0) or disable (fee == 0) a tokenIn => tokenOut route.
    function setPair(address tokenIn, address tokenOut, uint24 fee) external onlyAdmin {
        if (tokenIn == address(0) || tokenOut == address(0)) revert ZeroAddress();
        if (tokenIn == tokenOut) revert SameToken();
        // Any real SaucerSwap fee tier is below 100%. 0 disables the route.
        if (fee > 1_000_000) revert PairDisabled();

        pairFee[tokenIn][tokenOut] = fee;
        emit PairUpdated(tokenIn, tokenOut, fee);
    }

    /// @notice Configure per-trade and daily limits for an input token.
    /// @dev Set both to 0 to disable trading with this token.
    function setLimit(address token, uint256 perTrade, uint256 daily) external onlyAdmin {
        if (token == address(0)) revert ZeroAddress();
        if (perTrade != 0 && daily != 0 && perTrade > daily) revert PerTradeLimitExceeded();

        limits[token] = Limit({perTrade: perTrade, daily: daily, spent: 0, day: _today()});
        emit LimitUpdated(token, perTrade, daily);
    }

    // ---------------------------------------------------------------------
    // Admin: custody
    // ---------------------------------------------------------------------
    function deposit(address token, uint256 amount) external onlyAdmin nonReentrant {
        if (token == address(0)) revert ZeroAddress();
        if (amount == 0) revert ZeroAmount();

        _safeTransferFrom(token, msg.sender, address(this), amount);
        emit Deposited(token, msg.sender, amount);
    }

    function depositHBAR() external payable onlyAdmin {
        if (msg.value == 0) revert ZeroAmount();
        emit Deposited(address(0), msg.sender, msg.value);
    }

    function withdraw(address token, address to, uint256 amount) external onlyAdmin nonReentrant {
        if (to == address(0)) revert ZeroAddress();
        if (amount == 0) revert ZeroAmount();

        _safeTransfer(token, to, amount);
        emit Withdrawn(token, to, amount);
    }

    function withdrawHBAR(address payable to, uint256 amount) external onlyAdmin nonReentrant {
        if (to == address(0)) revert ZeroAddress();
        if (amount == 0 || address(this).balance < amount) revert ZeroAmount();

        (bool ok,) = to.call{value: amount}("");
        if (!ok) revert TokenCallFailed();
        emit Withdrawn(address(0), to, amount);
    }

    /// @notice Wrap native HBAR held by the vault into WHBAR.
    function wrapHBAR(uint256 amount) external onlyAdmin nonReentrant {
        if (whbarContract == address(0)) revert ZeroAddress();
        if (amount == 0 || address(this).balance < amount) revert ZeroAmount();

        IWHBAR(whbarContract).deposit{value: amount}();
        emit Wrapped(amount);
    }

    /// @notice Unwrap WHBAR held by the vault and send the HBAR to admin.
    function unwrapHBAR(uint256 amount) external onlyAdmin nonReentrant {
        if (whbarContract == address(0)) revert ZeroAddress();
        if (amount == 0) revert ZeroAmount();

        IWHBAR(whbarContract).withdraw(amount);

        (bool ok,) = payable(admin).call{value: amount}("");
        if (!ok) revert TokenCallFailed();
        emit Unwrapped(amount);
    }

    /// @notice Associate an HTS token with this contract (Hedera only).
    /// @dev Contracts must be associated before they can hold an HTS token.
    ///      Call this after deployment for quoteToken and every asset token.
    function associateToken(address token) external onlyAdmin {
        if (token == address(0)) revert ZeroAddress();

        int64 responseCode = IHederaTokenService(HTS_PRECOMPILE).associateToken(address(this), token);
        if (responseCode != HTS_SUCCESS && responseCode != HTS_TOKEN_ALREADY_ASSOCIATED) {
            revert AssociateFailed(responseCode);
        }
        emit TokenAssociated(token, responseCode);
    }

    // ---------------------------------------------------------------------
    // Bot: execution
    // ---------------------------------------------------------------------
    /// @notice Buy `asset` with `amountIn` quoteToken (e.g. USDC -> WHBAR).
    /// @param decisionId Off-chain decision/HCS reference, emitted for audit.
    function buy(address asset, uint256 amountIn, uint256 minAmountOut, uint256 deadline, bytes32 decisionId)
        external
        onlyBot
        whenNotPaused
        nonReentrant
        returns (uint256 amountOut)
    {
        amountOut = _swap(quoteToken, asset, amountIn, minAmountOut, deadline, decisionId);
    }

    /// @notice Sell `amountIn` asset for quoteToken (e.g. WHBAR -> USDC).
    /// @param decisionId Off-chain decision/HCS reference, emitted for audit.
    function sell(address asset, uint256 amountIn, uint256 minAmountOut, uint256 deadline, bytes32 decisionId)
        external
        onlyBot
        whenNotPaused
        nonReentrant
        returns (uint256 amountOut)
    {
        amountOut = _swap(asset, quoteToken, amountIn, minAmountOut, deadline, decisionId);
    }

    // ---------------------------------------------------------------------
    // Internal execution
    // ---------------------------------------------------------------------
    function _swap(
        address tokenIn,
        address tokenOut,
        uint256 amountIn,
        uint256 minAmountOut,
        uint256 deadline,
        bytes32 decisionId
    ) internal returns (uint256 received) {
        if (tokenIn == tokenOut) revert SameToken();
        if (amountIn == 0) revert ZeroAmount();
        if (minAmountOut == 0) revert ZeroMinAmountOut();

        uint24 fee = pairFee[tokenIn][tokenOut];
        if (fee == 0) revert PairDisabled();

        if (deadline < block.timestamp || deadline > block.timestamp + maxDeadlineSeconds) {
            revert BadDeadline();
        }

        // Enforce the admin's per-trade and daily budget before any external call.
        _checkAndSpend(tokenIn, amountIn);

        uint256 balanceBefore = IERC20(tokenOut).balanceOf(address(this));

        _safeApprove(tokenIn, router, amountIn);
        uint256 routerAmountOut = ISaucerSwapV2Router(router)
            .exactInput(
                ISaucerSwapV2Router.ExactInputParams({
                    path: abi.encodePacked(tokenIn, fee, tokenOut),
                    recipient: address(this),
                    deadline: deadline,
                    amountIn: amountIn,
                    amountOutMinimum: minAmountOut
                })
            );
        _safeApprove(tokenIn, router, 0);

        uint256 balanceAfter = IERC20(tokenOut).balanceOf(address(this));
        received = balanceAfter - balanceBefore;

        // The router already checks amountOutMinimum; check the actual balance
        // delta too, so fee-on-transfer / rebasing tokens cannot under-deliver.
        if (routerAmountOut < minAmountOut || received < minAmountOut) revert InsufficientOutput();

        emit Trade(decisionId, tokenIn, tokenOut, amountIn, received, msg.sender);
    }

    function _checkAndSpend(address token, uint256 amount) internal {
        Limit storage limit = limits[token];
        if (limit.perTrade == 0 || limit.daily == 0) revert TradingDisabled();

        if (amount > limit.perTrade) revert PerTradeLimitExceeded();

        uint256 today = _today();
        if (limit.day != today) {
            limit.day = today;
            limit.spent = 0;
        }

        if (limit.spent + amount > limit.daily) revert DailyLimitExceeded();
        limit.spent += amount;
    }

    function _today() internal view returns (uint256) {
        return block.timestamp / 1 days;
    }

    // ---------------------------------------------------------------------
    // ERC20 helpers (self-contained, no external dependency)
    // ---------------------------------------------------------------------
    function _safeTransfer(address token, address to, uint256 amount) private {
        _callOptionalReturn(token, abi.encodeWithSelector(IERC20.transfer.selector, to, amount));
    }

    function _safeTransferFrom(address token, address from, address to, uint256 amount) private {
        _callOptionalReturn(token, abi.encodeWithSelector(IERC20.transferFrom.selector, from, to, amount));
    }

    function _safeApprove(address token, address spender, uint256 amount) private {
        // Some tokens (USDT-style) require resetting the allowance to zero first.
        _callOptionalReturn(token, abi.encodeWithSelector(IERC20.approve.selector, spender, 0));
        if (amount != 0) {
            _callOptionalReturn(token, abi.encodeWithSelector(IERC20.approve.selector, spender, amount));
        }
    }

    function _callOptionalReturn(address token, bytes memory data) private {
        if (token.code.length == 0) revert NotContract();

        (bool success, bytes memory returndata) = token.call(data);
        if (!success) {
            assembly {
                revert(add(returndata, 0x20), mload(returndata))
            }
        }
        if (returndata.length != 0) {
            if (!abi.decode(returndata, (bool))) revert TokenCallFailed();
        }
    }

    // ---------------------------------------------------------------------
    // Views
    // ---------------------------------------------------------------------
    function remainingDaily(address token) external view returns (uint256) {
        Limit storage limit = limits[token];
        if (limit.perTrade == 0 || limit.daily == 0) return 0;
        if (limit.day != _today()) return limit.daily;

        return limit.daily > limit.spent ? limit.daily - limit.spent : 0;
    }

    // ---------------------------------------------------------------------
    // Receive HBAR
    function tokenBalance(address token) external view returns (uint256) {
        return IERC20(token).balanceOf(address(this));
    }

    function hbarBalance() external view returns (uint256) {
        return address(this).balance;
    }

    /// @dev Accept HBAR from admin deposits and from WHBAR.withdraw().
    receive() external payable {
        if (msg.sender != admin && msg.sender != whbarContract) revert NotAdmin();
    }
}
