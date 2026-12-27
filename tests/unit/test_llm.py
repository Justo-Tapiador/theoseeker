"""Unit tests: LLM layer (mock provider, JSON repair, factory)."""

from __future__ import annotations

import pytest

from theoseeker.core.config import Settings
from theoseeker.llm.base import LLMProvider
from theoseeker.llm.factory import build_provider
from theoseeker.llm.mock import MockLLM
from theoseeker.llm.prompts import render_prompt
from theoseeker.llm.response_parser import parse_json_payload, validate_schema


class TestMockProvider:
    def test_implements_interface(self):
        assert isinstance(MockLLM(), LLMProvider)

    def test_decompose_returns_validated_schema(self):
        r = MockLLM().ask("sys", "proof text", schema="decompose_proof")
        assert len(r.steps) >= 3
        assert r.steps[-1].dependencies  # chained steps

    def test_generalize_returns_candidates_as_conjectures(self):
        r = MockLLM().ask("sys", "ctx", schema="propose_generalization")
        assert len(r.candidates) >= 1
        assert all(c.status == "conjecture" for c in r.candidates)

    def test_counterexample_probe(self):
        r = MockLLM().ask("sys", "ctx", schema="find_counterexamples")
        assert r.verdict == "not_refuted"

    def test_unknown_schema_returns_generic(self):
        r = MockLLM().ask("sys", "ctx", schema="whatever")
        assert r == {"result": "mock"}


class TestJsonRepair:
    def test_code_fence_stripped(self):
        assert parse_json_payload('```json\n{"a": 1}\n```') == {"a": 1}

    def test_prose_wrapped_payload(self):
        assert parse_json_payload('Sure! {"a": 2} hope it helps') == {"a": 2}

    def test_trailing_comma_repaired(self):
        assert parse_json_payload('{"a": [1, 2,],}') == {"a": [1, 2]}

    def test_smart_quotes_repaired(self):
        assert parse_json_payload('{"a": “hello”}') == {"a": "hello"}

    def test_empty_raises(self):
        with pytest.raises(ValueError):
            parse_json_payload("")

    def test_schema_validation_rejects_wrong_shape(self):
        with pytest.raises(ValueError):
            validate_schema({"steps": "not-a-list"}, "decompose_proof")


class TestFactory:
    def test_mock_from_settings(self):
        s = Settings()
        s.llm.family = "mock"
        assert build_provider(s).name == "mock"

    def test_anthropic_protocol_without_key_raises(self):
        # Messages dialect requires a real key (no EMPTY fallback there)

        s = Settings()
        s.llm.family = "anthropic"
        s.llm.protocol = "anthropic"
        with pytest.raises(ValueError):
            build_provider(s)

    def test_unknown_family_raises(self):
        s = Settings()
        s.llm.family = "nonexistent"
        with pytest.raises(KeyError):
            build_provider(s)

    def test_openai_family_default_routing(self, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        s = Settings()
        s.llm.family = "openai"
        s.llm.model = "gpt-6.2-sol"
        p = build_provider(s)
        assert p.base_url == "https://api.openai.com/v1"
        assert p.model == "gpt-6.2-sol"

    def test_deepseek_anthropic_protocol_switches_url(self, monkeypatch):
        monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
        monkeypatch.setenv("DEEPSEEK_API_BASE", "https://api.deepseek.com")
        s = Settings()
        s.llm.family = "deepseek"
        s.llm.protocol = "anthropic"
        s.llm.model = "deepseek-flash"
        p = build_provider(s)
        assert p.name == "anthropic"
        assert p.base_url == "https://api.deepseek.com/anthropic"

    def test_custom_family_with_explicit_url(self, monkeypatch):
        monkeypatch.setenv("CUSTOM_API_KEY", "k")
        s = Settings()
        s.llm.family = "custom"
        s.llm.base_url = "http://localhost:1234/v1"
        s.llm.model = "my-model"
        p = build_provider(s)
        assert p.base_url == "http://localhost:1234/v1"
        assert p.model == "my-model"

    def test_legacy_generic_alias_maps_to_custom(self, monkeypatch):
        monkeypatch.setenv("CUSTOM_API_KEY", "k")
        s = Settings()
        s.llm.family = "generic"
        s.llm.base_url = "http://localhost:1234/v1"
        p = build_provider(s)
        assert p.base_url == "http://localhost:1234/v1"


class TestPrompts:
    def test_render_substitutes_context(self):
        system, user, version = render_prompt(
            "decompose_proof",
            domain_name="Real Analysis",
            theorem_name="T",
            statement="s",
            hypotheses="- h",
            proof_text="p",
        )
        assert "Real Analysis" in user
        assert "T" in user
        assert version == "1"

    def test_unknown_prompt_raises(self):
        with pytest.raises(KeyError):
            render_prompt("no_such_prompt")
