"""Tests for pipeline.settings."""
from pipeline.settings import dbt_env, get_paths


def test_defaults_under_root():
    p = get_paths({})
    assert p.db_path.name == "zomato.duckdb"
    assert p.dbt_dir.name == "zomato_dbt"
    assert p.lake_dir.parts[-3:] == ("data", "lake", "raw")


def test_env_overrides(tmp_path):
    db = tmp_path / "x" / "zomato.duckdb"
    lake = tmp_path / "lake"
    p = get_paths({"ZOMATO_DUCKDB_PATH": str(db), "ZOMATO_LAKE_DIR": str(lake)})
    assert p.db_path == db.resolve()
    assert p.lake_dir == lake.resolve()


def test_paths_absolute():
    p = get_paths({})
    for path in (p.root, p.lake_dir, p.db_path, p.dbt_dir):
        assert path.is_absolute()


def test_dbt_env_sets_utf8_and_db():
    p = get_paths({})
    env = dbt_env(p)
    assert env["ZOMATO_DUCKDB_PATH"] == str(p.db_path)
    assert env["PYTHONIOENCODING"] == "utf-8"
    assert env["PYTHONUTF8"] == "1"
