// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {IERC20} from "../../src/interfaces/IERC20.sol";

/// @notice Minimal HTS shim for fork tests.
/// Translates the HTS transferToken precompile call used by SaucerSwap pools
/// into an ERC20 transferFrom. The pool must approve this address first.
contract MockHtsShim {
    int64 private constant SUCCESS = 22;

    function transferToken(
        address token,
        address from,
        address to,
        int64 amount
    ) external returns (int64) {
        require(
            IERC20(token).transferFrom(from, to, uint256(uint64(amount))),
            "MockHts: transferFrom failed"
        );
        return SUCCESS;
    }

    function associateToken(address, address) external pure returns (int64) {
        return SUCCESS;
    }
}
