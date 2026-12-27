"""Unit tests: the model catalog and the Anthropic Messages client."""

from __future__ import annotations

import json

import httpx
import pytest

from theoseeker.llm.anthropic_client import AnthropicClient
from theoseeker.llm.model_catalog import (
    catalog,
    catalog_for_ui,
    default_base_url,
    effective_base_url,
    get_family,
    known_family_keys,
)


class TestCatalog:
    def test_all_expected_families_present(self):
        keys = known_family_keys()
        for expected in [
            "deepseek", "openai", "anthropic", "google", "xai",
            "mistral", "qwen", "custom", "mock",
        ]:
            assert expected in keys, f"family {expected} missing from catalog"

    def test_deepseek_has_users_plan_models(self):
        deepseek = get_family("deepseek")
        ids = [m.id for m in deepseek.models]
        assert "deepseek-flash" in ids
        assert "deepseek-v4-pro" in ids

    def test_deepseek_has_both_protocol_urls(self):
        deepseek = get_family("deepseek")
        assert deepseek.base_url == "https://api.deepseek.com"
        assert deepseek.anthropic_base_url == "https://api.deepseek.com/anthropic"

    def test_default_base_url_is_protocol_aware(self):
        assert default_base_url("deepseek", protocol="openai") == "https://api.deepseek.com"
        assert (
            default_base_url("deepseek", protocol="anthropic")
            == "https://api.deepseek.com/anthropic"
        )

    def test_env_override_used_for_openai_protocol(self, monkeypatch):
        monkeypatch.setenv("DEEPSEEK_API_BASE", "https://proxy.example.com")
        assert effective_base_url("deepseek", protocol="openai") == "https://proxy.example.com"

    def test_env_override_at_openai_url_switches_for_anthropic(self, monkeypatch):
        # DEEPSEEK_API_BASE pointing at the documented OpenAI endpoint must not
        # trap the user on the OpenAI dialect: switching dialect switches URL.
        monkeypatch.setenv("DEEPSEEK_API_BASE", "https://api.deepseek.com")
        assert (
            effective_base_url("deepseek", protocol="anthropic")
            == "https://api.deepseek.com/anthropic"
        )

    def test_unknown_family_raises(self):
        with pytest.raises(KeyError):
            get_family("nonexistent")

    def test_ui_catalog_shape(self):
        ui = catalog_for_ui()
        assert ui["deepseek"]["env_key"] == "DEEPSEEK_API_KEY"
        assert ui["anthropic"]["protocol"] == "anthropic"
        assert any(m["id"] == "claude-opus-5-6" for m in ui["anthropic"]["models"])

    def test_every_family_default_protocol_valid(self):
        for key, fam in catalog().items():
            assert fam.protocol in {"openai", "anthropic"}, key
            assert fam.label, key


class TestAnthropicClient:
    def test_requires_key(self):
        with pytest.raises(ValueError):
            AnthropicClient(api_key="", base_url="https://x", model="m")

    def test_requires_base_url(self):
        with pytest.raises(ValueError):
            AnthropicClient(api_key="k", base_url="", model="m")

    def _make(self):
        return AnthropicClient(
            api_key="test-key",
            base_url="https://api.deepseek.com/anthropic",
            model="deepseek-flash",
        )

    def test_request_payload_shape(self, monkeypatch):
        """The wire format: POST {base}/v1/messages with x-api-key header."""
        captured = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["headers"] = dict(request.headers)
            captured["body"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "content": [{"type": "text", "text": '{"answer": 42}'}],
                    "usage": {"input_tokens": 10, "output_tokens": 5},
                },
            )

        transport = httpx.MockTransport(handler)
        client = self._make()
        # patch the transport into the client's httpx.Client construction
        original_client = httpx.Client

        def patched_client(**kwargs):
            kwargs["transport"] = transport
            return original_client(**kwargs)

        monkeypatch.setattr(httpx, "Client", patched_client)

        result = client.ask("Be rigorous.", "What is the answer?")
        assert result == {"answer": 42}
        assert captured["url"] == "https://api.deepseek.com/anthropic/v1/messages"
        assert captured["headers"]["x-api-key"] == "test-key"
        assert "anthropic-version" in captured["headers"]
        assert captured["body"]["model"] == "deepseek-flash"
        assert "Be rigorous." in captured["body"]["system"]
        assert captured["body"]["messages"][0]["role"] == "user"

    def _patch_transport(self, monkeypatch, transport):
        """Route all httpx.Client creation through our mock transport."""
        import functools

        original_client = httpx.Client

        def patched(**kwargs):
            kwargs.pop("transport", None)
            return original_client(transport=transport, **kwargs)

        monkeypatch.setattr(httpx, "Client", functools.partial(patched))

    def test_thinking_blocks_and_prelude_are_stripped(self, monkeypatch):
        raw = "<thinking>let me think</thinking>Here you go: {\"steps\": []}"
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"content": [{"type": "text", "text": raw}]}
            )
        )
        self._patch_transport(monkeypatch, transport)
        client = self._make()
        payload = client.ask("s", "u", schema="decompose_proof")
        assert payload.steps == []

    def test_usage_accounting(self, monkeypatch):
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "content": [{"type": "text", "text": '{"ok": true}'}],
                    "usage": {"input_tokens": 7, "output_tokens": 3},
                },
            )
        )
        self._patch_transport(monkeypatch, transport)
        client = self._make()
        client.ask("s", "u")
        client.ask("s", "u")
        assert client.calls == 2
        assert client.total_input_tokens == 14
        assert client.total_output_tokens == 6

    def test_empty_text_block_raises(self, monkeypatch):
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"content": []})
        )
        self._patch_transport(monkeypatch, transport)
        client = self._make()
        with pytest.raises(ValueError):
            client.ask("s", "u")
