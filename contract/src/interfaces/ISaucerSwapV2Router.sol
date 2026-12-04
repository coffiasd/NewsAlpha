// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @notice SaucerSwap V2 SwapRouter (Uniswap V3 style).
/// @dev Testnet: 0.0.1414040 -> 0x0000000000000000000000000000000000159398
interface ISaucerSwapV2Router {
    struct ExactInputParams {
        bytes path;
        address recipient;
        uint256 deadline;
        uint256 amountIn;
        uint256 amountOutMinimum;
    }

    function exactInput(ExactInputParams calldata params) external payable returns (uint256 amountOut);
}
