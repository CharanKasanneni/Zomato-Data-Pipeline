"""Tests for the fact and review generator."""
import numpy as np
import pandas as pd
import pytest

from datagen.generate import GenConfig, generate, main, review_text_for

TOPICS = {
    "food_quality": ("taste", "tasty", "delicious", "bland", "cold", "stale", "fresh", "spicy", "flavour"),
    "delivery": ("delivery", "delivered", "late", "on time", "rider", "arrived", "quick"),
    "price": ("price", "expensive", "cheap", "value", "overpriced", "worth"),
    "packaging": ("packaging", "packed", "spilled", "leaked", "container"),
    "service": ("service", "staff", "support", "refund", "rude", "polite"),
}


@pytest.fixture(scope="module")
def lake(tmp_path_factory):
    out = tmp_path_factory.mktemp("lake")
    counts = generate(GenConfig(orders=500, seed=7, review_rate=0.3, out_dir=out))
    return out, counts


def _read(out, table):
    files = sorted((out / table).glob("*.csv"))
    return pd.concat(
        [pd.read_csv(f, encoding="utf-8", dtype=str, keep_default_na=False) for f in files]
    )


def test_generate_writes_seven_tables(lake):
    out, counts = lake
    assert set(counts) == {
        "restaurants", "users", "food", "menu", "orders", "order_items", "reviews",
    }
    for table, n in counts.items():
        assert len(_read(out, table)) == n
    assert counts["orders"] == 500
    assert (out / "orders" / "orders_batch1.csv").exists()
    assert (out / "order_items" / "order_items_batch1.csv").exists()
    assert (out / "reviews" / "reviews_batch1.csv").exists()


def test_order_amount_equals_item_sum(lake):
    out, _ = lake
    orders = _read(out, "orders")
    items = _read(out, "order_items")
    s = items.assign(a=items["line_amount"].astype(float)).groupby("order_id")["a"].sum()
    merged = orders.set_index("order_id")["order_amount"].astype(float)
    assert (merged - s.reindex(merged.index)).abs().max() <= 0.01


def test_items_menu_belongs_to_order_restaurant(lake):
    out, _ = lake
    orders = _read(out, "orders")[["order_id", "r_id"]]
    items = _read(out, "order_items")
    menu = _read(out, "menu")[["menu_id", "r_id"]].rename(columns={"r_id": "menu_r"})
    m = items.merge(orders, on="order_id").merge(menu, on="menu_id")
    assert len(m) == len(items)
    assert (m["r_id"] == m["menu_r"]).all()
    q = items["quantity"].astype(int)
    assert q.between(1, 4).all()
    assert items.groupby("order_id").size().between(1, 4).all()


def test_cancelled_have_blank_delivery_minutes(lake):
    out, _ = lake
    o = _read(out, "orders")
    c = o[o["status"] == "cancelled"]
    d = o[o["status"] == "delivered"]
    assert len(c) > 0 and len(d) > 0
    assert (c["delivery_minutes"] == "").all()
    assert d["delivery_minutes"].astype(int).between(10, 90).all()
    assert (o["updated_at"] == o["order_ts"]).all()


def test_reviews_only_for_delivered(lake):
    out, _ = lake
    o = _read(out, "orders").set_index("order_id")
    r = _read(out, "reviews")
    assert len(r) >= 5
    assert (o.loc[r["order_id"], "status"] == "delivered").all()
    delta = pd.to_datetime(r["review_ts"].values) - pd.to_datetime(
        o.loc[r["order_id"], "order_ts"].values
    )
    assert (delta >= pd.Timedelta(hours=1)).all()
    assert (delta <= pd.Timedelta(hours=48)).all()


def test_review_templates_contain_topic_keyword():
    rng = np.random.default_rng(0)
    for topic, words in TOPICS.items():
        for rating in range(1, 6):
            for _ in range(10):
                text = review_text_for(rating, topic, rng).lower()
                assert any(w in text for w in words), (topic, rating, text)


def test_generate_rerun_replaces_files(tmp_path):
    cfg = GenConfig(orders=200, seed=3, review_rate=0.3, out_dir=tmp_path)
    generate(cfg)
    (tmp_path / "orders" / "stray.csv").write_text("x", encoding="utf-8")
    generate(cfg)
    for table in ("restaurants", "users", "food", "menu", "orders", "order_items", "reviews"):
        assert len(list((tmp_path / table).glob("*.csv"))) == 1


def test_cli_returns_zero(tmp_path):
    rc = main(["--orders", "200", "--seed", "5", "--out", str(tmp_path), "--review-rate", "0.2"])
    assert rc == 0
    assert (tmp_path / "orders" / "orders_batch1.csv").exists()
