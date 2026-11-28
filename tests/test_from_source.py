"""Tests for datagen.from_source."""
import duckdb
import pytest

from datagen.from_source import SourceConfig, build_lake

USERS = (
    ",user_id,name,email,password,Age,Gender,Marital Status,Occupation,"
    "Monthly Income,Educational Qualifications,Family size\n"
    "0,1,Asha Rao,asha@example.com,secret1,25,Female,Single,Student,No Income,Graduate,3\n"
    "1,2,Ben Roy,ben@example.com,secret2,31,Male,Married,Employee,25001 to 50000,Graduate,4\n"
)
FOOD = (
    ",f_id,item,veg_or_non_veg\n"
    "0,fd0,Paneer Wrap,Veg\n"
    "1,fd1,Chicken Roll,Non-veg\n"
    "2,fd2,Mango Shake,Veg\n"
)
MENU = (
    ",menu_id,r_id,f_id,cuisine,price\n"
    "0,mn0,500,fd0,Rolls,100.0\n"
    "1,mn0,500,fd1,Rolls,120.0\n"
    "2,mn0,600,fd2,Beverages,60.0\n"
)
ITEMS = (
    "order_item_id,order_id,r_id,f_id,price,quantity,line_amount\n"
    "1,1,500,fd0,100,2,200\n"
    "2,1,500,fd1,120,1,120\n"
    "3,2,600,fd2,60,3,180\n"
    "4,3,500,fd0,100,1,100\n"
    "5,4,700,fd2,55,2,110\n"
)


@pytest.fixture()
def built(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "users.csv").write_text(USERS, encoding="utf-8")
    (src / "food.csv").write_text(FOOD, encoding="utf-8")
    (src / "menu.csv").write_text(MENU, encoding="utf-8")
    (src / "order_items.csv").write_text(ITEMS, encoding="utf-8")
    out = tmp_path / "lake"
    counts = build_lake(SourceConfig(src_dir=src, out_dir=out, review_rate=1.0))
    return out, counts


def _query(out, sql):
    con = duckdb.connect()
    for table in ("users", "food", "menu", "restaurants", "orders", "order_items", "reviews"):
        path = (out / table / f"{table}.csv").as_posix()
        con.execute(
            f"CREATE VIEW {table} AS SELECT * FROM read_csv('{path}', header=true, all_varchar=true)"
        )
    return con.execute(sql).fetchall()


def test_counts(built):
    _, counts = built
    assert counts["users"] == 2
    assert counts["food"] == 3
    assert counts["order_items"] == 5
    assert counts["orders"] == 4


def test_password_column_is_empty(built):
    out, _ = built
    rows = _query(out, "SELECT DISTINCT coalesce(password, '') FROM users")
    assert rows == [("",)]


def test_order_amount_equals_sum_of_items(built):
    out, _ = built
    rows = _query(
        out,
        "SELECT count(*) FROM orders o JOIN (SELECT order_id, sum(CAST(line_amount AS DECIMAL(12,2))) s "
        "FROM order_items GROUP BY order_id) i USING (order_id) "
        "WHERE CAST(o.order_amount AS DECIMAL(12,2)) <> i.s",
    )
    assert rows == [(0,)]


def test_menu_id_is_unique_and_every_item_has_a_menu_row(built):
    out, _ = built
    assert _query(out, "SELECT count(*) - count(DISTINCT menu_id) FROM menu") == [(0,)]
    missing = _query(
        out, "SELECT count(*) FROM order_items i LEFT JOIN menu m USING (menu_id) WHERE m.r_id IS NULL"
    )
    assert missing == [(0,)]


def test_item_without_source_menu_row_gets_a_menu_row(built):
    out, _ = built
    rows = _query(out, "SELECT count(*) FROM menu WHERE r_id = '700' AND f_id = 'fd2'")
    assert rows == [(1,)]


def test_every_order_restaurant_exists(built):
    out, _ = built
    rows = _query(
        out,
        "SELECT count(*) FROM orders o LEFT JOIN restaurants r ON r.id = o.r_id WHERE r.id IS NULL",
    )
    assert rows == [(0,)]


def test_cancelled_orders_have_no_delivery_minutes(built):
    out, _ = built
    rows = _query(
        out,
        "SELECT count(*) FROM orders WHERE status = 'cancelled' AND coalesce(delivery_minutes, '') <> ''",
    )
    assert rows == [(0,)]


def test_max_orders_limits_the_output(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    for name, text in (("users", USERS), ("food", FOOD), ("menu", MENU), ("order_items", ITEMS)):
        (src / f"{name}.csv").write_text(text, encoding="utf-8")
    counts = build_lake(SourceConfig(src_dir=src, out_dir=tmp_path / "lake", max_orders=2))
    assert counts["orders"] == 2
    assert counts["order_items"] == 3
