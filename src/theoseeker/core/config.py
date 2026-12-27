"""Configuration loading for TheoSeeker.

Three layers, applied in increasing priority:

1. ``config/settings.yaml`` — repository defaults.
2. Per-project overrides stored in the database (merged by callers).
3. Environment variables (``.env``): secrets and deployment-specific values.

API keys never live in YAML files; they come from environment variables only.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Repository root: src/theoseeker/core/config.py -> ../../..
REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"

load_dotenv(REPO_ROOT / ".env")  # no-op when the file is absent


class DeepSeekSettings(BaseModel):
    """Legacy block kept for backwards compatibility with older .env files."""

    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    api_key: str = Field(default="", repr=False)
    timeout: float = 120.0
    max_retries: int = 3
    temperature: float = 1.0
    max_tokens: int = 8192


class GenericAPISettings(BaseModel):
    base_url: str = "http://127.0.0.1:11434/v1"
    model: str = "local-model"
    api_key: str = Field(default="", repr=False)


class LLMSettings(BaseModel):
    """Reasoning-engine selection.

    ``family`` picks the provider family (deepseek, openai, anthropic, google,
    xai, mistral, qwen, custom, mock) — it supplies the default base URL and
    the environment variable holding the API key. ``protocol`` picks the wire
    dialect TheoSeeker speaks: openai (chat completions) or anthropic
    (Messages). Both are editable per experiment from the Settings page;
    ``model`` accepts any ID, catalogued or not.
    """

    provider: str = "mock"  # legacy alias of family, kept for old configs
    family: str = "mock"
    protocol: str = ""  # openai | anthropic; empty = use the family's native dialect
    model: str = ""
    base_url: str = ""  # empty = use the family default
    temperature: float = 1.0
    max_tokens: int = 8192
    request_timeout_seconds: float = 120.0
    max_retries: int = 3
    family_bases: dict[str, str] = Field(default_factory=dict)  # env-provided per-family URLs
    deepseek: DeepSeekSettings = Field(default_factory=DeepSeekSettings)
    generic: GenericAPISettings = Field(default_factory=GenericAPISettings)


class DiscoverySettings(BaseModel):
    max_generations: int = 3
    max_candidates_per_generation: int = 8
    api_budget_calls: int = 500
    api_budget_tokens: int = 4_000_000
    autonomy_mode: str = "supervised"
    require_approval_for: list[str] = Field(default_factory=lambda: ["generalization", "new_generation"])


class ValidationSettings(BaseModel):
    symbolic: bool = True
    numerical: bool = True
    numerical_cases: int = 64
    lean: bool = False
    lean_timeout_seconds: float = 600.0


class GraphSettings(BaseModel):
    semantic_matching: bool = True


class StorageSettings(BaseModel):
    database_url: str = f"sqlite:///{(DATA_DIR / 'theoseeker.db').as_posix()}"


class ReportingSettings(BaseModel):
    output_dir: str = str(DATA_DIR / "experiments")
    formats: list[str] = Field(default_factory=lambda: ["markdown", "json"])


class WebSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000


class LoggingSettings(BaseModel):
    level: str = "INFO"


class Settings(BaseModel):
    """Root settings object for the whole application."""

    llm: LLMSettings = Field(default_factory=LLMSettings)
    discovery: DiscoverySettings = Field(default_factory=DiscoverySettings)
    validation: ValidationSettings = Field(default_factory=ValidationSettings)
    graph: GraphSettings = Field(default_factory=GraphSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    reporting: ReportingSettings = Field(default_factory=ReportingSettings)
    web: WebSettings = Field(default_factory=WebSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

    model_config = {"extra": "ignore"}


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    return data or {}


def _apply_env_overrides(raw: dict[str, Any]) -> None:
    """Inject deployment-specific values and secrets from the environment."""
    llm_raw = raw.get("llm", {})

    # New-style selection: family / protocol / model / base URL.
    if os.environ.get("LLM_PROVIDER"):  # legacy alias
        llm_raw["family"] = os.environ["LLM_PROVIDER"]
    if os.environ.get("LLM_FAMILY"):
        llm_raw["family"] = os.environ["LLM_FAMILY"]
    if os.environ.get("LLM_PROTOCOL"):
        llm_raw["protocol"] = os.environ["LLM_PROTOCOL"]
    if os.environ.get("LLM_MODEL"):
        llm_raw["model"] = os.environ["LLM_MODEL"]
    if os.environ.get("LLM_BASE_URL"):
        llm_raw["base_url"] = os.environ["LLM_BASE_URL"]

    # Per-family overrides via the catalog's env names; DEEPSEEK_API_BASE is
    # the alias the DeepSeek docs use for the OpenAI-compatible endpoint.
    family_env_pairs = [
        ("DEEPSEEK_API_BASE", "deepseek"),
        ("OPENAI_API_BASE", "openai"),
        ("ANTHROPIC_BASE_URL", "anthropic"),
        ("GEMINI_API_BASE", "google"),
        ("XAI_API_BASE", "xai"),
        ("MISTRAL_API_BASE", "mistral"),
        ("QWEN_API_BASE", "qwen"),
    ]
    for env_name, family_key in family_env_pairs:
        if os.environ.get(env_name):
            llm_raw.setdefault("family_bases", {})[family_key] = os.environ[env_name]

    # Legacy blocks kept for old .env files.
    deepseek_raw = llm_raw.setdefault("deepseek", {})
    if os.environ.get("DEEPSEEK_API_KEY"):
        deepseek_raw["api_key"] = os.environ["DEEPSEEK_API_KEY"]
        llm_raw.setdefault("family_keys", {})["deepseek"] = os.environ["DEEPSEEK_API_KEY"]
    if os.environ.get("DEEPSEEK_BASE_URL"):
        deepseek_raw["base_url"] = os.environ["DEEPSEEK_BASE_URL"]
    if os.environ.get("DEEPSEEK_MODEL"):
        deepseek_raw["model"] = os.environ["DEEPSEEK_MODEL"]

    generic_raw = llm_raw.setdefault("generic", {})
    if os.environ.get("GENERIC_API_KEY"):
        generic_raw["api_key"] = os.environ["GENERIC_API_KEY"]
    if os.environ.get("GENERIC_BASE_URL"):
        generic_raw["base_url"] = os.environ["GENERIC_BASE_URL"]
    if os.environ.get("GENERIC_MODEL"):
        generic_raw["model"] = os.environ["GENERIC_MODEL"]

    storage_raw = raw.setdefault("storage", {})
    if os.environ.get("THEOSEEKER_DATABASE"):
        storage_raw["database_url"] = os.environ["THEOSEEKER_DATABASE"]

    web_raw = raw.setdefault("web", {})
    if os.environ.get("THEOSEEKER_WEB_HOST"):
        web_raw["host"] = os.environ["THEOSEEKER_WEB_HOST"]
    if os.environ.get("THEOSEEKER_WEB_PORT"):
        web_raw["port"] = int(os.environ["THEOSEEKER_WEB_PORT"])

    if os.environ.get("THEOSEEKER_LOG_LEVEL"):
        raw.setdefault("logging", {})["level"] = os.environ["THEOSEEKER_LOG_LEVEL"]


def load_settings(config_path: Path | None = None) -> Settings:
    """Load settings from YAML plus environment overrides."""
    path = config_path or (CONFIG_DIR / "settings.yaml")
    raw = _read_yaml(path)
    _apply_env_overrides(raw)
    return Settings.model_validate(raw)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached application-wide settings (use ``load_settings`` to force a reload)."""
    return load_settings()


def load_prompts(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Load the versioned prompt registry."""
    data = _read_yaml(path or (CONFIG_DIR / "prompts.yaml"))
    if not data:
        raise FileNotFoundError("config/prompts.yaml not found or empty")
    return data


def load_domains(path: Path | None = None) -> dict[str, Any]:
    """Load the mathematical domain registry (Module 0)."""
    data = _read_yaml(path or (CONFIG_DIR / "domains.yaml"))
    return data.get("domains", {})
