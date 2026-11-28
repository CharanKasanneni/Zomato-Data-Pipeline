"""Shared pytest fixtures.

The integration fixtures build the warehouse with dbt in a subprocess.
"""
from __future__ import annotations

import pytest

from datagen.generate import GenConfig, generate
from pipeline.settings import Paths
from tests.helpers import copy_db, make_paths, run_dbt_cli
from warehouse.load_raw import reload_raw


LLM_ENV_NAMES = (
    "LLM_PROVIDER", "LLM_MODEL", "EMBED_MODEL", "ZOMATO_OLLAMA_MODEL",
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OLLAMA_HOST", "SAMPLE_N",
)


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    """Turn off all LLM providers for each test.

    A local Ollama server can run on the test computer. This fixture makes sure
    that no test sends a request to it or to a paid API.
    Tests that need an LLM inject a fake client.
    """
    for name in LLM_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "none")


@pytest.fixture(scope="session")
def tiny_lake(tmp_path_factory):
    """Return a lake folder with 500 orders. The tests must not change it."""
    lake = tmp_path_factory.mktemp("tiny_lake")
    generate(GenConfig(orders=500, seed=7, review_rate=0.3, out_dir=lake))
    return lake


@pytest.fixture(scope="session")
def core_warehouse(tiny_lake, tmp_path_factory) -> Paths:
    """Return Paths of a warehouse with the raw data and all non-AI dbt models.

    The tests must not change this warehouse. Use warehouse_copy to change data.
    """
    base = tmp_path_factory.mktemp("core_warehouse")
    paths = make_paths(base, tiny_lake)
    reload_raw(paths.db_path, paths.lake_dir)
    result = run_dbt_cli(paths, "build", "--exclude", "tag:ai")
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
    assert result.returncode == 0, "dbt build failed for core_warehouse"
    return paths


@pytest.fixture()
def fresh_paths(tmp_path) -> Paths:
    """Return Paths with its own lake (300 orders) and an empty DuckDB file path."""
    base = tmp_path / "fresh"
    lake = base / "lake"
    generate(GenConfig(orders=300, seed=11, review_rate=0.3, out_dir=lake))
    return make_paths(base, lake)


@pytest.fixture()
def warehouse_copy(core_warehouse, tmp_path) -> Paths:
    """Return Paths of a copy of core_warehouse. The tests can change the copy."""
    base = tmp_path / "copy"
    copy_db(core_warehouse.db_path, base / "wh")
    return make_paths(base, core_warehouse.lake_dir)
