"""Integration tests for the business marts."""
import pytest

from tests.helpers import ro_query

pytestmark = pytest.mark.integration


def test_daily_gmv_matches_fct(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT (SELECT sum(gmv) FROM marts.mart_daily_city_revenue), "
        "(SELECT sum(order_amount) FROM marts.fct_orders "
        "WHERE order_status = 'delivered')",
    )
    mart_gmv, fct_gmv = rows[0]
    assert fct_gmv > 0
    assert abs(float(mart_gmv) - float(fct_gmv)) <= 0.01


def test_cancel_rate_bounds(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT count(*) FROM marts.mart_daily_city_revenue "
        "WHERE cancel_rate IS NULL OR cancel_rate < 0 OR cancel_rate > 1",
    )
    assert rows[0][0] == 0
    rows = ro_query(
        core_warehouse,
        "SELECT count(*) FROM marts.mart_restaurant_performance "
        "WHERE cancel_rate < 0 OR cancel_rate > 1",
    )
    assert rows[0][0] == 0


def test_sla_p90_ge_p50(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT count(*), count(*) FILTER (WHERE p90_delivery_minutes < p50_delivery_minutes) "
        "FROM marts.mart_delivery_sla",
    )
    total, bad = rows[0]
    assert total > 0
    assert bad == 0


def test_restaurant_performance_one_row_per_restaurant(core_warehouse):
    rows = ro_query(
        core_warehouse,
        "SELECT (SELECT count(*) FROM marts.mart_restaurant_performance), "
        "(SELECT count(DISTINCT restaurant_id) FROM marts.mart_restaurant_performance), "
        "(SELECT count(*) FROM marts.dim_restaurants)",
    )
    total, distinct, dim_count = rows[0]
    assert total == distinct
    assert total == dim_count
