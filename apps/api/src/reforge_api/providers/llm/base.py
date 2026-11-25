"""Common interface so no task is coupled to a single model vendor."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


class LLMProviderError(RuntimeError):
    """Raised when a model provider fails after bounded retries."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        schema_hint: dict[str, Any] | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        """Return a schema-conforming JSON object for a task."""
        ...

    async def embed(self, texts: list[str], *, task: str = "embedding") -> list[list[float]]:
        """Return one embedding vector per input text."""
        ...

    async def aclose(self) -> None:
        ...
