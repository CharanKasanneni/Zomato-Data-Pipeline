"""Copy the mart tables from DuckDB to Postgres.

DuckDB builds the data. Postgres serves the finished tables to other tools.

The copy writes all tables into a new schema "marts_new". Readers of the schema
"marts" do not wait during this time. At the end, one short transaction step
replaces the schema "marts" with the schema "marts_new". If any step fails,
the transaction rolls back and Postgres keeps the old tables.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

import duckdb
import psycopg
from psycopg import sql

SCHEMA = "marts"
NEW_SCHEMA = "marts_new"
BATCH_ROWS = 50_000
CONNECT_TIMEOUT_SECONDS = 10
SWAP_LOCK_TIMEOUT = "30s"

_DECIMAL = re.compile(r"^DECIMAL\((\d+),\s*(\d+)\)$")
_URL_PASSWORD = re.compile(r"(://[^:/@\s]+:)[^@\s]*@")

_TYPE_MAP = {
    "BIGINT": "bigint",
    "INTEGER": "integer",
    "SMALLINT": "smallint",
    "TINYINT": "smallint",
    "HUGEINT": "numeric(39,0)",
    "UBIGINT": "numeric(20,0)",
    "UINTEGER": "bigint",
    "USMALLINT": "integer",
    "UTINYINT": "smallint",
    "DOUBLE": "double precision",
    "FLOAT": "real",
    "BOOLEAN": "boolean",
    "DATE": "date",
    "TIME": "time",
    "TIMESTAMP": "timestamp",
    "TIMESTAMP_S": "timestamp",
    "TIMESTAMP_MS": "timestamp",
    "TIMESTAMP_NS": "timestamp",
    "TIMESTAMP WITH TIME ZONE": "timestamptz",
    "INTERVAL": "interval",
    "UUID": "uuid",
    "BLOB": "bytea",
    "VARCHAR": "text",
}


def redact_url(text: str) -> str:
    """Replace the password in each connection URL of text with three stars."""
    return _URL_PASSWORD.sub(r"\1***@", text)


def pg_type(duckdb_type: str) -> str:
    """Return the Postgres type for a DuckDB type. Raise ValueError for an unknown type."""
    match = _DECIMAL.match(duckdb_type)
    if match:
        return f"numeric({match.group(1)},{match.group(2)})"
    try:
        return _TYPE_MAP[duckdb_type]
    except KeyError:
        raise ValueError(f"no Postgres type for DuckDB type: {duckdb_type}") from None


def list_tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Return the names of the base tables in the DuckDB schema marts."""
    rows = con.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = ? AND table_type = 'BASE TABLE' ORDER BY table_name",
        [SCHEMA],
    ).fetchall()
    return [name for (name,) in rows]


def _quote(name: str) -> str:
    """Return a DuckDB identifier in double quotes."""
    return '"' + name.replace('"', '""') + '"'


def _describe(con: duckdb.DuckDBPyConnection, tables: list[str]) -> dict[str, list[tuple[str, str]]]:
    """Return the columns of each table as (name, Postgres type). Raise ValueError for an unknown type."""
    plan: dict[str, list[tuple[str, str]]] = {}
    for table in tables:
        columns = []
        for row in con.execute(f"DESCRIBE {SCHEMA}.{_quote(table)}").fetchall():
            try:
                columns.append((row[0], pg_type(row[1])))
            except ValueError as exc:
                raise ValueError(f"{table}.{row[0]}: {exc}") from None
        plan[table] = columns
    return plan


def _create_statement(table: str, columns: list[tuple[str, str]]) -> sql.Composed:
    """Return the CREATE TABLE statement for one table in the new schema."""
    definitions = sql.SQL(", ").join(
        sql.SQL("{} {}").format(sql.Identifier(name), sql.SQL(kind)) for name, kind in columns
    )
    return sql.SQL("CREATE TABLE {}.{} ({})").format(
        sql.Identifier(NEW_SCHEMA), sql.Identifier(table), definitions
    )


def _connect(pg_url: str) -> psycopg.Connection:
    """Open a Postgres connection. Raise an error that does not show the password."""
    try:
        return psycopg.connect(pg_url, connect_timeout=CONNECT_TIMEOUT_SECONDS)
    except psycopg.Error as exc:
        where = "the value of ZOMATO_PG_URL is not a valid URL"
        try:
            parsed = urlparse(pg_url)
            if parsed.scheme in ("postgresql", "postgres") and parsed.hostname:
                where = f"host={parsed.hostname} port={parsed.port} database={parsed.path.lstrip('/')}"
        except ValueError:
            pass
        raise RuntimeError(f"cannot connect to Postgres ({where}): {type(exc).__name__}") from None


def publish_marts(db_path: Path, pg_url: str, batch_rows: int = BATCH_ROWS) -> dict[str, int]:
    """Copy every table of the DuckDB schema marts to Postgres. Return the row count of each table."""
    counts: dict[str, int] = {}
    with duckdb.connect(str(db_path), read_only=True) as source:
        plan = _describe(source, list_tables(source))
        with _connect(pg_url) as target:
            target.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(NEW_SCHEMA)))
            target.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(NEW_SCHEMA)))
            for table, columns in plan.items():
                target.execute(_create_statement(table, columns))
                copy_sql = sql.SQL("COPY {}.{} FROM STDIN").format(
                    sql.Identifier(NEW_SCHEMA), sql.Identifier(table)
                )
                cursor = source.execute(f"SELECT * FROM {SCHEMA}.{_quote(table)}")
                total = 0
                with target.cursor() as pg, pg.copy(copy_sql) as copy:
                    while True:
                        rows = cursor.fetchmany(batch_rows)
                        if not rows:
                            break
                        for row in rows:
                            copy.write_row(row)
                        total += len(rows)
                target.execute(
                    sql.SQL("ANALYZE {}.{}").format(sql.Identifier(NEW_SCHEMA), sql.Identifier(table))
                )
                counts[table] = total
            target.execute(sql.SQL("SET LOCAL lock_timeout = {}").format(sql.Literal(SWAP_LOCK_TIMEOUT)))
            target.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(SCHEMA)))
            target.execute(
                sql.SQL("ALTER SCHEMA {} RENAME TO {}").format(
                    sql.Identifier(NEW_SCHEMA), sql.Identifier(SCHEMA)
                )
            )
    return counts
