"""Integration tests for the SCD2 restaurant snapshot."""
import pytest

from datagen.generate import mutate_restaurants
from tests.helpers import ro_query, run_dbt_cli
from warehouse.load_raw import reload_raw

pytestmark = pytest.mark.integration


def _build_core(paths) -> None:
    """Reload raw and run dbt build without the AI models."""
    reload_raw(paths.db_path, paths.lake_dir)
    result = run_dbt_cli(paths, "build", "--exclude", "tag:ai")
    assert result.returncode == 0, result.stdout + result.stderr


def test_snapshot_first_run_one_version_per_restaurant(fresh_paths):
    paths = fresh_paths
    _build_core(paths)
    rows = ro_query(
        paths,
        "SELECT (SELECT count(*) FROM snapshots.snap_restaurants), "
        "(SELECT count(*) FROM staging.stg_restaurants), "
        "(SELECT count(*) FROM snapshots.snap_restaurants WHERE dbt_valid_to IS NOT NULL)",
    )
    snap_count, stg_count, closed = rows[0]
    assert snap_count > 0
    assert snap_count == stg_count
    assert closed == 0


def test_snapshot_mutation_creates_second_version(fresh_paths):
    paths = fresh_paths
    _build_core(paths)
    changed_ids = mutate_restaurants(paths.lake_dir, n=3, seed=5)
    _build_core(paths)

    two_versions = ro_query(
        paths,
        "SELECT restaurant_id FROM snapshots.snap_restaurants "
        "GROUP BY restaurant_id HAVING count(*) = 2",
    )
    assert {r[0] for r in two_versions} == set(changed_ids)
    more = ro_query(
        paths,
        "SELECT count(*) FROM (SELECT restaurant_id FROM snapshots.snap_restaurants "
        "GROUP BY restaurant_id HAVING count(*) > 2)",
    )
    assert more[0][0] == 0

    ids = ",".join(str(i) for i in changed_ids)
    current = ro_query(
        paths,
        "SELECT restaurant_id, count(*) FROM snapshots.snap_restaurants "
        f"WHERE restaurant_id IN ({ids}) AND dbt_valid_to IS NULL "
        "GROUP BY restaurant_id",
    )
    assert dict(current) == {i: 1 for i in changed_ids}


def test_snapshot_rerun_without_change_is_noop(fresh_paths):
    paths = fresh_paths
    _build_core(paths)
    before = ro_query(paths, "SELECT count(*) FROM snapshots.snap_restaurants")[0][0]
    _build_core(paths)
    after = ro_query(paths, "SELECT count(*) FROM snapshots.snap_restaurants")[0][0]
    assert after == before


def test_snapshot_in_snapshots_schema(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'snapshots' AND table_name = 'snap_restaurants'",
    )
    assert rows[0][0] == 1
    prefixed = ro_query(
        core_warehouse,
        "SELECT count(*) FROM information_schema.schemata "
        "WHERE schema_name = 'main_snapshots'",
    )
    assert prefixed[0][0] == 0
