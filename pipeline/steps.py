"""The five pipeline steps. run_pipeline.py and the Airflow DAG both use this module.

Step order: reload_raw -> dbt_build_core -> enrich_reviews -> dbt_build_ai -> publish_postgres.
This module is the only place that defines the step order.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Callable, Mapping, Sequence

from pipeline.settings import Paths, get_paths

STEP_ORDER: tuple[str, ...] = (
    "reload_raw",
    "dbt_build_core",
    "enrich_reviews",
    "dbt_build_ai",
    "publish_postgres",
)


def step_reload_raw(paths: Paths) -> dict[str, int]:
    """Reload all raw tables from the lake. Return the row count of each table."""
    from warehouse.load_raw import reload_raw

    return reload_raw(paths.db_path, paths.lake_dir)


def step_dbt_build_core(paths: Paths) -> None:
    """Build and test all dbt nodes that do not have the tag ai."""
    from pipeline.dbt import run_dbt

    run_dbt(["build", "--exclude", "tag:ai"], paths)


def step_enrich_reviews(paths: Paths) -> int:
    """Enrich the new reviews. Return the number of new rows.

    The step uses the configured LLM provider. If no LLM is available,
    the step uses VADER and the keyword topics.
    """
    from ai.enrich_reviews import enrich_reviews
    from ai.llm_client import resolve_llm

    return enrich_reviews(paths.db_path, llm=resolve_llm())


def step_dbt_build_ai(paths: Paths) -> None:
    """Build and test the dbt nodes that have the tag ai."""
    from pipeline.dbt import run_dbt

    run_dbt(["build", "--select", "tag:ai"], paths)


def step_publish_postgres(paths: Paths, env: Mapping[str, str] | None = None) -> object:
    """Copy the mart tables to Postgres. Skip the step if ZOMATO_PG_URL is not set.

    Return the row count of each table, or the text "skipped" when the step does nothing.
    """
    if env is None:
        env = os.environ
    pg_url = env.get("ZOMATO_PG_URL")
    if not pg_url:
        return "skipped: ZOMATO_PG_URL is not set"
    from warehouse.publish_postgres import publish_marts

    return publish_marts(paths.db_path, pg_url)


StepFn = Callable[[Paths], object]

_URL_PASSWORD = re.compile(r"(://[^:/@\s]+:)[^@\s]*@")

STEPS: dict[str, StepFn] = {
    "reload_raw": step_reload_raw,
    "dbt_build_core": step_dbt_build_core,
    "enrich_reviews": step_enrich_reviews,
    "dbt_build_ai": step_dbt_build_ai,
    "publish_postgres": step_publish_postgres,
}


@dataclass
class StepResult:
    """The result of one step."""

    name: str
    ok: bool
    seconds: float
    detail: str


def _summary(value: object) -> str:
    """Return a short text for the return value of a step."""
    if value is None:
        return "ok"
    if isinstance(value, dict):
        return ", ".join(f"{k}={v}" for k, v in value.items())
    return str(value)


def run_all(
    paths: Paths,
    only: Sequence[str] | None = None,
    steps: Mapping[str, StepFn] | None = None,
) -> list[StepResult]:
    """Run the steps in STEP_ORDER. Stop at the first step that fails.

    only selects a subset of the steps. The steps always run in STEP_ORDER.
    The function raises ValueError for an unknown step name before it runs a step.
    """
    steps = STEPS if steps is None else steps
    if only is not None:
        for name in only:
            if name not in STEP_ORDER:
                raise ValueError(f"unknown step: {name}")
        selected = [name for name in STEP_ORDER if name in set(only)]
    else:
        selected = list(STEP_ORDER)

    results: list[StepResult] = []
    for name in selected:
        start = time.perf_counter()
        try:
            value = steps[name](paths)
        except Exception as exc:  # noqa: BLE001 - record the failure and stop
            detail = _URL_PASSWORD.sub(r"\1***@", repr(exc))
            results.append(StepResult(name, False, time.perf_counter() - start, detail))
            break
        results.append(StepResult(name, True, time.perf_counter() - start, _summary(value)))
    return results


def airflow_callable(name: str) -> Callable[[], None]:
    """Return a function without arguments that runs one step. For Airflow.

    The function raises KeyError now if the name is unknown.
    The returned function raises the error of the step, so Airflow marks the task as failed.
    """
    step = STEPS[name]

    def _run() -> None:
        step(get_paths())

    _run.__name__ = f"run_{name}"
    return _run
