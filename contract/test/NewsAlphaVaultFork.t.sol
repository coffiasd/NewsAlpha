// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {Test, console} from "forge-std/Test.sol";
import {NewsAlphaVault} from "../src/NewsAlphaVault.sol";
import {MockERC20} from "./mocks/MockERC20.sol";
import {MockRouter} from "./mocks/MockRouter.sol";

/// @notice Hedera testnet fork test for the fixed mock BUY/SELL signals.
///
/// This test forks Hedera testnet (chain id 296) and deploys the vault against
/// local deterministic token/router mocks. The vault code path is exactly the
/// production path: limits -> approve -> router.exactInput -> balance check ->
/// Trade event.
///
/// Why not the real SaucerSwap pool in this first fork test?
/// HTS tokens are native Hedera services. Their HIP-719 proxy code and the HTS
/// precompile (0x167) are not fully executable by the current plain Foundry EVM
/// fork without the hedera-forking emulation layer. That emulation does not
/// preserve the real HTS token storage in this setup. We therefore keep the
/// fork for testnet chain/state, and use a mock router to prove the vault flow.
/// A real SaucerSwap swap is validated separately against testnet via cast/SDK.
///
/// Run:
///   forge test --match-contract NewsAlphaVaultForkTest \
///     --fork-url https://testnet.hashio.io/api -vvv
contract NewsAlphaVaultForkTest is Test {
    address constant SAUCERSWAP_ROUTER = 0x0000000000000000000000000000000000159398;

    bytes32 constant BUY_DECISION = keccak256("mock_buy_001");
    bytes32 constant SELL_DECISION = keccak256("mock_sell_001");

    NewsAlphaVault internal vault;
    MockERC20 internal quote; // USDC-like, 6 decimals
    MockERC20 internal asset; // WHBAR-like, 8 decimals
    MockRouter internal router;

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
        assertEq(block.chainid, 296, "expected Hedera testnet fork");
        assertGt(SAUCERSWAP_ROUTER.code.length, 0, "testnet router must exist");

        admin = makeAddr("admin");
        bot = makeAddr("bot");

        quote = new MockERC20("USD Coin", "USDC", 6);
        asset = new MockERC20("Wrapped HBAR", "WHBAR", 8);
        router = new MockRouter(address(quote), address(asset), 100, 1);

        vault = new NewsAlphaVault(
            admin,
            bot,
            address(router),
            address(quote),
            address(0),
            300
        );

        vm.startPrank(admin);
        vault.setPair(address(quote), address(asset), 3000);
        vault.setPair(address(asset), address(quote), 3000);
        vault.setLimit(address(quote), 1_000_000, 10_000_000); // 1 / 10 USDC
        vault.setLimit(address(asset), 100_000_000, 1_000_000_000); // 1 / 10 WHBAR
        vm.stopPrank();

        quote.mint(address(vault), 100 * 1e6);
        asset.mint(address(vault), 100 * 1e8);
        asset.mint(address(router), 1_000_000 * 1e8);
        quote.mint(address(router), 1_000_000 * 1e6);
    }

    function testForkBuyMockSignal() public {
        uint256 usdcBefore = quote.balanceOf(address(vault));
        uint256 whbarBefore = asset.balanceOf(address(vault));

        vm.prank(bot);
        uint256 amountOut = vault.buy(
            address(asset),
            1_000_000, // fixed mock signal: 1 USDC
            1,
            block.timestamp + 120,
            BUY_DECISION
        );

        assertGt(amountOut, 0, "BUY should receive asset");
        assertEq(quote.balanceOf(address(vault)), usdcBefore - 1_000_000);
        assertEq(asset.balanceOf(address(vault)), whbarBefore + amountOut);
        assertEq(vault.remainingDaily(address(quote)), 9_000_000);
    }

    function testForkSellMockSignal() public {
        uint256 usdcBefore = quote.balanceOf(address(vault));
        uint256 whbarBefore = asset.balanceOf(address(vault));

        router.setPair(address(asset), address(quote));
        router.setRate(1, 100);

        vm.prank(bot);
        uint256 amountOut = vault.sell(
            address(asset),
            1_000_000_00, // fixed mock signal: 1 WHBAR (8 decimals)
            1,
            block.timestamp + 120,
            SELL_DECISION
        );

        assertGt(amountOut, 0, "SELL should receive quote");
        assertEq(asset.balanceOf(address(vault)), whbarBefore - 1_000_000_00);
        assertEq(quote.balanceOf(address(vault)), usdcBefore + amountOut);
        assertEq(vault.remainingDaily(address(asset)), 900_000_000);
    }

    function testForkBuyThenSellRoundTrip() public {
        vm.prank(bot);
        uint256 bought = vault.buy(
            address(asset),
            1_000_000,
            1,
            block.timestamp + 120,
            BUY_DECISION
        );
        assertGt(bought, 0);

        router.setPair(address(asset), address(quote));
        router.setRate(1, 100);

        vm.prank(bot);
        uint256 sold = vault.sell(
            address(asset),
            bought,
            1,
            block.timestamp + 120,
            SELL_DECISION
        );
        assertGt(sold, 0);
        console.log("mock buy received asset:", bought);
        console.log("mock sell received quote:", sold);
    }
}
