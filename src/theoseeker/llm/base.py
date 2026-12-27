"""Abstract LLM provider interface.

The mathematical core must never depend on a specific AI vendor. Providers
implement this minimal protocol; the analysis modules only ever talk to it.
Adding a new provider means adding one file here — nothing else changes.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class LLMProvider(ABC):
    """Minimal protocol every reasoning engine must satisfy.

    ``ask`` receives a system prompt, a user prompt and an optional schema name
    (``decompose_proof``, ``propose_generalization``, ...) and returns a plain
    dictionary parsed from the provider's JSON response. Structural correctness
    of the response is the provider's job; *mathematical* correctness is never
    the provider's job — that is what the validation gauntlet is for.
    """

    name: str = "base"

    @abstractmethod
    def ask(self, system_prompt: str, user_prompt: str, *, schema: str = "") -> dict[str, Any]:
        """Send one request and return a parsed JSON object."""
        raise NotImplementedError

    def available(self) -> bool:
        """Whether the provider can serve requests right now."""
        return True

    def test_connection(self) -> tuple[bool, str]:
        """Cheap live check of the provider's configuration.

        Sends a one-line JSON request to the configured endpoint. Returns
        ``(ok, message)``; the message is user-facing and never contains the
        API key. The default implementation performs a real ``ask`` round-trip;
        providers needing a lighter probe may override it.
        """
        try:
            payload = self.ask(
                "You are a connection test. Respond with valid JSON only.",
                'Reply with exactly this JSON object: {"status": "ok"}',
                schema="",
            )
            return True, f"Connected to {self.name}; response: {str(payload)[:80]}"
        except Exception as exc:
            reason = str(exc) or exc.__class__.__name__
            return False, f"{self.name} connection failed: {reason[:200]}"
