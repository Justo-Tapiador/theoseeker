"""API budget enforcement.

``discovery.api_budget_calls`` and ``discovery.api_budget_tokens`` existed in
the settings since v0.1 but nothing read them. v0.2 wraps the reasoning
engine in :class:`BudgetedProvider`: once the configured number of calls or
tokens is exhausted the wrapper raises :class:`BudgetExhausted`, the engine
stops *at a checkpoint* (after persisting everything produced so far) and
reports the stop in the event log. Partial results are never discarded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from theoseeker.llm.base import LLMProvider


class BudgetExhausted(RuntimeError):
    """Raised by a budgeted provider when the configured budget is spent."""


@dataclass
class Budget:
    """Call and token limits (``None`` = unlimited) plus usage counters."""

    max_calls: int | None = None
    max_tokens: int | None = None
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    stopped_reason: str = field(default="")

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def exhausted(self) -> str:
        """Why the budget is exhausted (empty string when it is not)."""
        if self.max_calls is not None and self.calls >= self.max_calls:
            return f"call budget of {self.max_calls} API calls reached"
        if self.max_tokens is not None and self.tokens >= self.max_tokens:
            return f"token budget of {self.max_tokens} tokens reached"
        return ""

    def snapshot(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "max_calls": self.max_calls,
            "max_tokens": self.max_tokens,
            "stopped_reason": self.stopped_reason,
        }


class BudgetedProvider(LLMProvider):
    """Transparent wrapper enforcing a :class:`Budget` around any provider."""

    name = "budgeted"

    def __init__(self, inner: LLMProvider, budget: Budget) -> None:
        self.inner = inner
        self.budget = budget
        # Keep the wrapped provider's public name so logs stay readable.
        self.name = getattr(inner, "name", "provider")

    @property
    def calls(self) -> int:  # mirrors the provider attribute the engine reads
        return self.budget.calls

    def available(self) -> bool:
        return self.inner.available()

    def test_connection(self) -> tuple[bool, str]:
        return self.inner.test_connection()

    def ask(self, system_prompt: str, user_prompt: str, *, schema: str = "") -> dict[str, Any]:
        reason = self.budget.exhausted()
        if reason:
            self.budget.stopped_reason = reason
            raise BudgetExhausted(reason)
        before = getattr(self.inner, "calls", 0)
        response = self.inner.ask(system_prompt, user_prompt, schema=schema)
        after = getattr(self.inner, "calls", 0)
        self.budget.calls += max(1, after - before)
        # OpenAI-protocol clients expose prompt/completion counters, the
        # Anthropic-protocol client input/output ones: read whichever exist.
        if hasattr(self.inner, "total_input_tokens"):
            self.budget.prompt_tokens = int(getattr(self.inner, "total_input_tokens") or 0)
            self.budget.completion_tokens = int(getattr(self.inner, "total_output_tokens") or 0)
        else:
            self.budget.prompt_tokens = int(getattr(self.inner, "total_prompt_tokens", 0) or 0)
            self.budget.completion_tokens = int(getattr(self.inner, "total_completion_tokens", 0) or 0)
        reason = self.budget.exhausted()
        if reason:
            self.budget.stopped_reason = reason
        return response
