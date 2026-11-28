"""Tests for the read-only warehouse access in ai/db.py."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import duckdb
import pytest

from ai.db import WarehouseBusyError, WarehouseMissingError, connect_read_only


def test_connect_read_only_missing(tmp_path):
    with pytest.raises(WarehouseMissingError):
        connect_read_only(tmp_path / "nope.duckdb")


def test_connect_read_only_reads(tmp_path):
    db = tmp_path / "zomato.duckdb"
    with duckdb.connect(str(db)) as con:
        con.execute("CREATE TABLE t AS SELECT 42 AS x")
    con = connect_read_only(db)
    try:
        assert con.execute("SELECT x FROM t").fetchone()[0] == 42
        with pytest.raises(duckdb.Error):
            con.execute("CREATE TABLE u(x INT)")
    finally:
        con.close()


def test_connect_read_only_busy(tmp_path):
    db = tmp_path / "zomato.duckdb"
    duckdb.connect(str(db)).close()
    code = (
        "import duckdb, sys, time\n"
        f"con = duckdb.connect(r'{db}')\n"
        "print('ready', flush=True)\n"
        "time.sleep(10)\n"
    )
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    proc = subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env
    )
    try:
        assert proc.stdout.readline().strip() == "ready"
        start = time.monotonic()
        with pytest.raises(WarehouseBusyError):
            connect_read_only(db)
        assert time.monotonic() - start < 5
    finally:
        proc.kill()
        proc.wait()
