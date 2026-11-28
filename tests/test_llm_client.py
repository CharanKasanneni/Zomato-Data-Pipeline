"""Tests for the provider adapters in ai/llm_client.py.

The tests use fake SDK client objects. They never use the network and need no API key.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.llm_client import (
    AnthropicClient,
    LLMError,
    OllamaClient,
    OpenAIClient,
    resolve_embedder,
    resolve_llm,
)


class FakeOpenAISDK:
    """A fake of the parts of openai.OpenAI that the adapter uses."""

    def __init__(self, text="hello", fail=False):
        self.calls = []
        self.fail = fail
        self.text = text
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._chat))
        self.embeddings = SimpleNamespace(create=self._embed)

    def _chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("api down")
        msg = SimpleNamespace(content=self.text)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    def _embed(self, **kwargs):
        self.calls.append(kwargs)
        data = [SimpleNamespace(embedding=[float(i), 1.0]) for i, _ in enumerate(kwargs["input"])]
        return SimpleNamespace(data=data)


class FakeAnthropicSDK:
    """A fake of the parts of anthropic.Anthropic that the adapter uses."""

    def __init__(self, text="hello", stop_reason="end_turn"):
        self.calls = []
        self.text = text
        self.stop_reason = stop_reason
        self.messages = SimpleNamespace(create=self._create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        content = [
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=self.text),
        ]
        return SimpleNamespace(content=content, stop_reason=self.stop_reason)


def test_openai_generate_json_mode():
    sdk = FakeOpenAISDK(text='{"a": 1}')
    client = OpenAIClient(sdk_client=sdk)
    assert client.provider == "openai"
    assert client.generate("gpt-4o-mini", "p", json_mode=True) == '{"a": 1}'
    call = sdk.calls[0]
    assert call["model"] == "gpt-4o-mini"
    assert call["response_format"] == {"type": "json_object"}
    assert call["messages"][-1] == {"role": "user", "content": "p"}


def test_openai_error_maps_to_llm_error():
    client = OpenAIClient(sdk_client=FakeOpenAISDK(fail=True))
    with pytest.raises(LLMError):
        client.generate("gpt-4o-mini", "p")


def test_openai_embed():
    client = OpenAIClient(sdk_client=FakeOpenAISDK())
    assert client.embed("text-embedding-3-small", ["a", "b"]) == [[0.0, 1.0], [1.0, 1.0]]


def test_anthropic_generate_reads_text_blocks():
    sdk = FakeAnthropicSDK(text='{"a": 1}')
    client = AnthropicClient(sdk_client=sdk)
    assert client.provider == "anthropic"
    assert client.generate("claude-opus-5-5", "p", json_mode=True) == '{"a": 1}'
    call = sdk.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["messages"] == [{"role": "user", "content": "p"}]
    assert "JSON" in call["system"]
    for key in ("temperature", "top_p", "top_k"):
        assert key not in call


def test_anthropic_refusal_raises():
    client = AnthropicClient(sdk_client=FakeAnthropicSDK(stop_reason="refusal"))
    with pytest.raises(LLMError):
        client.generate("claude-opus-5-5", "p")


def test_anthropic_has_no_embeddings():
    client = AnthropicClient(sdk_client=FakeAnthropicSDK())
    with pytest.raises(LLMError):
        client.embed("x", ["a"])


def test_resolve_llm_none_provider():
    assert resolve_llm(env={"LLM_PROVIDER": "none"}) is None


def test_resolve_llm_unknown_provider_is_none():
    assert resolve_llm(env={"LLM_PROVIDER": "foo"}) is None


def test_resolve_llm_openai_without_key_is_none():
    assert resolve_llm(env={"LLM_PROVIDER": "openai"}) is None


def test_resolve_llm_anthropic_without_key_is_none():
    assert resolve_llm(env={"LLM_PROVIDER": "anthropic"}) is None


def test_resolve_llm_openai_default_model():
    client = OpenAIClient(sdk_client=FakeOpenAISDK())
    result = resolve_llm(env={"LLM_PROVIDER": "openai"}, client=client)
    assert result == (client, "gpt-4o-mini")


def test_resolve_llm_anthropic_model_from_env():
    client = AnthropicClient(sdk_client=FakeAnthropicSDK())
    env = {"LLM_PROVIDER": "anthropic", "LLM_MODEL": "claude-haiku-5-5"}
    assert resolve_llm(env=env, client=client) == (client, "claude-haiku-5-5")


class FakeOllama(OllamaClient):
    """An Ollama client with fixed answers and no network."""

    def __init__(self, up=True, names=("nomic-embed-text:latest",)):
        super().__init__(base_url="http://x:1")
        self.up = up
        self.names = list(names)

    def available(self, probe_timeout_s: float = 1.0) -> bool:
        return self.up

    def models(self) -> list[str]:
        return self.names


def test_resolve_embedder_off_without_embed_model():
    assert resolve_embedder(env={}, ollama_client=FakeOllama()) is None


def test_resolve_embedder_ollama_matches_latest_tag():
    ollama = FakeOllama()
    env = {"EMBED_MODEL": "nomic-embed-text"}
    assert resolve_embedder(env=env, ollama_client=ollama) == (ollama, "nomic-embed-text")


def test_resolve_embedder_anthropic_falls_back_to_ollama():
    ollama = FakeOllama()
    env = {"LLM_PROVIDER": "anthropic", "EMBED_MODEL": "nomic-embed-text"}
    assert resolve_embedder(env=env, ollama_client=ollama) == (ollama, "nomic-embed-text")


def test_resolve_embedder_anthropic_ollama_down_gives_none():
    env = {"LLM_PROVIDER": "anthropic", "EMBED_MODEL": "nomic-embed-text"}
    assert resolve_embedder(env=env, ollama_client=FakeOllama(up=False)) is None


def test_resolve_embedder_openai():
    client = OpenAIClient(sdk_client=FakeOpenAISDK())
    env = {"LLM_PROVIDER": "openai", "EMBED_MODEL": "text-embedding-3-small"}
    assert resolve_embedder(env=env, client=client) == (client, "text-embedding-3-small")
