// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @notice WHBAR wrapper contract (not the WHBAR token).
/// @dev Testnet wrapper: 0.0.15057 -> 0x0000000000000000000000000000000000003ad1
///      Testnet token:    0.0.15058 -> 0x0000000000000000000000000000000000003ad2
interface IWHBAR {
    function deposit() external payable;

    function withdraw(uint256 amount) external;
}
