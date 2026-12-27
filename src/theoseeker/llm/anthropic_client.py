"""Anthropic Messages protocol client.

Some providers (Anthropic itself, and Anthropic-compatible endpoints such as
DeepSeek's https://api.deepseek.com/anthropic) speak the Messages dialect
instead of OpenAI chat completions. TheoSeeker supports both dialects for any
family: the protocol is orthogonal to the provider.

The Messages API has no JSON response mode, so JSON discipline is enforced
client-side: the system prompt carries a JSON instruction, thinking blocks
are dropped, leading prose is stripped, and the repair parser runs before
schema validation. Everything else mirrors the OpenAI-protocol clients:
retries, usage accounting, schema validation.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from theoseeker.llm.base import LLMProvider
from theoseeker.llm.response_parser import parse_json_payload, validate_schema

logger = logging.getLogger(__name__)

_JSON_INSTRUCTION = (
    "Respond with a single valid JSON object and nothing else. "
    "No prose, no markdown fences."
)
# Reasoning models may emit thinking blocks; the plain API returns them as
# <thinking>…</thinking> text that must be removed before JSON parsing.
_THINK_RE = re.compile(r"<thinking>.*?</thinking>", re.DOTALL | re.IGNORECASE)


class AnthropicClient(LLMProvider):
    """Concrete provider speaking the Anthropic Messages protocol."""

    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.anthropic.com",
        model: str = "claude-sonnet-5-6",
        *,
        version: str = "2023-06-01",
        temperature: float = 1.0,
        max_tokens: int = 8192,
        timeout: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        if not api_key:
            raise ValueError("AnthropicClient requires an API key")
        if not base_url:
            raise ValueError("AnthropicClient requires a base URL")
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self._max_retries = max(1, max_retries)
        self.calls = 0
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.base_url = base_url.rstrip("/")
        self._headers = {
            "x-api-key": api_key,
            "anthropic-version": version,
            "content-type": "application/json",
        }

    def available(self) -> bool:
        return bool(self._headers.get("x-api-key"))

    @retry(
        retry=retry_if_exception_type(httpx.HTTPError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        reraise=True,
    )
    def _request(self, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "system": f"{system_prompt}\n\n{_JSON_INSTRUCTION}",
            "messages": [{"role": "user", "content": user_prompt}],
        }
        with httpx.Client(timeout=self.timeout) as http:
            response = http.post(
                f"{self.base_url}/v1/messages",
                headers=self._headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
        self.calls += 1
        usage = data.get("usage") or {}
        self.total_input_tokens += int(usage.get("input_tokens") or 0)
        self.total_output_tokens += int(usage.get("output_tokens") or 0)
        blocks = data.get("content") or []
        text = "".join(
            block.get("text", "") for block in blocks if block.get("type") == "text"
        )
        if not text.strip():
            raise ValueError("Empty response from Anthropic Messages endpoint")
        return text

    def ask(self, system_prompt: str, user_prompt: str, *, schema: str = "") -> dict[str, Any]:
        raw = self._request(system_prompt, user_prompt)
        cleaned = _THINK_RE.sub("", raw).strip()
        try:
            payload = parse_json_payload(cleaned)
        except ValueError:
            # No JSON mode on Messages: try harder to isolate the object.
            payload = parse_json_payload(_strip_prelude(cleaned))
        return validate_schema(payload, schema)


def _strip_prelude(text: str) -> str:
    """Drop leading prose before the first '{' (common without JSON mode)."""
    idx = text.find("{")
    if idx > 0:
        return text[idx:]
    return text
