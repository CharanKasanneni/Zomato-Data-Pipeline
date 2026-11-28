"""Path settings for the Zomato local data project.

All code gets file paths from get_paths().
Two environment variables override the defaults:
ZOMATO_DUCKDB_PATH and ZOMATO_LAKE_DIR.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class Paths:
    """Absolute paths that the project uses."""

    root: Path
    lake_dir: Path
    db_path: Path
    dbt_dir: Path


def get_paths(env: Mapping[str, str] | None = None) -> Paths:
    """Return the project paths.

    Use the given env mapping. If env is None, use os.environ.
    """
    if env is None:
        env = os.environ
    root = Path(__file__).resolve().parents[1]
    lake = env.get("ZOMATO_LAKE_DIR")
    db = env.get("ZOMATO_DUCKDB_PATH")
    lake_dir = Path(lake) if lake else root / "data" / "lake" / "raw"
    db_path = Path(db) if db else root / "data" / "warehouse" / "zomato.duckdb"
    return Paths(
        root=root,
        lake_dir=lake_dir.resolve(),
        db_path=db_path.resolve(),
        dbt_dir=root / "zomato_dbt",
    )


def ensure_dirs(paths: Paths) -> None:
    """Create the lake folder and the folder of the DuckDB file."""
    paths.lake_dir.mkdir(parents=True, exist_ok=True)
    paths.db_path.parent.mkdir(parents=True, exist_ok=True)


def dbt_env(paths: Paths) -> dict[str, str]:
    """Return a copy of os.environ for a dbt subprocess.

    The copy sets the database path and forces UTF-8 output.
    """
    env = dict(os.environ)
    env["ZOMATO_DUCKDB_PATH"] = str(paths.db_path)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env
