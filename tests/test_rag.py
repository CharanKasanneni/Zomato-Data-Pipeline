"""Tests for the review search and answers in ai/rag.py."""
from __future__ import annotations

import importlib

import pytest

from ai.llm_client import LLMError
from ai.rag import (
    RagAnswer,
    ReviewDoc,
    ReviewIndex,
    answer,
    extractive_answer,
    load_review_docs,
)
from tests.helpers import ro_query

DOCS = [
    ReviewDoc(1, "Spice Hub", "Mumbai", 1, "Delivery was very late and the rider did not call."),
    ReviewDoc(2, "Biryani House", "Delhi", 5, "Tasty biryani with lovely flavour."),
    ReviewDoc(3, "Cafe Blue", "Pune", 2, "Overpriced and not worth the money."),
    ReviewDoc(4, "Wok Box", "Kochi", 2, "Packaging was poor and the gravy spilled."),
]


class FakeLLM:
    provider = "ollama"

    def __init__(self, text="Answer from fake.", fail=False):
        self.text = text
        self.fail = fail
        self.prompts: list[str] = []

    def generate(self, model, prompt, json_mode=False):
        self.prompts.append(prompt)
        if self.fail:
            raise LLMError("down")
        return self.text


class FakeEmbedder:
    """Embeds a text as counts of 3 words: late, biryani, price."""

    provider = "ollama"

    def __init__(self, fail=False):
        self.fail = fail

    def embed(self, model, texts):
        if self.fail:
            raise LLMError("down")
        words = ("late", "biryani", "overpriced")
        return [[float(t.lower().count(w)) for w in words] for t in texts]


@pytest.fixture(scope="module")
def index():
    return ReviewIndex.build(DOCS)


def test_search_finds_delivery_review(index):
    hits = index.search("late delivery")
    assert hits[0][0].review_id == 1


def test_search_empty_query(index):
    assert index.search("") == []
    assert index.search("   ") == []


def test_search_no_match(index):
    assert index.search("xyzzy") == []


def test_search_empty_corpus():
    assert ReviewIndex.build([]).search("late") == []


def test_answer_no_hits(index):
    result = answer("xyzzy", index)
    assert result == RagAnswer("No relevant reviews found.", [], "none")


def test_extractive_answer_sources_match_hits(index):
    hits = index.search("late delivery", k=3)
    result = answer("late delivery", index, k=3)
    assert result.method == "extractive"
    assert result.sources == [d.review_id for d, _ in hits]
    text = extractive_answer("late delivery", hits)
    assert "late" in text.lower()


def test_answer_uses_ollama_fake(index):
    fake = FakeLLM()
    result = answer("late delivery", index, llm=(fake, "fake"))
    assert result.method == "ollama:fake"
    assert result.text == "Answer from fake."
    assert "[1]" in fake.prompts[0]
    assert result.sources[0] == 1


def test_answer_falls_back_on_ollama_error(index):
    result = answer("late delivery", index, llm=(FakeLLM(fail=True), "fake"))
    assert result.method == "extractive"
    assert result.sources[0] == 1


def test_embedding_index_used():
    idx = ReviewIndex.build(DOCS, embedder=(FakeEmbedder(), "fake-embed"))
    assert idx.method == "embeddings:ollama:fake-embed"
    assert idx.search("biryani please")[0][0].review_id == 2


def test_embedding_error_falls_back_to_tfidf():
    idx = ReviewIndex.build(DOCS, embedder=(FakeEmbedder(fail=True), "fake-embed"))
    assert idx.method == "tfidf"
    assert idx.search("late delivery")[0][0].review_id == 1


def test_rag_app_imports():
    module = importlib.import_module("ai.rag_chat")
    assert callable(module.main)


@pytest.mark.integration
def test_load_review_docs(core_warehouse):
    docs = load_review_docs(core_warehouse.db_path)
    expected = ro_query(core_warehouse, "SELECT count(*) FROM staging.stg_reviews")[0][0]
    assert len(docs) == expected > 0
    assert len(load_review_docs(core_warehouse.db_path, limit=5)) == 5
