"""Prompt loading and template rendering.

Prompts are versioned artifacts loaded from ``config/prompts.yaml``. Rendering
uses ``str.format`` with named placeholders; the raw templates are kept
brace-escaped for the JSON examples by using doubled braces in the YAML.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from theoseeker.core.config import load_prompts


@lru_cache(maxsize=1)
def _registry() -> dict[str, dict[str, Any]]:
    return load_prompts()


def get_prompt(name: str) -> dict[str, Any]:
    """Return the raw prompt record (system + user + version)."""
    prompts = _registry()
    if name not in prompts:
        raise KeyError(f"Unknown prompt '{name}'. Known prompts: {sorted(prompts)}")
    return prompts[name]


def render_prompt(name: str, **context: Any) -> tuple[str, str, str]:
    """Render a prompt with ``context``; returns (system, user, version)."""
    record = get_prompt(name)
    system_template: str = record["system"]
    user_template: str = record["user"]
    version = str(record.get("version", ""))
    return system_template.format(**context), user_template.format(**context), version
