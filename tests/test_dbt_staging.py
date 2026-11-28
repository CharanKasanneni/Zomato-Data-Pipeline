"""Integration tests for the staging views."""
import pytest

from tests.helpers import ro_query

pytestmark = pytest.mark.integration


def test_staging_schema_has_seven_views(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'staging' AND table_type = 'VIEW'",
    )
    assert rows[0][0] == 7


def test_no_prefixed_schemas(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT schema_name FROM information_schema.schemata "
        "WHERE schema_name LIKE 'main\\_%' ESCAPE '\\'",
    )
    assert rows == []


def test_stg_restaurants_unique_ids(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT count(*), count(DISTINCT restaurant_id) FROM staging.stg_restaurants",
    )
    total, distinct = rows[0]
    assert total > 0
    assert total == distinct


def test_stg_users_has_no_pii_columns(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'staging' AND table_name = 'stg_users'",
    )
    columns = {r[0] for r in rows}
    assert "customer_id" in columns
    assert "email" not in columns
    assert "password" not in columns
