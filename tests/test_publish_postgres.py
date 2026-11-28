"""Tests for the copy of the mart tables to Postgres.

The type tests run always. The copy test runs only when the environment variable
ZOMATO_TEST_PG_URL points to an empty test database.
"""
from __future__ import annotations

import os
from decimal import Decimal

import duckdb
import pytest

from pipeline.settings import get_paths
from pipeline.steps import run_all, step_publish_postgres
from warehouse.publish_postgres import list_tables, pg_type, publish_marts, redact_url


@pytest.mark.parametrize(
    "duckdb_type, expected",
    [
        ("BIGINT", "bigint"),
        ("INTEGER", "integer"),
        ("DOUBLE", "double precision"),
        ("DECIMAL(12,2)", "numeric(12,2)"),
        ("DECIMAL(38,2)", "numeric(38,2)"),
        ("VARCHAR", "text"),
        ("DATE", "date"),
        ("TIMESTAMP", "timestamp"),
        ("TIMESTAMP WITH TIME ZONE", "timestamptz"),
        ("BOOLEAN", "boolean"),
    ],
)
def test_pg_type(duckdb_type, expected):
    assert pg_type(duckdb_type) == expected


def test_pg_type_unknown_raises():
    with pytest.raises(ValueError, match="no Postgres type"):
        pg_type("STRUCT(a INTEGER)")


def _make_db(path):
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE SCHEMA marts")
        con.execute("CREATE TABLE marts.t_money (id BIGINT, amount DECIMAL(12,2), note VARCHAR)")
        con.execute("INSERT INTO marts.t_money VALUES (1, 10.50, 'a'), (2, NULL, NULL), (3, 0.01, 'c')")
        con.execute("CREATE TABLE marts.t_time (day DATE, created_at TIMESTAMP, ok BOOLEAN, score DOUBLE)")
        con.execute("INSERT INTO marts.t_time VALUES ('2026-01-02', '2026-01-02 03:04:05', true, 1.5)")
        con.execute("CREATE TABLE marts.t_empty (id INTEGER)")
        con.execute("CREATE SCHEMA staging")
        con.execute("CREATE TABLE staging.not_published (id INTEGER)")


def test_list_tables_returns_only_marts(tmp_path):
    db = tmp_path / "w.duckdb"
    _make_db(db)
    with duckdb.connect(str(db), read_only=True) as con:
        assert list_tables(con) == ["t_empty", "t_money", "t_time"]


PG_URL = os.environ.get("ZOMATO_TEST_PG_URL")


@pytest.mark.skipif(not PG_URL, reason="ZOMATO_TEST_PG_URL is not set")
def test_publish_marts_copies_rows_and_replaces_tables(tmp_path):
    import psycopg

    db = tmp_path / "w.duckdb"
    _make_db(db)
    counts = publish_marts(db, PG_URL, batch_rows=2)
    assert counts == {"t_empty": 0, "t_money": 3, "t_time": 1}
    with psycopg.connect(PG_URL) as pg:
        rows = pg.execute("SELECT id, amount, note FROM marts.t_money ORDER BY id").fetchall()
        assert rows == [(1, Decimal("10.50"), "a"), (2, None, None), (3, Decimal("0.01"), "c")]
        names = {r[0] for r in pg.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'marts'"
        ).fetchall()}
        assert "not_published" not in names
    # A second run replaces the tables and does not duplicate the rows.
    assert publish_marts(db, PG_URL) == counts
    with psycopg.connect(PG_URL) as pg:
        assert pg.execute("SELECT count(*) FROM marts.t_money").fetchone()[0] == 3


@pytest.fixture
def clean_pg():
    """Drop the schemas of the copy before and after a test that uses Postgres."""
    import psycopg

    def drop():
        with psycopg.connect(PG_URL) as pg:
            pg.execute("DROP SCHEMA IF EXISTS marts CASCADE")
            pg.execute("DROP SCHEMA IF EXISTS marts_new CASCADE")

    drop()
    yield
    drop()


@pytest.mark.skipif(not PG_URL, reason="ZOMATO_TEST_PG_URL is not set")
def test_failed_publish_keeps_old_tables(tmp_path, clean_pg):
    import psycopg

    db = tmp_path / "w.duckdb"
    _make_db(db)
    publish_marts(db, PG_URL)
    with duckdb.connect(str(db)) as con:
        con.execute("CREATE TABLE marts.t_bad (v STRUCT(a INTEGER))")
    with pytest.raises(ValueError, match="t_bad.v"):
        publish_marts(db, PG_URL)
    with psycopg.connect(PG_URL) as pg:
        assert pg.execute("SELECT count(*) FROM marts.t_money").fetchone()[0] == 3


@pytest.mark.skipif(not PG_URL, reason="ZOMATO_TEST_PG_URL is not set")
def test_publish_removes_dropped_tables(tmp_path, clean_pg):
    import psycopg

    db = tmp_path / "w.duckdb"
    _make_db(db)
    publish_marts(db, PG_URL)
    with duckdb.connect(str(db)) as con:
        con.execute("DROP TABLE marts.t_empty")
    publish_marts(db, PG_URL)
    with psycopg.connect(PG_URL) as pg:
        names = {r[0] for r in pg.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'marts'"
        ).fetchall()}
    assert names == {"t_money", "t_time"}


def test_redact_url_hides_password():
    text = "cannot reach postgresql://zomato:S3CRET@host:5433/db now"
    assert "S3CRET" not in redact_url(text)
    assert "zomato" in redact_url(text)


def test_bad_url_error_does_not_show_password(tmp_path):
    db = tmp_path / "w.duckdb"
    _make_db(db)
    with pytest.raises(RuntimeError) as info:
        publish_marts(db, "postgresql//zomato:S3CRET@localhost:5433/zomato")
    assert "S3CRET" not in str(info.value)
    assert "S3CRET" not in repr(info.value.__cause__)


def test_pipeline_failure_detail_hides_password():
    def boom(paths):
        raise RuntimeError("failed at postgresql://u:S3CRET@h/db")

    results = run_all(get_paths(), only=["publish_postgres"], steps={"publish_postgres": boom})
    assert "S3CRET" not in results[0].detail


def test_step_passes_paths_and_url_to_publish(monkeypatch):
    seen = {}

    def fake(db_path, url):
        seen["args"] = (db_path, url)
        return {"t": 1}

    monkeypatch.setattr("warehouse.publish_postgres.publish_marts", fake)
    paths = get_paths()
    assert step_publish_postgres(paths, env={"ZOMATO_PG_URL": "postgresql://h/db"}) == {"t": 1}
    assert seen["args"] == (paths.db_path, "postgresql://h/db")


@pytest.mark.parametrize(
    "duckdb_type, expected",
    [("HUGEINT", "numeric(39,0)"), ("TINYINT", "smallint"), ("FLOAT", "real"), ("UUID", "uuid")],
)
def test_pg_type_more_types(duckdb_type, expected):
    assert pg_type(duckdb_type) == expected
