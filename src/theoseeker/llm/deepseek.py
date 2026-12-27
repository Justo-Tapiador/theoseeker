"""DeepSeek provider (OpenAI-compatible chat completions API).

DeepSeek exposes an OpenAI-compatible endpoint, so we use the ``openai`` SDK
with a custom ``base_url``. JSON output mode is requested for every call;
responses are then parsed and schema-validated locally.

The client deliberately keeps a small surface (``ask``), and adds:

* retries with exponential backoff (via tenacity),
* usage accounting for budget control,
* a strict no-key-at-rest policy (the key lives in the environment).
"""

from __future__ import annotations

import logging
from typing import Any

from openai import OpenAI
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from theoseeker.llm.base import LLMProvider
from theoseeker.llm.response_parser import parse_json_payload, validate_schema

logger = logging.getLogger(__name__)


class DeepSeekClient(LLMProvider):
    """OpenAI-protocol client: any chat-completions endpoint.

    Born as the DeepSeek client; now the workhorse for every OpenAI-compatible
    family (OpenAI, Gemini's OpenAI bridge, xAI, Mistral, Qwen, custom
    endpoints...). ``name`` is set by the factory to reflect the family.
    """

    name = "deepseek"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-chat",
        *,
        temperature: float = 1.0,
        max_tokens: int = 8192,
        timeout: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        if not api_key:
            raise ValueError("OpenAI-protocol client requires an API key")
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.base_url = base_url
        self._max_retries = max(1, max_retries)
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0
        self.calls = 0
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)

    def available(self) -> bool:
        return bool(self.client.api_key)

    @retry(
        retry=retry_if_exception_type(Exception),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        reraise=True,
    )
    def _request(self, system_prompt: str, user_prompt: str) -> str:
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
        usage = getattr(response, "usage", None)
        if usage is not None:
            self.total_prompt_tokens += getattr(usage, "prompt_tokens", 0) or 0
            self.total_completion_tokens += getattr(usage, "completion_tokens", 0) or 0
        content = response.choices[0].message.content
        if not content or not content.strip():
            raise ValueError(f"Empty response from {self.model} via {self.base_url}")
        return content

    def ask(self, system_prompt: str, user_prompt: str, *, schema: str = "") -> dict[str, Any]:
        raw = self._request(system_prompt, user_prompt)
        payload = parse_json_payload(raw)
        return validate_schema(payload, schema)
