"""Integration tests for the incremental fact models and the reconciliation test."""
import duckdb
import pytest

from datagen.generate import generate_batch2
from tests.helpers import ro_query, run_dbt_cli
from warehouse.load_raw import reload_raw

pytestmark = pytest.mark.integration


def _build_core(paths, *extra: str) -> str:
    """Reload raw, run dbt build without the AI models and return stdout."""
    reload_raw(paths.db_path, paths.lake_dir)
    result = run_dbt_cli(paths, "build", "--exclude", "tag:ai", *extra)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def _loaded_at_by_order(paths) -> dict[int, str]:
    rows = ro_query(
        paths,
        "SELECT order_id, cast(etl_loaded_at AS varchar) FROM marts.fct_orders",
    )
    return dict(rows)


def _order_snapshot(paths) -> set[tuple]:
    rows = ro_query(
        paths,
        "SELECT order_id, order_status, cast(order_amount AS varchar) "
        "FROM marts.fct_orders",
    )
    return set(rows)


def test_facts_build_and_reconcile(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT (SELECT count(*) FROM marts.fct_orders), "
        "(SELECT count(DISTINCT order_id) FROM staging.stg_orders), "
        "(SELECT count(*) FROM marts.fact_order_items), "
        "(SELECT count(DISTINCT order_item_id) FROM staging.stg_order_items)",
    )
    fct, stg, fct_items, stg_items = rows[0]
    assert fct > 0
    assert fct == stg
    assert fct_items == stg_items
    mismatches = ro_query(
        core_warehouse,
        "SELECT count(*) FROM marts.fct_orders f "
        "JOIN (SELECT order_id, sum(line_amount) AS s FROM marts.fact_order_items "
        "GROUP BY order_id) i USING (order_id) "
        "WHERE abs(f.order_amount - i.s) > 0.01",
    )
    assert mismatches[0][0] == 0


def test_fct_orders_incremental_merges_updates(fresh_paths):
    paths = fresh_paths
    _build_core(paths)
    count_before = ro_query(paths, "SELECT count(*) FROM marts.fct_orders")[0][0]
    old_max = ro_query(paths, "SELECT max(updated_at) FROM marts.fct_orders")[0][0]
    loaded_before = _loaded_at_by_order(paths)
    old_rows = ro_query(paths, "SELECT order_id, updated_at FROM marts.fct_orders")

    batch = generate_batch2(paths.lake_dir, n_new=50, n_status_changes=10, seed=3)
    _build_core(paths)

    total, distinct = ro_query(
        paths, "SELECT count(*), count(DISTINCT order_id) FROM marts.fct_orders"
    )[0]
    assert total == count_before + 50
    assert distinct == total

    changed = ",".join(str(i) for i in batch.changed_order_ids)
    statuses = ro_query(
        paths,
        f"SELECT DISTINCT order_status FROM marts.fct_orders WHERE order_id IN ({changed})",
    )
    assert statuses == [("cancelled",)]

    loaded_after = _loaded_at_by_order(paths)
    touched = set(batch.new_order_ids) | set(batch.changed_order_ids)
    untouched = [oid for oid, upd in old_rows if oid not in touched and upd < old_max]
    assert untouched
    for oid in untouched:
        assert loaded_after[oid] == loaded_before[oid]
    for oid in batch.changed_order_ids:
        assert loaded_after[oid] > loaded_before[oid]
    old_loaded_max = max(loaded_before.values())
    for oid in batch.new_order_ids:
        assert loaded_after[oid] > old_loaded_max

    # The second build used the incremental merge path.
    run_sql = paths.dbt_dir / "target" / "run" / "zomato" / "models" / "marts" / "fct_orders.sql"
    assert "merge into" in run_sql.read_text(encoding="utf-8").lower()


def test_fact_order_items_rerun_no_duplicates(fresh_paths):
    paths = fresh_paths
    _build_core(paths)
    before = ro_query(paths, "SELECT count(*) FROM marts.fact_order_items")[0][0]
    _build_core(paths)
    total, distinct = ro_query(
        paths,
        "SELECT count(*), count(DISTINCT order_item_id) FROM marts.fact_order_items",
    )[0]
    assert total == before
    assert distinct == total


def test_incremental_matches_full_refresh(fresh_paths):
    paths = fresh_paths
    _build_core(paths)
    generate_batch2(paths.lake_dir, n_new=50, n_status_changes=10, seed=3)
    _build_core(paths)
    incremental = _order_snapshot(paths)

    result = run_dbt_cli(paths, "build", "--full-refresh", "--select", "fct_orders")
    assert result.returncode == 0, result.stdout + result.stderr
    assert _order_snapshot(paths) == incremental


def test_reconciliation_detects_mismatch(fresh_paths):
    paths = fresh_paths
    reload_raw(paths.db_path, paths.lake_dir)
    with duckdb.connect(str(paths.db_path)) as con:
        con.execute(
            "UPDATE raw.order_items SET line_amount = '99999.00' "
            "WHERE order_item_id = (SELECT min(order_item_id) FROM raw.order_items)"
        )
    result = run_dbt_cli(paths, "build", "--exclude", "tag:ai")
    assert result.returncode != 0
    assert "assert_order_amount_reconciles" in result.stdout
