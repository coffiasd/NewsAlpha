// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {IWHBAR} from "../../src/interfaces/IWHBAR.sol";
import {MockERC20} from "./MockERC20.sol";

/// @notice Local stand-in for the Hedera WHBAR wrapper contract.
contract MockWHBAR is IWHBAR {
    MockERC20 public immutable whbarToken;

    constructor(MockERC20 whbarToken_) {
        whbarToken = whbarToken_;
    }

    receive() external payable {}

    function deposit() external payable {
        whbarToken.mint(msg.sender, msg.value);
    }

    function withdraw(uint256 amount) external {
        whbarToken.burn(msg.sender, amount);
        (bool ok,) = payable(msg.sender).call{value: amount}("");
        require(ok, "hbar send failed");
    }
}
