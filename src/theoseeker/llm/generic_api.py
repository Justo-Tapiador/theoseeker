"""Generic OpenAI-compatible provider.

Points at any chat-completions endpoint (a local server, another vendor, a
proxy) with configurable base URL, key and model. This is the escape hatch
that keeps TheoSeeker vendor-neutral: nothing in the mathematical core knows
or cares which engine is behind it.
"""

from __future__ import annotations

import logging
from typing import Any

from openai import OpenAI

from theoseeker.llm.base import LLMProvider
from theoseeker.llm.response_parser import parse_json_payload, validate_schema

logger = logging.getLogger(__name__)


class GenericOpenAIClient(LLMProvider):
    """Provider for any OpenAI-compatible API."""

    name = "generic"

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        *,
        temperature: float = 1.0,
        max_tokens: int = 8192,
        timeout: float = 120.0,
    ) -> None:
        if not base_url:
            raise ValueError("GenericOpenAIClient requires a base URL")
        self.model = model or "local-model"
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.calls = 0
        self.client = OpenAI(api_key=api_key or "EMPTY", base_url=base_url, timeout=timeout)

    def available(self) -> bool:
        return bool(self.client.base_url)

    def ask(self, system_prompt: str, user_prompt: str, *, schema: str = "") -> dict[str, Any]:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        self.calls += 1
        content = response.choices[0].message.content
        if not content or not content.strip():
            raise ValueError("Empty response from generic provider")
        payload = parse_json_payload(content)
        return validate_schema(payload, schema)
