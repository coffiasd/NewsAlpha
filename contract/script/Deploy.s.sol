// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {Script, console} from "forge-std/Script.sol";
import {NewsAlphaVault} from "../src/NewsAlphaVault.sol";

/// @notice Deploy the vault and configure the first pair + limits.
///
/// Required .env:
///   PRIVATE_KEY           admin/deployer ECDSA key (0x...)
///   BOT_ADDRESS           AI bot EOA
///   SAUCERSWAP_ROUTER     testnet: 0x0000000000000000000000000000000000159398
///   QUOTE_TOKEN           testnet USDC: 0x0000000000000000000000000000000000001549
///   ASSET_TOKEN           testnet WHBAR token: 0x0000000000000000000000000000000000003ad2
///   WHBAR_CONTRACT        testnet WHBAR wrapper: 0x0000000000000000000000000000000000003ad1
///   PAIR_FEE              3000 (0.30% pool)
///   PER_TRADE_QUOTE / DAILY_QUOTE
///   PER_TRADE_ASSET / DAILY_ASSET
///
/// Optional:
///   ASSOCIATE=true        call associateToken() for QUOTE_TOKEN + ASSET_TOKEN
///   HBAR_FUND             tinybars sent to the vault at deploy (1 HBAR = 1e8)
///
/// Run:
///   forge script script/Deploy.s.sol:Deploy \
///     --rpc-url hedera_testnet --broadcast --skip-simulation
contract Deploy is Script {
    struct Config {
        address bot;
        address router;
        address quoteToken;
        address assetToken;
        address whbarContract;
        uint24 fee;
        uint256 perTradeQuote;
        uint256 dailyQuote;
        uint256 perTradeAsset;
        uint256 dailyAsset;
        uint256 hbarFund;
        bool associate;
    }

    function run() external returns (NewsAlphaVault vault) {
        uint256 privateKey = vm.envUint("PRIVATE_KEY");
        address deployer = vm.addr(privateKey);
        Config memory cfg = _loadConfig();

        require(!cfg.associate || cfg.hbarFund > 0, "HBAR_FUND required for association");

        vm.startBroadcast(privateKey);

        vault = new NewsAlphaVault{value: cfg.hbarFund}(
            deployer,
            cfg.bot,
            cfg.router,
            cfg.quoteToken,
            cfg.whbarContract,
            300 // max deadline: 5 minutes
        );

        _configure(vault, cfg);

        vm.stopBroadcast();

        console.log("NewsAlphaVault:", address(vault));
        console.log("admin:", deployer);
        console.log("bot:", cfg.bot);
        console.log("quoteToken:", cfg.quoteToken);
        console.log("assetToken:", cfg.assetToken);
    }

    function _loadConfig() internal view returns (Config memory cfg) {
        cfg.bot = vm.envAddress("BOT_ADDRESS");
        cfg.router = vm.envAddress("SAUCERSWAP_ROUTER");
        cfg.quoteToken = vm.envAddress("QUOTE_TOKEN");
        cfg.assetToken = vm.envAddress("ASSET_TOKEN");
        cfg.whbarContract = vm.envAddress("WHBAR_CONTRACT");
        cfg.fee = uint24(vm.envUint("PAIR_FEE"));
        cfg.perTradeQuote = vm.envUint("PER_TRADE_QUOTE");
        cfg.dailyQuote = vm.envUint("DAILY_QUOTE");
        cfg.perTradeAsset = vm.envUint("PER_TRADE_ASSET");
        cfg.dailyAsset = vm.envUint("DAILY_ASSET");
        cfg.hbarFund = vm.envOr("HBAR_FUND", uint256(0));
        cfg.associate = vm.envOr("ASSOCIATE", false);
    }

    function _configure(NewsAlphaVault vault, Config memory cfg) internal {
        vault.setPair(cfg.quoteToken, cfg.assetToken, cfg.fee);
        vault.setPair(cfg.assetToken, cfg.quoteToken, cfg.fee);
        vault.setLimit(cfg.quoteToken, cfg.perTradeQuote, cfg.dailyQuote);
        vault.setLimit(cfg.assetToken, cfg.perTradeAsset, cfg.dailyAsset);

        if (cfg.associate) {
            // Hedera only: a contract must be associated before it can hold HTS tokens.
            vault.associateToken(cfg.quoteToken);
            vault.associateToken(cfg.assetToken);
        }
    }
}
