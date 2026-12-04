// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {Test} from "forge-std/Test.sol";
import {NewsAlphaVault} from "../src/NewsAlphaVault.sol";
import {MockERC20} from "./mocks/MockERC20.sol";
import {MockRouter} from "./mocks/MockRouter.sol";
import {MockWHBAR} from "./mocks/MockWHBAR.sol";

contract NewsAlphaVaultTest is Test {
    NewsAlphaVault internal vault;
    MockERC20 internal quote; // USDC, 6 decimals
    MockERC20 internal asset; // WHBAR, 8 decimals
    MockRouter internal router;

    address internal admin;
    address internal bot;
    address internal attacker;

    bytes32 internal constant DECISION_ID = keccak256("decision_001");

    function setUp() public {
        admin = makeAddr("admin");
        bot = makeAddr("bot");
        attacker = makeAddr("attacker");

        quote = new MockERC20("USD Coin", "USDC", 6);
        asset = new MockERC20("Wrapped HBAR", "WHBAR", 8);
        router = new MockRouter(address(quote), address(asset), 100, 1);

        vault = new NewsAlphaVault(admin, bot, address(router), address(quote), address(0), 300);

        vm.startPrank(admin);
        vault.setPair(address(quote), address(asset), 3000);
        vault.setPair(address(asset), address(quote), 3000);
        vault.setLimit(address(quote), 100e6, 500e6);
        vault.setLimit(address(asset), 100e8, 500e8);
        vm.stopPrank();

        quote.mint(address(vault), 1_000e6);
        asset.mint(address(vault), 1_000e8);
        asset.mint(address(router), 10_000e8);
        quote.mint(address(router), 10_000e6);
    }

    // ---------------------------------------------------------------------
    // Happy path
    // ---------------------------------------------------------------------
    function testBuyWithinLimits() public {
        vm.prank(bot);
        uint256 amountOut = vault.buy(address(asset), 50e6, 50e8, block.timestamp + 60, DECISION_ID);

        assertEq(amountOut, 50e8);
        assertEq(asset.balanceOf(address(vault)), 1_050e8);
        assertEq(quote.balanceOf(address(vault)), 950e6);
        assertEq(vault.remainingDaily(address(quote)), 450e6);
    }

    function testSellWithinLimits() public {
        router.setPair(address(asset), address(quote));
        router.setRate(1, 100);

        vm.prank(bot);
        uint256 amountOut = vault.sell(address(asset), 40e8, 40e6, block.timestamp + 60, DECISION_ID);

        assertEq(amountOut, 40e6);
        assertEq(quote.balanceOf(address(vault)), 1_040e6);
        assertEq(asset.balanceOf(address(vault)), 960e8);
        assertEq(vault.remainingDaily(address(asset)), 460e8);
    }

    // ---------------------------------------------------------------------
    // Limits
    // ---------------------------------------------------------------------
    function testPerTradeLimit() public {
        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.PerTradeLimitExceeded.selector);
        vault.buy(address(asset), 101e6, 1, block.timestamp + 60, DECISION_ID);
    }

    function testDailyLimitAndUtcReset() public {
        vm.prank(admin);
        vault.setLimit(address(quote), 100e6, 100e6);

        vm.prank(bot);
        vault.buy(address(asset), 60e6, 1, block.timestamp + 60, DECISION_ID);

        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.DailyLimitExceeded.selector);
        vault.buy(address(asset), 50e6, 1, block.timestamp + 60, DECISION_ID);

        vm.warp(block.timestamp + 1 days);

        vm.prank(bot);
        vault.buy(address(asset), 50e6, 1, block.timestamp + 60, DECISION_ID);
        assertEq(vault.remainingDaily(address(quote)), 50e6);
    }

    function testTradingDisabledWhenNoLimit() public {
        vm.prank(admin);
        vault.setLimit(address(quote), 0, 0);

        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.TradingDisabled.selector);
        vault.buy(address(asset), 1e6, 1, block.timestamp + 60, DECISION_ID);
    }

    function testPairDisabled() public {
        vm.prank(admin);
        vault.setPair(address(quote), address(asset), 0);

        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.PairDisabled.selector);
        vault.buy(address(asset), 1e6, 1, block.timestamp + 60, DECISION_ID);
    }

    // ---------------------------------------------------------------------
    // Slippage / deadline
    // ---------------------------------------------------------------------
    function testMinAmountOutRevertsAndDoesNotSpend() public {
        vm.prank(bot);
        vm.expectRevert(bytes("Too little received"));
        vault.buy(address(asset), 50e6, 50e8 + 1, block.timestamp + 60, DECISION_ID);

        assertEq(vault.remainingDaily(address(quote)), 500e6);
    }

    function testZeroMinAmountOutReverts() public {
        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.ZeroMinAmountOut.selector);
        vault.buy(address(asset), 1e6, 0, block.timestamp + 60, DECISION_ID);
    }

    function testDeadlineLimits() public {
        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.BadDeadline.selector);
        vault.buy(address(asset), 1e6, 1, block.timestamp - 1, DECISION_ID);

        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.BadDeadline.selector);
        vault.buy(address(asset), 1e6, 1, block.timestamp + 301, DECISION_ID);
    }

    // ---------------------------------------------------------------------
    // Access control
    // ---------------------------------------------------------------------
    function testOnlyBotCanTrade() public {
        vm.prank(attacker);
        vm.expectRevert(NewsAlphaVault.NotBot.selector);
        vault.buy(address(asset), 1e6, 1, block.timestamp + 60, DECISION_ID);

        vm.prank(attacker);
        vm.expectRevert(NewsAlphaVault.NotBot.selector);
        vault.sell(address(asset), 1e8, 1, block.timestamp + 60, DECISION_ID);
    }

    function testOnlyAdminCanConfigure() public {
        vm.startPrank(attacker);

        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.setLimit(address(quote), 1, 1);

        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.setPair(address(quote), address(asset), 3000);

        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.setBot(attacker);

        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.setPaused(true);

        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.setMaxDeadlineSeconds(60);

        vm.stopPrank();
    }

    function testOnlyAdminCanWithdraw() public {
        vm.prank(attacker);
        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.withdraw(address(quote), attacker, 1e6);

        vm.deal(address(vault), 1 ether);
        vm.prank(attacker);
        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.withdrawHBAR(payable(attacker), 1 ether);
    }

    function testPauseBlocksTradesButNotWithdraw() public {
        vm.prank(admin);
        vault.setPaused(true);

        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.EnforcedPause.selector);
        vault.buy(address(asset), 1e6, 1, block.timestamp + 60, DECISION_ID);

        vm.prank(admin);
        vault.withdraw(address(quote), admin, 10e6);
        assertEq(quote.balanceOf(admin), 10e6);
    }

    function testBotRotation() public {
        address newBot = makeAddr("newBot");

        vm.prank(admin);
        vault.setBot(newBot);

        vm.prank(bot);
        vm.expectRevert(NewsAlphaVault.NotBot.selector);
        vault.buy(address(asset), 1e6, 1, block.timestamp + 60, DECISION_ID);

        vm.prank(newBot);
        vault.buy(address(asset), 1e6, 1, block.timestamp + 60, DECISION_ID);
    }

    function testAdminTwoStepTransfer() public {
        address newAdmin = makeAddr("newAdmin");

        vm.prank(admin);
        vault.transferAdmin(newAdmin);

        vm.prank(newAdmin);
        vault.acceptAdmin();

        assertEq(vault.admin(), newAdmin);

        vm.prank(admin);
        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.setPaused(true);

        vm.prank(newAdmin);
        vault.setPaused(true);
    }

    // ---------------------------------------------------------------------
    // Custody
    // ---------------------------------------------------------------------
    function testAdminCanDepositAndWithdraw() public {
        quote.mint(admin, 100e6);

        vm.startPrank(admin);
        quote.approve(address(vault), 100e6);
        vault.deposit(address(quote), 100e6);
        vault.withdraw(address(quote), admin, 40e6);
        vm.stopPrank();

        assertEq(quote.balanceOf(address(vault)), 1_060e6);
        assertEq(quote.balanceOf(admin), 40e6);
    }

    function testOnlyAdminCanDeposit() public {
        quote.mint(attacker, 1e6);

        vm.startPrank(attacker);
        quote.approve(address(vault), 1e6);
        vm.expectRevert(NewsAlphaVault.NotAdmin.selector);
        vault.deposit(address(quote), 1e6);
        vm.stopPrank();
    }

    function testWithdrawHBAR() public {
        vm.deal(address(vault), 1 ether);

        vm.prank(admin);
        vault.withdrawHBAR(payable(admin), 1 ether);

        assertEq(admin.balance, 1 ether);
        assertEq(address(vault).balance, 0);
    }

    function testWithdrawMoreThanBalanceReverts() public {
        vm.prank(admin);
        vm.expectRevert(bytes("balance"));
        vault.withdraw(address(quote), admin, 10_000e6);
    }

    function testWrapAndUnwrapHBAR() public {
        MockWHBAR whbar = new MockWHBAR(asset);
        NewsAlphaVault hbarVault = new NewsAlphaVault(admin, bot, address(router), address(quote), address(whbar), 300);

        vm.deal(address(hbarVault), 1e8);

        vm.prank(admin);
        hbarVault.wrapHBAR(0.4e8);

        assertEq(asset.balanceOf(address(hbarVault)), 0.4e8);
        assertEq(hbarVault.hbarBalance(), 0.6e8);

        vm.prank(admin);
        hbarVault.unwrapHBAR(0.4e8);

        assertEq(asset.balanceOf(address(hbarVault)), 0);
        assertEq(hbarVault.hbarBalance(), 0.6e8);
        assertEq(admin.balance, 0.4e8);
    }
}
