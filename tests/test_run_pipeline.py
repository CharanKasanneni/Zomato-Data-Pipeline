"""Tests for the command line runner run_pipeline.py."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from pipeline.settings import get_paths
from tests.helpers import make_paths, ro_query

ROOT = get_paths().root


def _env(**extra: str) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["LLM_PROVIDER"] = "none"
    env.update(extra)
    return env


def test_run_pipeline_unknown_step(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "run_pipeline.py"), "--steps", "foo"],
        cwd=str(tmp_path),
        env=_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert result.returncode == 2
    assert "unknown step: foo" in result.stderr


@pytest.mark.integration
def test_run_pipeline_end_to_end(tiny_lake, tmp_path):
    paths = make_paths(tmp_path, tiny_lake)
    result = subprocess.run(
        [sys.executable, str(ROOT / "run_pipeline.py")],
        cwd=str(tmp_path),
        env=_env(
            ZOMATO_LAKE_DIR=str(paths.lake_dir),
            ZOMATO_DUCKDB_PATH=str(paths.db_path),
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=900,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for name in ("reload_raw", "dbt_build_core", "enrich_reviews", "dbt_build_ai", "publish_postgres"):
        assert name in result.stdout
    insights = ro_query(paths, "SELECT count(*) FROM marts.mart_review_insights")[0][0]
    snapshot = ro_query(paths, "SELECT count(*) FROM snapshots.snap_restaurants")[0][0]
    assert insights > 0
    assert snapshot > 0
