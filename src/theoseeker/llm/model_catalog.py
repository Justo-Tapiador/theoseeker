"""The model catalog: known model families, IDs and their defaults.

The catalog is data, not law: the Settings page always allows typing any
model ID and any base URL. What the catalog provides is (a) a curated,
current list to pick from, (b) the default base URL and environment-variable
names per family, and (c) the default wire protocol (OpenAI-style chat
completions vs. Anthropic Messages) so TheoSeeker speaks the right dialect
without further configuration.

Verified against public listings in December 2026; providers change their
catalogs frequently, so "Test connection" in Settings is the live source of
truth for what a given key can call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import yaml

from theoseeker.core.config import CONFIG_DIR


@dataclass
class ModelInfo:
    id: str
    name: str
    status: str = "current"


@dataclass
class FamilyInfo:
    key: str
    label: str
    protocol: str = "openai"  # openai | anthropic
    base_url: str = ""
    env_key: str = ""
    base_env: str = ""
    anthropic_base_url: str = ""
    models: list[ModelInfo] = field(default_factory=list)

    def model_by_id(self, model_id: str) -> ModelInfo | None:
        for m in self.models:
            if m.id == model_id:
                return m
        return None


@lru_cache(maxsize=1)
def catalog() -> dict[str, FamilyInfo]:
    """Load and cache the model catalog from config/models.yaml."""
    path = CONFIG_DIR / "models.yaml"
    with open(path, encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    families: dict[str, FamilyInfo] = {}
    for key, spec in (raw.get("families") or {}).items():
        families[key] = FamilyInfo(
            key=key,
            label=spec.get("label", key.title()),
            protocol=spec.get("protocol", "openai"),
            base_url=spec.get("base_url", ""),
            env_key=spec.get("env_key", ""),
            base_env=spec.get("base_env", ""),
            anthropic_base_url=spec.get("anthropic_base_url", ""),
            models=[
                ModelInfo(
                    id=m.get("id", ""),
                    name=m.get("name", m.get("id", "")),
                    status=m.get("status", "current"),
                )
                for m in spec.get("models", [])
            ],
        )
    return families


def get_family(key: str) -> FamilyInfo:
    families = catalog()
    if key not in families:
        raise KeyError(f"unknown model family '{key}'. Known: {sorted(families)}")
    return families[key]


def known_family_keys() -> list[str]:
    return sorted(catalog())


def default_base_url(family_key: str, *, protocol: str = "openai") -> str:
    """Default base URL for a family under a protocol.

    DeepSeek (and other providers) expose both an OpenAI-compatible and an
    Anthropic-compatible endpoint; the family carries both when they differ.
    """
    family = get_family(family_key)
    if protocol == "anthropic" and family.anthropic_base_url:
        return family.anthropic_base_url
    return family.base_url


def effective_base_url(family_key: str, *, protocol: str = "openai") -> str:
    """Default base URL with the family's environment override applied.

    The environment override (e.g. DEEPSEEK_API_BASE) is honoured as-is: it
    names one specific endpoint, and the user pointed it there deliberately.
    When no override exists and the family has a separate Anthropic-compatible
    URL, the protocol selects which one is used.
    """
    import os

    family = get_family(family_key)
    url = default_base_url(family_key, protocol=protocol)
    if family.base_env and os.environ.get(family.base_env):
        env_url = os.environ[family.base_env].strip()
        # If the env var holds the OpenAI endpoint but the user switched to
        # the Anthropic dialect, prefer the family's Anthropic URL when it
        # exists (e.g. DeepSeek: api.deepseek.com -> api.deepseek.com/anthropic).
        if protocol == "anthropic" and family.anthropic_base_url and env_url.rstrip(
            "/"
        ) == family.base_url.rstrip("/"):
            return family.anthropic_base_url
        url = env_url
    return url


def catalog_for_ui() -> dict[str, Any]:
    """JSON-ready catalog for the Settings page."""
    out: dict[str, Any] = {}
    for key, family in catalog().items():
        out[key] = {
            "key": key,
            "label": family.label,
            "protocol": family.protocol,
            "base_url": family.base_url,
            "anthropic_base_url": family.anthropic_base_url,
            "env_key": family.env_key,
            "base_env": family.base_env,
            "models": [
                {"id": m.id, "name": m.name, "status": m.status} for m in family.models
            ],
        }
    return out
