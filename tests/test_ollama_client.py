"""Tests for the Ollama client. The tests use a fake opener and never use the network."""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from ai.ollama_client import OllamaClient, OllamaError, resolve_ollama


class FakeResponse(io.BytesIO):
    """A response object that works as a context manager."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def json_opener(payloads: dict[str, object], calls: list | None = None):
    """Return an opener that answers each URL path with a JSON payload."""

    def opener(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if calls is not None:
            body = req.data if hasattr(req, "data") else None
            calls.append((url, json.loads(body) if body else None))
        for path, payload in payloads.items():
            if url.endswith(path):
                return FakeResponse(json.dumps(payload).encode("utf-8"))
        raise urllib.error.URLError("no route")

    return opener


def failing_opener(req, timeout=None):
    raise urllib.error.URLError("connection refused")


TAGS = {"/api/tags": {"models": [{"name": "llama3.2:3b"}, {"name": "qwen3:4b"}]}}


def test_ollama_available_false_on_error():
    client = OllamaClient(base_url="http://x:1", opener=failing_opener)
    assert client.available() is False


def test_ollama_models_lists_names():
    client = OllamaClient(base_url="http://x:1", opener=json_opener(TAGS))
    assert client.available() is True
    assert client.models() == ["llama3.2:3b", "qwen3:4b"]


def test_ollama_generate_parses_response():
    calls: list = []
    opener = json_opener({"/api/generate": {"response": "hi"}}, calls)
    client = OllamaClient(base_url="http://x:1", opener=opener)
    assert client.generate("llama3.2:3b", "say hi", json_mode=True) == "hi"
    url, body = calls[0]
    assert url == "http://x:1/api/generate"
    assert body["stream"] is False
    assert body["format"] == "json"


def test_ollama_generate_strips_think_tags():
    opener = json_opener({"/api/generate": {"response": "<think>x</think>\n{\"a\": 1}"}})
    client = OllamaClient(base_url="http://x:1", opener=opener)
    assert client.generate("qwen3:4b", "p") == '{"a": 1}'


def test_ollama_generate_http_error_raises():
    def opener(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 500, "boom", {}, None)

    client = OllamaClient(base_url="http://x:1", opener=opener)
    with pytest.raises(OllamaError):
        client.generate("m", "p")


def test_ollama_generate_bad_body_raises():
    def opener(req, timeout=None):
        return FakeResponse(b"not json")

    client = OllamaClient(base_url="http://x:1", opener=opener)
    with pytest.raises(OllamaError):
        client.generate("m", "p")


def test_ollama_embed_returns_vectors():
    opener = json_opener({"/api/embed": {"embeddings": [[0.1, 0.2], [0.3, 0.4]]}})
    client = OllamaClient(base_url="http://x:1", opener=opener)
    assert client.embed("nomic-embed-text", ["a", "b"]) == [[0.1, 0.2], [0.3, 0.4]]


def test_resolve_ollama_none_when_provider_none():
    client = OllamaClient(base_url="http://x:1", opener=json_opener(TAGS))
    assert resolve_ollama(client, env={"LLM_PROVIDER": "none"}) is None


def test_resolve_ollama_none_when_probe_fails():
    client = OllamaClient(base_url="http://x:1", opener=failing_opener)
    assert resolve_ollama(client, env={}) is None


def test_resolve_ollama_none_when_model_missing():
    client = OllamaClient(base_url="http://x:1", opener=json_opener(TAGS))
    assert resolve_ollama(client, env={"LLM_MODEL": "mistral:7b"}) is None


def test_resolve_ollama_default_model():
    client = OllamaClient(base_url="http://x:1", opener=json_opener(TAGS))
    assert resolve_ollama(client, env={}) == (client, "llama3.2:3b")


def test_resolve_ollama_legacy_env_name():
    client = OllamaClient(base_url="http://x:1", opener=json_opener(TAGS))
    assert resolve_ollama(client, env={"ZOMATO_OLLAMA_MODEL": "qwen3:4b"}) == (
        client,
        "qwen3:4b",
    )
