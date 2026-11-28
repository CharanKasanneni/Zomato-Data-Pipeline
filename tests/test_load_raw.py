"""Tests for the warehouse setup and the raw loader."""
import shutil

import duckdb
import pandas as pd
import pytest

from datagen.generate import GenConfig, generate, generate_batch2
from warehouse import load_raw
from warehouse.load_raw import (
    RAW_TABLES,
    MissingLakeDataError,
    SchemaMismatchError,
    reload_raw,
    render_load_sql,
)


@pytest.fixture()
def lake_db(tmp_path):
    lake = tmp_path / "lake"
    generate(GenConfig(orders=300, seed=11, review_rate=0.3, out_dir=lake))
    db = tmp_path / "wh" / "zomato.duckdb"
    return lake, db


def _csv_rows(lake, table):
    return sum(
        len(pd.read_csv(f, encoding="utf-8", dtype=str, keep_default_na=False))
        for f in (lake / table).glob("*.csv")
    )


def _raw_counts(db):
    with duckdb.connect(str(db), read_only=True) as con:
        return {
            t: con.execute(f"SELECT count(*) FROM raw.{t}").fetchone()[0]
            for t in RAW_TABLES
        }


def test_reload_counts_match_csv(lake_db):
    lake, db = lake_db
    counts = reload_raw(db, lake)
    assert set(counts) == set(RAW_TABLES)
    for table in RAW_TABLES:
        assert counts[table] == _csv_rows(lake, table)
    assert _raw_counts(db) == counts


def test_reload_idempotent(lake_db):
    lake, db = lake_db
    first = reload_raw(db, lake)
    second = reload_raw(db, lake)
    assert first == second
    assert _raw_counts(db) == first


def test_raw_preserves_messy_strings(lake_db):
    lake, db = lake_db
    reload_raw(db, lake)
    with duckdb.connect(str(db), read_only=True) as con:
        n_dash = con.execute(
            "SELECT count(*) FROM raw.restaurants WHERE rating = '--'"
        ).fetchone()[0]
        n_rupee = con.execute(
            "SELECT count(*) FROM raw.restaurants WHERE cost LIKE '₹%'"
        ).fetchone()[0]
    assert n_dash >= 1
    assert n_rupee >= 1


def test_source_file_and_loaded_at_populated(lake_db):
    lake, db = lake_db
    reload_raw(db, lake)
    with duckdb.connect(str(db), read_only=True) as con:
        for table in RAW_TABLES:
            nulls = con.execute(
                f"SELECT count(*) FROM raw.{table} "
                "WHERE _source_file IS NULL OR _loaded_at IS NULL"
            ).fetchone()[0]
            assert nulls == 0, table
        files = {
            r[0] for r in con.execute(
                "SELECT DISTINCT _source_file FROM raw.orders"
            ).fetchall()
        }
    assert any(f.endswith("orders_batch1.csv") for f in files)


def test_reload_missing_table_raises(lake_db):
    lake, db = lake_db
    reload_raw(db, lake)
    before = _raw_counts(db)
    shutil.rmtree(lake / "reviews")
    with pytest.raises(MissingLakeDataError) as info:
        reload_raw(db, lake)
    assert info.value.table == "reviews"
    assert _raw_counts(db) == before


def test_reload_schema_mismatch_rolls_back(lake_db):
    lake, db = lake_db
    reload_raw(db, lake)
    before = _raw_counts(db)
    path = lake / "orders" / "orders_batch1.csv"
    df = pd.read_csv(path, encoding="utf-8", dtype=str, keep_default_na=False)
    df["extra"] = "x"
    df.to_csv(path, encoding="utf-8", index=False, lineterminator="\n")
    with pytest.raises(SchemaMismatchError) as info:
        reload_raw(db, lake)
    assert info.value.table == "orders"
    assert info.value.expected == 10
    assert info.value.got == 11
    assert _raw_counts(db) == before


def test_reload_includes_batch2_files(lake_db):
    lake, db = lake_db
    base = reload_raw(db, lake)["orders"]
    generate_batch2(lake, n_new=20, n_status_changes=5, seed=3)
    counts = reload_raw(db, lake)
    assert counts["orders"] == base + 20 + 5


def test_reload_insert_failure_rolls_back(lake_db, monkeypatch):
    lake, db = lake_db
    reload_raw(db, lake)
    before = _raw_counts(db)
    real = load_raw.render_load_sql

    def broken(lake_dir):
        sql = real(lake_dir)
        sql["reviews"] = "INSERT INTO raw.reviews SELECT * FROM no_such_table"
        return sql

    monkeypatch.setattr(load_raw, "render_load_sql", broken)
    with pytest.raises(duckdb.Error):
        reload_raw(db, lake)
    assert _raw_counts(db) == before


def test_render_load_sql_forward_slashes(tmp_path):
    sql = render_load_sql(tmp_path)
    assert set(sql) == set(RAW_TABLES)
    posix = tmp_path.resolve().as_posix()
    for table, text in sql.items():
        assert "{{LAKE_DIR}}" not in text
        assert "\\" not in text
        assert f"{posix}/{table}/*.csv" in text
        assert f"raw.{table}" in text
