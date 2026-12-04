// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {IERC20} from "../../src/interfaces/IERC20.sol";
import {ISaucerSwapV2Router} from "../../src/interfaces/ISaucerSwapV2Router.sol";

/// @notice Minimal SaucerSwap V2 router stand-in for local Foundry tests.
/// @dev The real router pulls tokenIn from msg.sender and sends tokenOut to
///      params.recipient. This mock does the same at a configurable rate.
contract MockRouter is ISaucerSwapV2Router {
    address public tokenIn;
    address public tokenOut;
    uint256 public rateNum;
    uint256 public rateDen;
    bool public revertSwap;

    constructor(address tokenIn_, address tokenOut_, uint256 rateNum_, uint256 rateDen_) {
        tokenIn = tokenIn_;
        tokenOut = tokenOut_;
        rateNum = rateNum_;
        rateDen = rateDen_;
    }

    function setPair(address tokenIn_, address tokenOut_) external {
        tokenIn = tokenIn_;
        tokenOut = tokenOut_;
    }

    function setRate(uint256 rateNum_, uint256 rateDen_) external {
        rateNum = rateNum_;
        rateDen = rateDen_;
    }

    function setRevertSwap(bool value) external {
        revertSwap = value;
    }

    function exactInput(ExactInputParams calldata params) external payable returns (uint256 amountOut) {
        require(!revertSwap, "mock: revert");

        amountOut = params.amountIn * rateNum / rateDen;
        require(amountOut >= params.amountOutMinimum, "Too little received");

        require(IERC20(tokenIn).transferFrom(msg.sender, address(this), params.amountIn), "pull failed");
        require(IERC20(tokenOut).transfer(params.recipient, amountOut), "send failed");
    }
}
