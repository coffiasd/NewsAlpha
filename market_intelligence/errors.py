"""Provider-level errors.

Services convert these into the unified ToolResponse statuses instead of
leaking provider-specific exceptions to the agent.
"""

from __future__ import annotations

from typing import Optional


class ProviderError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        source: Optional[str] = None,
        status_code: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.source = source
        self.status_code = status_code

    def __repr__(self) -> str:
        return f"ProviderError(code={self.code!r}, message={self.message!r})"
