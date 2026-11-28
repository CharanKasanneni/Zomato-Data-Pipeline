"""Load the lake CSV files into the raw schema of the DuckDB warehouse.

The loader does a full reload. It deletes all rows of each raw table and
inserts all rows from the CSV files of that table again.
All deletes and inserts run in one transaction.
If one step fails, the loader rolls back the transaction.
Thus the raw schema is never half loaded.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

from pipeline.settings import get_paths

SQL_DIR = Path(__file__).resolve().parent
SETUP_SQL = SQL_DIR / "01_setup.sql"
RAW_TABLES_SQL = SQL_DIR / "02_raw_tables.sql"
LOAD_SQL = SQL_DIR / "03_load_raw.sql"

RAW_TABLES: tuple[str, ...] = (
    "restaurants", "users", "food", "menu", "orders", "order_items", "reviews",
)
TABLE_MARKER = "-- table:"
LAKE_PLACEHOLDER = "{{LAKE_DIR}}"
# The loader adds these 2 columns to each raw table.
EXTRA_COLUMNS = 2


class MissingLakeDataError(Exception):
    """The lake has no CSV file for a raw table."""

    def __init__(self, table: str, path: Path) -> None:
        self.table = table
        self.path = path
        super().__init__(f"no CSV files for table {table} in {path}")


class SchemaMismatchError(Exception):
    """A CSV file has a different number of columns than the raw table."""

    def __init__(self, table: str, expected: int, got: int, path: Path | None = None) -> None:
        self.table = table
        self.expected = expected
        self.got = got
        self.path = path
        where = f" in {path}" if path is not None else ""
        super().__init__(
            f"table {table}: expected {expected} CSV columns, got {got}{where}"
        )


def _read_sql(path: Path) -> str:
    """Return the text of a SQL file."""
    return path.read_text(encoding="utf-8")


def _sql_literal(text: str) -> str:
    """Return text that is safe inside a SQL string literal."""
    return text.replace("'", "''")


def render_load_sql(lake_dir: Path) -> dict[str, str]:
    """Return the load statement of each raw table.

    The function splits 03_load_raw.sql at the table marker lines.
    It replaces the lake placeholder with the lake path.
    The lake path uses forward slashes.
    """
    lake = _sql_literal(Path(lake_dir).resolve().as_posix())
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in _read_sql(LOAD_SQL).splitlines():
        stripped = line.strip()
        if stripped.startswith(TABLE_MARKER):
            current = stripped[len(TABLE_MARKER):].strip()
            blocks[current] = []
        elif current is not None:
            blocks[current].append(line)
    missing = [t for t in RAW_TABLES if t not in blocks]
    if missing:
        raise ValueError(f"03_load_raw.sql has no block for tables: {missing}")
    return {
        table: "\n".join(blocks[table]).strip().replace(LAKE_PLACEHOLDER, lake)
        for table in RAW_TABLES
    }


def _setup(con: duckdb.DuckDBPyConnection) -> None:
    """Create the schemas and the raw tables on an open connection."""
    con.execute(_read_sql(SETUP_SQL))
    con.execute(_read_sql(RAW_TABLES_SQL))


def setup_warehouse(db_path: Path) -> None:
    """Create the warehouse schemas and the raw tables."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(db_path)) as con:
        _setup(con)


def _ddl_column_count(con: duckdb.DuckDBPyConnection, table: str) -> int:
    """Return the number of columns of a raw table."""
    return con.execute(
        "SELECT count(*) FROM information_schema.columns "
        "WHERE table_schema = 'raw' AND table_name = ?",
        [table],
    ).fetchone()[0]


def _csv_column_count(con: duckdb.DuckDBPyConnection, csv_path: Path) -> int:
    """Return the number of columns in one CSV file."""
    path = _sql_literal(csv_path.resolve().as_posix())
    rows = con.execute(
        f"DESCRIBE SELECT * FROM read_csv('{path}', header=true, "
        "all_varchar=true, quote='\"', escape='\"')"
    ).fetchall()
    return len(rows)


def _precheck(con: duckdb.DuckDBPyConnection, lake_dir: Path) -> None:
    """Check the lake before the loader changes any data.

    Each table must have at least one CSV file.
    Each CSV file must have the same number of columns as the raw table
    minus the 2 loader columns.
    """
    for table in RAW_TABLES:
        folder = Path(lake_dir) / table
        files = sorted(folder.glob("*.csv")) if folder.is_dir() else []
        if not files:
            raise MissingLakeDataError(table=table, path=folder)
        expected = _ddl_column_count(con, table) - EXTRA_COLUMNS
        for csv_path in files:
            got = _csv_column_count(con, csv_path)
            if got != expected:
                raise SchemaMismatchError(
                    table=table, expected=expected, got=got, path=csv_path
                )


def reload_raw(db_path: Path, lake_dir: Path) -> dict[str, int]:
    """Reload all raw tables from the lake. Return the row count of each table.

    The function raises MissingLakeDataError or SchemaMismatchError
    before it changes any data.
    """
    statements = render_load_sql(lake_dir)
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(db_path)) as con:
        _setup(con)
        _precheck(con, lake_dir)
        con.execute("BEGIN TRANSACTION")
        try:
            for table in RAW_TABLES:
                con.execute(f"DELETE FROM raw.{table}")
                con.execute(statements[table])
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        return {
            table: con.execute(f"SELECT count(*) FROM raw.{table}").fetchone()[0]
            for table in RAW_TABLES
        }


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface of the loader."""
    paths = get_paths()
    parser = argparse.ArgumentParser(prog="python -m warehouse.load_raw")
    parser.add_argument("--db", type=Path, default=paths.db_path)
    parser.add_argument("--lake", type=Path, default=paths.lake_dir)
    args = parser.parse_args(argv)
    try:
        counts = reload_raw(args.db, args.lake)
    except (MissingLakeDataError, SchemaMismatchError, duckdb.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for table, n in counts.items():
        print(f"{table}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
