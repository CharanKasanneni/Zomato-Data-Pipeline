"""Tests for the review enrichment step and the AI mart."""
from __future__ import annotations

import json

import duckdb
import numpy as np
import pytest

from ai.enrich_reviews import (
    TOPIC_KEYWORDS,
    TOPIC_PRIORITY,
    MAX_LLM_FAILURES_IN_ROW,
    EnrichError,
    classify_topic,
    enrich_reviews,
    enrich_reviews_detailed,
    llm_enrich,
    make_analyzer,
    vader_sentiment,
)
from ai.llm_client import LLMError
from datagen.generate import TOPIC_ORDER, review_text_for
from tests.helpers import ro_query, run_dbt_cli


class FakeLLM:
    """A fake LLM client. It returns a fixed answer and counts the calls."""

    provider = "ollama"

    def __init__(self, answer: str | None = None, fail: bool = False):
        self.answer = answer
        self.fail = fail
        self.calls = 0

    def available(self, probe_timeout_s: float = 1.0) -> bool:
        return True

    def generate(self, model: str, prompt: str, json_mode: bool = False) -> str:
        self.calls += 1
        if self.fail:
            raise LLMError("down")
        return self.answer

    def embed(self, model, texts):
        raise LLMError("no embeddings")


VALID = json.dumps({"sentiment": "negative", "score": -0.7, "topic": "delivery"})


# Unit tests. They need no database.

def test_topic_vocabulary_matches_generator():
    assert TOPIC_PRIORITY == tuple(TOPIC_ORDER)
    assert set(TOPIC_KEYWORDS) == set(TOPIC_PRIORITY)


def test_classify_topic_delivery():
    assert classify_topic("The delivery was late by an hour") == "delivery"


def test_classify_topic_tie_priority():
    # One food_quality hit ("cold") and one delivery hit ("late"). Priority wins.
    assert classify_topic("The food was cold and late") == "food_quality"


def test_classify_topic_most_hits_wins():
    # "cold" gives 1 food_quality hit. "late" and "delivery" give 2 delivery hits.
    assert classify_topic("cold food and late delivery") == "delivery"


def test_classify_topic_other():
    assert classify_topic("ok") == "other"


def test_classify_topic_whole_word_only():
    # "cheaper" and "colder" are not whole-word keyword hits.
    assert classify_topic("colder and cheaper") == "other"
    assert classify_topic("it came ON TIME") == "delivery"


def test_vader_labels():
    analyzer = make_analyzer()
    assert vader_sentiment("Absolutely delicious, loved it", analyzer)[0] == "positive"
    assert vader_sentiment("Terrible, cold and stale", analyzer)[0] == "negative"
    assert vader_sentiment("It is a restaurant", analyzer)[0] == "neutral"


def test_generated_reviews_topic_detectable():
    rng = np.random.default_rng(3)
    hits = 0
    for _ in range(200):
        topic = TOPIC_ORDER[int(rng.integers(0, len(TOPIC_ORDER)))]
        rating = int(rng.integers(1, 6))
        if classify_topic(review_text_for(rating, topic, rng)) != "other":
            hits += 1
    assert hits / 200 >= 0.9


def test_vader_agrees_with_generated_ratings():
    analyzer = make_analyzer()
    rng = np.random.default_rng(5)
    agree = total = 0
    for _ in range(300):
        rating = int(rng.choice([1, 2, 4, 5]))
        topic = TOPIC_ORDER[int(rng.integers(0, len(TOPIC_ORDER)))]
        label, _ = vader_sentiment(review_text_for(rating, topic, rng), analyzer)
        expected = "positive" if rating >= 4 else "negative"
        total += 1
        agree += label == expected
    assert agree / total >= 0.8


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        json.dumps({"sentiment": "great", "score": 0.5, "topic": "delivery"}),
        json.dumps({"sentiment": "positive", "score": 1.5, "topic": "delivery"}),
        json.dumps({"sentiment": "positive", "score": 0.5, "topic": "weather"}),
        json.dumps({"sentiment": "positive", "score": "high", "topic": "price"}),
        json.dumps(["positive"]),
    ],
)
def test_llm_enrich_rejects_bad_answers(answer):
    assert llm_enrich("text", FakeLLM(answer), "fake") is None


def test_llm_enrich_error_gives_none():
    assert llm_enrich("text", FakeLLM(fail=True), "fake") is None


def test_llm_enrich_valid():
    assert llm_enrich("text", FakeLLM(VALID), "fake") == ("negative", -0.7, "delivery")


# Integration tests. They use a copy of the core warehouse.

def _enriched(paths):
    return ro_query(paths, "SELECT count(*) FROM ai.review_enriched")[0][0]


@pytest.mark.integration
def test_enrich_idempotent(warehouse_copy):
    first = enrich_reviews(warehouse_copy.db_path)
    total = ro_query(warehouse_copy, "SELECT count(*) FROM staging.stg_reviews")[0][0]
    assert first == total > 0
    assert enrich_reviews(warehouse_copy.db_path) == 0
    assert _enriched(warehouse_copy) == total


@pytest.mark.integration
def test_enrich_sample_n_caps(warehouse_copy):
    assert enrich_reviews(warehouse_copy.db_path, sample_n=10) == 10
    assert enrich_reviews(warehouse_copy.db_path, sample_n=10) == 10
    assert _enriched(warehouse_copy) == 20


@pytest.mark.integration
def test_enrich_sample_n_from_env(warehouse_copy, monkeypatch):
    monkeypatch.setenv("SAMPLE_N", "7")
    assert enrich_reviews(warehouse_copy.db_path) == 7


@pytest.mark.integration
def test_enrich_ollama_bad_json_falls_back(warehouse_copy):
    fake = FakeLLM("not json")
    assert enrich_reviews(warehouse_copy.db_path, sample_n=5, llm=(fake, "fake")) == 5
    assert fake.calls == 5
    methods = ro_query(warehouse_copy, "SELECT DISTINCT method FROM ai.review_enriched")
    assert methods == [("vader",)]


@pytest.mark.integration
def test_enrich_stops_llm_after_failures_in_row(warehouse_copy):
    fake = FakeLLM(fail=True)
    stats = enrich_reviews_detailed(warehouse_copy.db_path, sample_n=12, llm=(fake, "fake"))
    assert stats.inserted == 12
    assert stats.llm_stopped is True
    assert stats.llm_rows == 0
    assert stats.fallback_rows == 12
    assert fake.calls == MAX_LLM_FAILURES_IN_ROW


@pytest.mark.integration
def test_enrich_ollama_valid_used(warehouse_copy):
    fake = FakeLLM(VALID)
    assert enrich_reviews(warehouse_copy.db_path, sample_n=5, llm=(fake, "fake")) == 5
    rows = ro_query(
        warehouse_copy,
        "SELECT DISTINCT method, sentiment, topic FROM ai.review_enriched",
    )
    assert rows == [("ollama:fake", "negative", "delivery")]


@pytest.mark.integration
def test_enrich_missing_staging(tmp_path):
    db = tmp_path / "zomato.duckdb"
    duckdb.connect(str(db)).close()
    with pytest.raises(EnrichError, match="dbt_build_core"):
        enrich_reviews(db)


@pytest.mark.integration
def test_review_insights_builds(warehouse_copy):
    enrich_reviews(warehouse_copy.db_path)
    result = run_dbt_cli(warehouse_copy, "build", "--select", "tag:ai")
    assert result.returncode == 0, result.stdout + result.stderr
    total, enriched = ro_query(
        warehouse_copy,
        "SELECT (SELECT sum(review_count) FROM marts.mart_review_insights), "
        "(SELECT count(*) FROM ai.review_enriched)",
    )[0]
    assert total == enriched > 0
