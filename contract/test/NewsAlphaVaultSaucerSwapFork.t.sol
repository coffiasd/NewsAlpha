// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {Test, console} from "forge-std/Test.sol";
import {NewsAlphaVault} from "../src/NewsAlphaVault.sol";
import {IERC20} from "../src/interfaces/IERC20.sol";
import {MockERC20} from "./mocks/MockERC20.sol";
import {MockHtsShim} from "./mocks/MockHtsShim.sol";

/// @notice Fork test against the real Hedera testnet SaucerSwap V2 router/pool.
///
/// The HTS token storage is replaced with local ERC20 mocks and 0x167 is shimmed
/// so the real V2 pool can perform its transferToken call. This keeps the real
/// router/pool bytecode and pool state, while avoiding Foundry's incomplete HTS
/// token-proxy emulation.
///
/// Run:
///   RUN_FORK_TESTS=true forge test --match-contract NewsAlphaVaultSaucerSwapForkTest \
///     --fork-url https://testnet.hashio.io/api -vvv
contract NewsAlphaVaultSaucerSwapForkTest is Test {
    address constant HTS = address(0x167);
    address constant ROUTER = 0x0000000000000000000000000000000000159398; // 0.0.1414040
    address constant USDC = 0x0000000000000000000000000000000000001549; // 0.0.5449
    address constant WHBAR = 0x0000000000000000000000000000000000003aD2; // 0.0.15058
    address constant POOL = 0x914B98992d7eD602D1f5d9084ECe8160Fc0e741a; // 0.0.9283328 USDC/WHBAR 0.30%
    uint24 constant FEE = 3000;

    bytes32 constant BUY_DECISION = keccak256("mock_buy_001");
    bytes32 constant SELL_DECISION = keccak256("mock_sell_001");

    NewsAlphaVault internal vault;
    address internal admin;
    address internal bot;

    function setUp() public {
        if (!vm.envOr("RUN_FORK_TESTS", false)) {
            vm.skip(true);
            return;
        }
        vm.createSelectFork(
            vm.envOr("HEDERA_RPC_URL", string("https://testnet.hashio.io/api"))
        );
        assertEq(block.chainid, 296, "expected Hedera testnet");

        // Local token implementations + HTS shim.
        MockERC20 usdcImpl = new MockERC20("USD Coin", "USDC", 6);
        MockERC20 whbarImpl = new MockERC20("Wrapped HBAR", "WHBAR", 8);
        vm.etch(USDC, address(usdcImpl).code);
        vm.etch(WHBAR, address(whbarImpl).code);
        vm.etch(HTS, address(new MockHtsShim()).code);

        admin = makeAddr("admin");
        bot = makeAddr("bot");

        vault = new NewsAlphaVault(admin, bot, ROUTER, USDC, address(0), 300);

        vm.startPrank(admin);
        vault.setPair(USDC, WHBAR, FEE);
        vault.setPair(WHBAR, USDC, FEE);
        vault.setLimit(USDC, 1_000_000, 10_000_000);
        vault.setLimit(WHBAR, 100_000_000, 1_000_000_000);
        vm.stopPrank();

        deal(USDC, address(vault), 100 * 1e6);
        deal(WHBAR, address(vault), 100 * 1e8);
        deal(USDC, POOL, 1_000_000 * 1e6);
        deal(WHBAR, POOL, 1_000_000 * 1e8);

        // The shim performs transferFrom(pool, vault, amount).
        vm.startPrank(POOL);
        IERC20(USDC).approve(HTS, type(uint256).max);
        IERC20(WHBAR).approve(HTS, type(uint256).max);
        vm.stopPrank();

        // HTS transferToken uses its own authorization, not the router allowance.
        // Pre-approve the vault's tokens to the shim for the input leg.
        vm.startPrank(address(vault));
        IERC20(USDC).approve(HTS, type(uint256).max);
        IERC20(WHBAR).approve(HTS, type(uint256).max);
        vm.stopPrank();
    }

    function testRealRouterBuyMockSignal() public {
        uint256 beforeUsdc = IERC20(USDC).balanceOf(address(vault));
        uint256 beforeWhbar = IERC20(WHBAR).balanceOf(address(vault));

        vm.prank(bot);
        uint256 out = vault.buy(
            WHBAR,
            1_000_000,
            1,
            block.timestamp + 120,
            BUY_DECISION
        );

        assertGt(out, 0, "real router buy should receive WHBAR");
        assertEq(IERC20(USDC).balanceOf(address(vault)), beforeUsdc - 1_000_000);
        assertEq(IERC20(WHBAR).balanceOf(address(vault)), beforeWhbar + out);
    }

    function testRealRouterSellMockSignal() public {
        uint256 beforeUsdc = IERC20(USDC).balanceOf(address(vault));
        uint256 beforeWhbar = IERC20(WHBAR).balanceOf(address(vault));

        vm.prank(bot);
        uint256 out = vault.sell(
            WHBAR,
            1_000_000_00,
            1,
            block.timestamp + 120,
            SELL_DECISION
        );

        assertGt(out, 0, "real router sell should receive USDC");
        assertEq(IERC20(WHBAR).balanceOf(address(vault)), beforeWhbar - 1_000_000_00);
        assertEq(IERC20(USDC).balanceOf(address(vault)), beforeUsdc + out);
    }

    function testRealRouterBuyThenSell() public {
        vm.prank(bot);
        uint256 bought = vault.buy(
            WHBAR,
            1_000_000,
            1,
            block.timestamp + 120,
            BUY_DECISION
        );
        assertGt(bought, 0);

        vm.prank(bot);
        uint256 sold = vault.sell(
            WHBAR,
            bought,
            1,
            block.timestamp + 120,
            SELL_DECISION
        );
        assertGt(sold, 0);
        console.log("real router buy WHBAR:", bought);
        console.log("real router sell USDC:", sold);
    }
}
