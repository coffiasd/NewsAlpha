// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @notice Minimal HTS system contract interface (precompile at 0x167).
/// @dev A contract can associate tokens to itself with this call.
interface IHederaTokenService {
    function associateToken(address account, address token) external returns (int64 responseCode);
}
