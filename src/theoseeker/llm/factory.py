"""Provider factory.

Builds the configured provider from settings, applying project-level overrides
when present. Two orthogonal decisions happen here:

1. **Family** — which provider family (deepseek, openai, anthropic, google,
   xai, mistral, qwen, custom, mock). The family supplies defaults: base URL
   and the environment variable holding the API key.
2. **Protocol** — which wire dialect TheoSeeker speaks to that family:
   OpenAI-style chat completions or Anthropic Messages. The catalog carries a
   per-family default (DeepSeek, for instance, offers both endpoints), and
   the user can force either one in Settings.

Legacy names ``deepseek``/``generic`` keep working: ``deepseek`` maps to the
deepseek family, ``generic`` to the custom family.
"""

from __future__ import annotations

import os
from typing import Any

from theoseeker.core.config import Settings
from theoseeker.llm.anthropic_client import AnthropicClient
from theoseeker.llm.base import LLMProvider
from theoseeker.llm.deepseek import DeepSeekClient
from theoseeker.llm.mock import MockLLM
from theoseeker.llm.model_catalog import effective_base_url, get_family

_LEGACY_FAMILY_ALIASES = {
    "generic": "custom",
}


def build_provider(settings: Settings, overrides: dict[str, Any] | None = None) -> LLMProvider:
    """Instantiate the LLM provider selected by settings (or project overrides)."""
    overrides = dict(overrides or {})
    llm = settings.llm
    family_key = str(overrides.pop("family", None) or llm.family) or llm.provider
    family_key = _LEGACY_FAMILY_ALIASES.get(family_key, family_key).lower()

    if family_key == "mock":
        return MockLLM()

    family = get_family(family_key)

    # Protocol: explicit override > settings. The global default in settings
    # ("openai") must not silently override the family's native dialect —
    # Anthropic's own endpoint speaks Messages, not chat completions — so when
    # the user has not explicitly chosen a protocol, the family's default wins.
    protocol = str(overrides.pop("protocol", None) or llm.protocol or family.protocol).lower()
    if protocol not in {"openai", "anthropic"}:
        raise ValueError(f"Unknown protocol '{protocol}'. Expected: openai or anthropic.")

    # Resolution order: explicit override > settings base_url > family catalog
    # default (which already applies the family's env-var override). The env
    # override is protocol-aware: DEEPSEEK_API_BASE points at the OpenAI
    # endpoint, and switching dialect switches the DeepSeek URL to /anthropic.
    explicit_base = overrides.pop("base_url", None) or (llm.base_url or "")
    base_url = explicit_base or effective_base_url(family_key, protocol=protocol)
    if not base_url:
        raise ValueError(
            f"No base URL configured for family '{family_key}'. "
            "Set one in Settings or via its environment variable."
        )
    model = str(overrides.pop("model", None) or llm.model or "")
    if not model:
        model = family.models[0].id if family.models else "local-model"

    api_key = overrides.pop("api_key", None)
    if not api_key and family.env_key:
        api_key = os.environ.get(family.env_key, "")
    if not api_key:
        api_key = os.environ.get(f"{family_key.upper()}_API_KEY", "")
    if not api_key and family_key == "deepseek":
        api_key = llm.deepseek.api_key  # legacy .env field

    temperature = float(overrides.get("temperature", llm.temperature))
    max_tokens = int(overrides.get("max_tokens", llm.max_tokens))
    timeout = float(overrides.get("timeout", llm.request_timeout_seconds))
    max_retries = int(overrides.get("max_retries", llm.max_retries))

    if protocol == "anthropic":
        if not api_key:
            raise ValueError(
                f"Protocol 'anthropic' selected but no API key found for family "
                f"'{family_key}' (set {family.env_key or family_key.upper() + '_API_KEY'})."
            )
        return AnthropicClient(
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            max_retries=max_retries,
        )

    # OpenAI-compatible dialect, any family.
    client = DeepSeekClient(
        api_key=api_key or "EMPTY",
        base_url=base_url,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
        max_retries=max_retries,
    )
    client.name = f"{family_key}-openai"
    return client
