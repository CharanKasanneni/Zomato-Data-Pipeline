"""Integration tests for the dimension models."""
import pytest

from tests.helpers import ro_query

pytestmark = pytest.mark.integration


def test_dim_date_contiguous(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT count(*), count(DISTINCT date_day), "
        "date_diff('day', min(date_day), max(date_day)) FROM marts.dim_date",
    )
    total, distinct, span = rows[0]
    assert total == distinct
    assert total == span + 1
    bounds = ro_query(
        core_warehouse,
        "SELECT (SELECT min(order_date) FROM staging.stg_orders) = "
        "(SELECT min(date_day) FROM marts.dim_date), "
        "(SELECT max(order_date) FROM staging.stg_orders) = "
        "(SELECT max(date_day) FROM marts.dim_date)",
    )
    assert bounds[0] == (True, True)


def test_dim_customer_segments_valid(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT DISTINCT age_segment FROM marts.dim_customer",
    )
    segments = {r[0] for r in rows}
    assert segments
    assert segments <= {"18-24", "25-34", "35-44", "45+", "unknown"}


def test_dim_restaurants_count_equals_stg(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT (SELECT count(*) FROM marts.dim_restaurants), "
        "(SELECT count(*) FROM staging.stg_restaurants)",
    )
    dim_count, stg_count = rows[0]
    assert dim_count > 0
    assert dim_count == stg_count
