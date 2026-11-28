"""Tests for the Airflow DAG file. pytest imports airflow only if it is installed."""
from __future__ import annotations

import ast

import pytest

from pipeline.settings import get_paths
from pipeline.steps import STEP_ORDER

DAG_DIR = get_paths().root / "airflow" / "dags"
DAG_FILE = DAG_DIR / "zomato_batch.py"


def test_dag_file_parses_without_airflow():
    source = DAG_FILE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert "zomato_batch" in source
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    assert "pipeline.steps" in modules
    assert not any(m.split(".")[0] in ("duckdb", "dbt") for m in modules)


def test_dag_structure():
    # The project folder "airflow/" can import as an empty namespace package.
    # Thus the test asks for airflow.models, which only real Airflow has.
    models = pytest.importorskip("airflow.models")
    DagBag = models.DagBag

    bag = DagBag(dag_folder=str(DAG_DIR), include_examples=False)
    assert bag.import_errors == {}
    dag = bag.get_dag("zomato_batch")
    assert sorted(dag.task_ids) == sorted(STEP_ORDER)
    assert dag.get_task(STEP_ORDER[0]).upstream_task_ids == set()
    for previous, current in zip(STEP_ORDER, STEP_ORDER[1:]):
        assert dag.get_task(current).upstream_task_ids == {previous}
