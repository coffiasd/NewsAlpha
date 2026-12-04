"""Agent-specific errors."""

from __future__ import annotations


class AgentError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def __repr__(self) -> str:
        return f"AgentError(code={self.code!r}, message={self.message!r})"
