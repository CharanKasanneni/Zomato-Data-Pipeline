"""Build lake files from the prepared source files.

The source folder holds users.csv, food.csv, menu.csv and order_items.csv.
The source has no orders, restaurants or reviews.
This module builds these three tables from the source rows.
The output has the same layout as the generator output.
The module never writes the source passwords. The password column is empty.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
from faker import Faker

from datagen.generate import (
    TABLES,
    USER_COLUMNS,
    make_restaurants,
    make_reviews,
    write_table,
)
from pipeline.settings import get_paths

READ_OPTIONS = "header=true, delim=',', quote='\"', escape='\"', all_varchar=true"


@dataclass(frozen=True)
class SourceConfig:
    """Settings for one run of the source loader."""

    src_dir: Path
    out_dir: Path
    max_orders: int | None = None
    seed: int = 42
    start_date: date = date(2024, 1, 1)
    days: int = 365
    review_rate: float = 0.03


def _csv(src_dir: Path, name: str) -> str:
    """Return a DuckDB read_csv expression for one source file."""
    path = (Path(src_dir) / f"{name}.csv").as_posix()
    return f"read_csv('{path}', {READ_OPTIONS})"


def _copy(con: duckdb.DuckDBPyConnection, query: str, out_dir: Path, table: str) -> Path:
    """Write the result of a query to out_dir/table/table.csv."""
    folder = Path(out_dir) / table
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{table}.csv"
    con.execute(f"COPY ({query}) TO '{path.as_posix()}' (HEADER, DELIMITER ',')")
    return path


def _load_items(con: duckdb.DuckDBPyConnection, cfg: SourceConfig) -> None:
    """Create the temporary table src_items from order_items.csv."""
    limit = "" if cfg.max_orders is None else f"WHERE try_cast(order_id AS BIGINT) <= {int(cfg.max_orders)}"
    con.execute(
        f"""
        CREATE TABLE src_items AS
        SELECT
            try_cast(order_item_id AS BIGINT) AS order_item_id,
            try_cast(order_id AS BIGINT) AS order_id,
            try_cast(r_id AS BIGINT) AS r_id,
            trim(f_id) AS f_id,
            try_cast(price AS DECIMAL(10, 2)) AS price,
            try_cast(quantity AS INTEGER) AS quantity,
            try_cast(line_amount AS DECIMAL(12, 2)) AS line_amount
        FROM {_csv(cfg.src_dir, 'order_items')}
        {limit}
        """
    )
    con.execute(
        "DELETE FROM src_items WHERE order_id IS NULL OR r_id IS NULL "
        "OR f_id IS NULL OR price IS NULL OR quantity IS NULL"
    )


def _build_menu(con: duckdb.DuckDBPyConnection, cfg: SourceConfig) -> None:
    """Create the temporary table out_menu with one row for each restaurant and food."""
    con.execute(
        f"""
        CREATE TABLE out_menu AS
        WITH source_menu AS (
            SELECT try_cast(r_id AS BIGINT) AS r_id, trim(f_id) AS f_id,
                   nullif(trim(cuisine), '') AS cuisine,
                   try_cast(price AS DECIMAL(10, 2)) AS price
            FROM {_csv(cfg.src_dir, 'menu')}
        ),
        item_pairs AS (
            SELECT r_id, f_id, max(price) AS price FROM src_items GROUP BY r_id, f_id
        ),
        restaurants_used AS (SELECT DISTINCT r_id FROM src_items),
        merged AS (
            SELECT p.r_id, p.f_id, m.cuisine, coalesce(m.price, p.price) AS price
            FROM item_pairs p
            LEFT JOIN (
                SELECT r_id, f_id, any_value(cuisine) AS cuisine, any_value(price) AS price
                FROM source_menu GROUP BY r_id, f_id
            ) m USING (r_id, f_id)
            UNION ALL
            SELECT m.r_id, m.f_id, m.cuisine, m.price
            FROM source_menu m
            JOIN restaurants_used u USING (r_id)
            WHERE m.price IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM item_pairs p WHERE p.r_id = m.r_id AND p.f_id = m.f_id
            )
        )
        SELECT 'mn' || row_number() OVER (ORDER BY r_id, f_id) AS menu_id,
               r_id, f_id, coalesce(cuisine, 'Unknown') AS cuisine, price
        FROM (
            SELECT r_id, f_id, any_value(cuisine) AS cuisine, any_value(price) AS price
            FROM merged GROUP BY r_id, f_id
        )
        """
    )


def _build_restaurants(con: duckdb.DuckDBPyConnection, cfg: SourceConfig):
    """Return the restaurants table. The ids come from the source rows."""
    ids = [r[0] for r in con.execute("SELECT DISTINCT r_id FROM out_menu ORDER BY r_id").fetchall()]
    rng = np.random.default_rng(cfg.seed)
    fake = Faker("en_IN")
    Faker.seed(cfg.seed)
    df = make_restaurants(len(ids), rng, fake)
    mapping = {i + 1: rid for i, rid in enumerate(ids)}
    df["id"] = df["id"].map(mapping)
    df["link"] = [f"https://www.zomato.com/restaurant/{i}" for i in df["id"]]
    df["menu"] = [f"https://www.zomato.com/restaurant/{i}/menu" for i in df["id"]]
    return df


def build_lake(cfg: SourceConfig) -> dict[str, int]:
    """Write the seven lake tables to cfg.out_dir. Return the row count of each table."""
    out = Path(cfg.out_dir)
    con = duckdb.connect()
    con.execute("PRAGMA threads=4")
    _load_items(con, cfg)
    _build_menu(con, cfg)

    counts: dict[str, int] = {}

    # Users. The password column stays empty.
    columns = ", ".join(
        "'' AS password" if c == "password" else f'trim("{c}") AS "{c}"'
        for c in USER_COLUMNS
    )
    _copy(con, f"SELECT {columns} FROM {_csv(cfg.src_dir, 'users')}", out, "users")

    # Food.
    _copy(
        con,
        "SELECT trim(f_id) AS f_id, trim(item) AS item, trim(veg_or_non_veg) AS veg_or_non_veg "
        f"FROM {_csv(cfg.src_dir, 'food')} WHERE nullif(trim(f_id), '') IS NOT NULL",
        out,
        "food",
    )
    _copy(con, "SELECT menu_id, r_id, f_id, cuisine, price FROM out_menu", out, "menu")

    # Restaurants.
    restaurants = _build_restaurants(con, cfg)
    write_table(restaurants, out, "restaurants")

    # Orders. Each order takes its amount and restaurant from its items.
    n_users = con.execute(
        f"SELECT count(*) FROM {_csv(cfg.src_dir, 'users')}"
    ).fetchone()[0]
    n_orders = con.execute("SELECT max(order_id) FROM src_items").fetchone()[0]
    seconds = int(cfg.days) * 86400
    start = cfg.start_date.isoformat()
    seed = int(cfg.seed)
    con.execute(
        f"""
        CREATE TABLE out_orders AS
        WITH totals AS (
            SELECT order_id, min(r_id) AS r_id, sum(line_amount) AS order_amount
            FROM src_items GROUP BY order_id
        ),
        keyed AS (
            SELECT *, hash(order_id + {seed}) AS h FROM totals
        )
        SELECT
            order_id,
            1 + (h % {int(n_users)}) AS user_id,
            r_id,
            strftime(
                timestamp '{start} 00:00:00'
                + to_seconds(CAST(floor((order_id - 1) * {seconds}.0 / {int(n_orders)}) AS BIGINT)),
                '%Y-%m-%d %H:%M:%S'
            ) AS order_ts,
            CASE WHEN (h // 7) % 100 < 12 THEN 'cancelled' ELSE 'delivered' END AS status,
            (['UPI', 'Card', 'Cash', 'Wallet'])[CAST(1 + ((h // 11) % 4) AS BIGINT)] AS payment_method,
            CASE WHEN (h // 7) % 100 < 12 THEN NULL ELSE 15 + ((h // 13) % 46) END AS delivery_minutes,
            CAST(order_amount AS DECIMAL(12, 2)) AS order_amount,
            'INR' AS currency
        FROM keyed
        """
    )
    con.execute("ALTER TABLE out_orders ADD COLUMN updated_at VARCHAR")
    con.execute("UPDATE out_orders SET updated_at = order_ts")
    _copy(
        con,
        "SELECT order_id, user_id, r_id, order_ts, status, payment_method, delivery_minutes, "
        "order_amount, currency, updated_at FROM out_orders ORDER BY order_id",
        out,
        "orders",
    )

    # Order items. The menu id comes from the restaurant and the food.
    _copy(
        con,
        """
        SELECT i.order_item_id, i.order_id, m.menu_id, i.f_id, i.quantity,
               i.price AS unit_price, i.line_amount
        FROM src_items i
        JOIN out_menu m ON m.r_id = i.r_id AND m.f_id = i.f_id
        ORDER BY i.order_item_id
        """,
        out,
        "order_items",
    )

    # Reviews. A random part of the delivered orders gets a review.
    rate = float(cfg.review_rate)
    sample = con.execute(
        f"""
        SELECT order_id, user_id, r_id, order_ts, status FROM out_orders
        WHERE status = 'delivered' AND (hash(order_id + {seed + 1}) % 100000) < {int(rate * 100000)}
        ORDER BY order_id
        """
    ).fetchdf()
    reviews = make_reviews(sample, 1, 1.0, np.random.default_rng(cfg.seed + 2))
    write_table(reviews, out, "reviews")

    for table in TABLES:
        files = list((out / table).glob("*.csv"))
        counts[table] = con.execute(
            f"SELECT count(*) FROM read_csv('{files[0].as_posix()}', {READ_OPTIONS})"
        ).fetchone()[0]
    con.close()
    return counts


def main() -> None:
    """Run the loader from the command line."""
    parser = argparse.ArgumentParser(description="Build lake files from the source files.")
    parser.add_argument("--src", type=Path, default=get_paths().root / "data" / "source")
    parser.add_argument("--out", type=Path, default=None, help="Lake folder. Default is the project lake folder.")
    parser.add_argument("--max-orders", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    out = args.out or get_paths().lake_dir
    counts = build_lake(
        SourceConfig(src_dir=args.src, out_dir=out, max_orders=args.max_orders, seed=args.seed)
    )
    for table, n in counts.items():
        print(f"{table}: {n}")


if __name__ == "__main__":
    main()
