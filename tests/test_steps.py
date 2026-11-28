"""Tests for the shared pipeline steps."""
from __future__ import annotations

import pytest

from pipeline.steps import (
    STEP_ORDER,
    STEPS,
    StepResult,
    airflow_callable,
    run_all,
    step_publish_postgres,
)
from pipeline.settings import get_paths


def test_step_order():
    assert STEP_ORDER == (
        "reload_raw",
        "dbt_build_core",
        "enrich_reviews",
        "dbt_build_ai",
        "publish_postgres",
    )


def test_publish_postgres_skips_without_url():
    result = step_publish_postgres(get_paths(), env={})
    assert str(result).startswith("skipped")


def test_publish_postgres_skips_with_empty_url():
    result = step_publish_postgres(get_paths(), env={"ZOMATO_PG_URL": ""})
    assert str(result).startswith("skipped")


def test_steps_keys_match_order():
    assert tuple(STEPS) == STEP_ORDER


def _recorder(calls, fail_on=None):
    def make(name):
        def step(paths):
            calls.append(name)
            if name == fail_on:
                raise RuntimeError("boom")
            return name
        return step
    return {name: make(name) for name in STEP_ORDER}


def test_run_all_stops_on_failure():
    calls: list[str] = []
    results = run_all(get_paths(), steps=_recorder(calls, fail_on="dbt_build_core"))
    assert len(results) == 2
    assert all(isinstance(r, StepResult) for r in results)
    assert results[0].ok is True
    assert results[1].ok is False
    assert "boom" in results[1].detail
    assert calls == ["reload_raw", "dbt_build_core"]


def test_run_all_only_subset_keeps_canonical_order():
    calls: list[str] = []
    results = run_all(
        get_paths(), only=["dbt_build_ai", "reload_raw"], steps=_recorder(calls)
    )
    assert calls == ["reload_raw", "dbt_build_ai"]
    assert [r.name for r in results] == ["reload_raw", "dbt_build_ai"]
    assert all(r.ok for r in results)


def test_run_all_unknown_step_raises():
    with pytest.raises(ValueError, match="unknown step: foo"):
        run_all(get_paths(), only=["foo"], steps=_recorder([]))


def test_airflow_callable_unknown_raises():
    with pytest.raises(KeyError):
        airflow_callable("foo")


def test_airflow_callable_known_is_callable():
    assert callable(airflow_callable("reload_raw"))
