"""Shared helpers for the tests.

The helpers run dbt in a subprocess. Thus the test process never holds
a read-write DuckDB connection while dbt runs.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import duckdb

from pipeline.settings import Paths, dbt_env, get_paths

DB_NAME = "zomato.duckdb"


def make_paths(base: Path, lake: Path) -> Paths:
    """Return Paths with the given lake and a DuckDB file in base/wh."""
    db = Path(base) / "wh" / DB_NAME
    db.parent.mkdir(parents=True, exist_ok=True)
    return get_paths({"ZOMATO_LAKE_DIR": str(lake), "ZOMATO_DUCKDB_PATH": str(db)})


def run_dbt_cli(paths: Paths, *args: str) -> subprocess.CompletedProcess[str]:
    """Run "python -m pipeline.dbt <args>" in a subprocess and return the result."""
    return subprocess.run(
        [sys.executable, "-m", "pipeline.dbt", *args],
        cwd=str(paths.root),
        env=dbt_env(paths),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=600,
    )


def ro_query(paths: Paths, sql: str) -> list[tuple]:
    """Run one query on a read-only connection and return all rows."""
    with duckdb.connect(str(paths.db_path), read_only=True) as con:
        return con.execute(sql).fetchall()


def copy_db(src: Path, dst_dir: Path) -> Path:
    """Copy a DuckDB file and its .wal file into dst_dir. Return the new path.

    All connections to src must be closed before the call.
    """
    src = Path(src)
    dst_dir = Path(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / DB_NAME
    shutil.copy2(src, dst)
    wal = src.with_name(src.name + ".wal")
    if wal.exists():
        shutil.copy2(wal, dst.with_name(dst.name + ".wal"))
    return dst
