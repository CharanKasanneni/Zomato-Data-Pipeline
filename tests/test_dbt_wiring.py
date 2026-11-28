"""Tests for the dbt project wiring and the dbt runner."""
import pytest

from pipeline.dbt import DbtStepError, run_dbt
from tests.helpers import copy_db, make_paths, ro_query, run_dbt_cli
from warehouse.load_raw import setup_warehouse

FAILING_ARGS = ["compile", "--inline", "select * from {{ ref('nonexistent_xyz') }}"]


@pytest.fixture()
def paths(tmp_path):
    lake = tmp_path / "lake"
    lake.mkdir()
    return make_paths(tmp_path, lake)


def test_dbt_parse_succeeds(paths):
    result = run_dbt_cli(paths, "parse")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.integration
def test_dbt_debug_connects(paths):
    result = run_dbt_cli(paths, "debug")
    assert result.returncode == 0, result.stdout + result.stderr


def test_run_dbt_raises_on_failure(paths):
    with pytest.raises(DbtStepError) as info:
        run_dbt(FAILING_ARGS, paths)
    assert info.value.args_list[: len(FAILING_ARGS)] == FAILING_ARGS
    assert info.value.message


def test_cli_exit_code_nonzero_on_failure(paths):
    result = run_dbt_cli(paths, *FAILING_ARGS)
    assert result.returncode != 0


def test_copy_db_copies_data(tmp_path, paths):
    setup_warehouse(paths.db_path)
    dst = copy_db(paths.db_path, tmp_path / "copy")
    assert dst.name == "zomato.duckdb"
    copied = make_paths(tmp_path / "copy_base", paths.lake_dir)
    copied_db = copy_db(dst, copied.db_path.parent)
    rows = ro_query(
        copied,
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'raw'",
    )
    assert copied_db == copied.db_path
    assert rows[0][0] == 7
