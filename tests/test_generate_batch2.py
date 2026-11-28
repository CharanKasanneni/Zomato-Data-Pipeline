"""Tests for the second batch and the restaurant mutation."""
import pandas as pd
import pytest

from datagen.generate import (
    GenConfig,
    Batch2Result,
    generate,
    generate_batch2,
    main,
    mutate_restaurants,
)


@pytest.fixture()
def lake(tmp_path):
    generate(GenConfig(orders=400, seed=9, review_rate=0.3, out_dir=tmp_path))
    return tmp_path


def _read(out, table):
    files = sorted((out / table).glob("*.csv"))
    return pd.concat(
        [pd.read_csv(f, encoding="utf-8", dtype=str, keep_default_na=False) for f in files],
        ignore_index=True,
    )


def test_batch2_ids_continue(lake):
    before_o = _read(lake, "orders")
    before_i = _read(lake, "order_items")
    before_r = _read(lake, "reviews")
    res = generate_batch2(lake, n_new=30, n_status_changes=5, seed=1)
    assert isinstance(res, Batch2Result)
    assert res.new_order_ids == list(
        range(int(before_o["order_id"].astype(int).max()) + 1,
              int(before_o["order_id"].astype(int).max()) + 31)
    )
    items2 = pd.read_csv(lake / "order_items" / "order_items_batch2.csv", dtype=str, encoding="utf-8")
    assert int(items2["order_item_id"].astype(int).min()) == int(before_i["order_item_id"].astype(int).max()) + 1
    assert set(items2["order_id"].astype(int)) == set(res.new_order_ids)
    rev2 = pd.read_csv(lake / "reviews" / "reviews_batch2.csv", dtype=str, encoding="utf-8")
    assert int(rev2["review_id"].astype(int).min()) == int(before_r["review_id"].astype(int).max()) + 1


def test_batch2_new_orders_after_existing_max(lake):
    max_ts = _read(lake, "orders")["order_ts"].max()
    res = generate_batch2(lake, n_new=30, n_status_changes=5, seed=1)
    o2 = pd.read_csv(lake / "orders" / "orders_batch2.csv", dtype=str, encoding="utf-8", keep_default_na=False)
    new = o2[o2["order_id"].astype(int).isin(res.new_order_ids)]
    assert len(new) == 30
    assert (new["order_ts"] > max_ts).all()


def test_batch2_status_changes_are_cancelled_with_later_updated_at(lake):
    before = _read(lake, "orders").set_index("order_id")
    max_upd = before["updated_at"].max()
    res = generate_batch2(lake, n_new=30, n_status_changes=5, seed=1)
    assert len(res.changed_order_ids) == 5
    o2 = pd.read_csv(lake / "orders" / "orders_batch2.csv", dtype=str, encoding="utf-8", keep_default_na=False)
    ch = o2[o2["order_id"].astype(int).isin(res.changed_order_ids)].set_index("order_id")
    assert len(ch) == 5
    assert (ch["status"] == "cancelled").all()
    assert (ch["delivery_minutes"] == "").all()
    expected = (pd.Timestamp(max_upd) + pd.Timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    assert (ch["updated_at"] == expected).all()
    for oid in ch.index:
        assert before.loc[oid, "status"] == "delivered"
        assert ch.loc[oid, "order_amount"] == before.loc[oid, "order_amount"]


def test_batch2_amounts_still_reconcile(lake):
    generate_batch2(lake, n_new=40, n_status_changes=5, seed=2)
    orders = _read(lake, "orders").drop_duplicates("order_id", keep="last")
    items = _read(lake, "order_items")
    s = items.assign(a=items["line_amount"].astype(float)).groupby("order_id")["a"].sum()
    amounts = orders.set_index("order_id")["order_amount"].astype(float)
    assert (amounts - s.reindex(amounts.index)).abs().max() <= 0.01
    assert not items["order_item_id"].duplicated().any()


def test_batch2_too_many_changes_raises(lake):
    with pytest.raises(ValueError):
        generate_batch2(lake, n_new=5, n_status_changes=10_000, seed=1)
    assert not (lake / "orders" / "orders_batch2.csv").exists()


def test_mutate_restaurants_changes_exactly_n(lake):
    old = _read(lake, "restaurants")
    ids = mutate_restaurants(lake, n=3, seed=5)
    new = _read(lake, "restaurants")
    assert len(ids) == 3 and len(set(ids)) == 3
    assert len(new) == len(old)
    diff_rows = (old != new).any(axis=1)
    assert diff_rows.sum() == 3
    assert set(old.loc[diff_rows, "id"].astype(int)) == set(ids)
    changed_cols = (old[diff_rows] != new[diff_rows]).any(axis=0)
    assert set(changed_cols[changed_cols].index) == {"rating", "cost"}
    dup_ids = set(old["id"][old["id"].duplicated(keep=False)].astype(int))
    assert not dup_ids & set(ids)


def test_cli_batch2_and_mutate(lake):
    rc = main(["--out", str(lake), "--batch2", "10", "--status-changes", "2",
               "--mutate-restaurants", "2", "--seed", "4"])
    assert rc == 0
    assert (lake / "orders" / "orders_batch2.csv").exists()
    assert (lake / "orders" / "orders_batch1.csv").exists()
