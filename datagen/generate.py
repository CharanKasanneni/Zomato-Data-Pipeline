"""Synthetic data generator for the Zomato local pipeline.

The generator writes CSV files into the local lake folder.
The CSV layout follows the data contract in the project plan.
All CSV files use UTF-8 encoding and the line ending "\n".
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

from pipeline.settings import get_paths

CITIES = [
    "Bangalore", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Kolkata",
    "Pune", "Ahmedabad", "Jaipur", "Lucknow", "Kochi", "Chandigarh",
]
RATING_COUNTS = [
    "Too Few Ratings", "20+ ratings", "50+ ratings", "100+ ratings",
    "500+ ratings", "1K+ ratings", "5K+ ratings",
]
CUISINES = [
    "North Indian", "South Indian", "Chinese", "Italian", "Biryani",
    "Fast Food", "Desserts", "Street Food", "Continental", "Mughlai",
    "Beverages", "Healthy Food",
]
FOOD_ITEMS = [
    "Paneer Tikka", "Butter Chicken", "Masala Dosa", "Veg Biryani",
    "Chicken Biryani", "Margherita Pizza", "Pasta Alfredo", "Veg Burger",
    "Chicken Burger", "Hakka Noodles", "Manchurian", "Dal Makhani",
    "Naan", "Idli Sambar", "Gulab Jamun", "Ice Cream", "Cold Coffee",
    "Mango Lassi", "Chole Bhature", "Pav Bhaji", "Fried Rice", "Spring Roll",
    "Kebab Platter", "Fish Curry", "Egg Roll", "Veg Thali", "Brownie",
    "Samosa", "Falooda", "Momos",
]
NON_VEG_WORDS = ("Chicken", "Fish", "Egg", "Kebab")
TABLES = (
    "restaurants", "users", "food", "menu", "orders", "order_items", "reviews",
)

USER_COLUMNS = [
    "user_id", "name", "email", "password", "Age", "Gender", "Marital Status",
    "Occupation", "Monthly Income", "Educational Qualifications", "Family size",
]


@dataclass(frozen=True)
class GenConfig:
    """Settings for one generator run."""

    out_dir: Path
    orders: int = 100_000
    seed: int = 42
    start_date: date = date(2024, 1, 1)
    days: int = 365
    review_rate: float = 0.03


def dim_sizes(orders: int) -> dict[str, int]:
    """Return the number of rows for each dimension table."""
    return {
        "restaurants": max(20, orders // 50),
        "users": max(50, orders // 10),
        "food": max(30, min(1000, orders // 100)),
    }


def _messy_city(city: str, rng: np.random.Generator) -> str:
    """Return a messy variant of a city name."""
    kind = int(rng.integers(0, 4))
    if kind == 0:
        return city.lower()
    if kind == 1:
        return " " + city
    if kind == 2:
        return city + " "
    return " " + city.lower() + " "


def make_restaurants(n: int, rng: np.random.Generator, fake: Faker) -> pd.DataFrame:
    """Return the restaurants table with messy values and duplicate rows."""
    ids = np.arange(1, n + 1)
    cities = rng.choice(CITIES, size=n)
    messy_city = rng.random(n) < 0.05
    city = [
        _messy_city(c, rng) if m else str(c) for c, m in zip(cities, messy_city)
    ]
    rating = np.where(
        rng.random(n) < 0.10,
        "--",
        np.char.mod("%.1f", rng.integers(30, 50, size=n) / 10.0),
    )
    rating_count = rng.choice(RATING_COUNTS, size=n)
    cost_value = rng.integers(2, 25, size=n) * 100
    cost = np.array(
        ["₹ {:,}".format(int(v)) for v in cost_value], dtype=object
    )
    cost[rng.random(n) < 0.02] = ""
    cuisine = [
        ", ".join(rng.choice(CUISINES, size=int(rng.integers(1, 4)), replace=False))
        for _ in range(n)
    ]
    df = pd.DataFrame(
        {
            "id": ids,
            "name": [fake.company() for _ in range(n)],
            "city": city,
            "rating": rating,
            "rating_count": rating_count,
            "cost": cost,
            "cuisine": cuisine,
            "lic_no": rng.integers(10_000_000_000_000, 99_999_999_999_999, size=n),
            "link": [f"https://www.zomato.com/restaurant/{i}" for i in ids],
            "address": [fake.address().replace("\n", ", ") for _ in range(n)],
            "menu": [f"https://www.zomato.com/restaurant/{i}/menu" for i in ids],
        }
    )
    n_dup = max(1, int(round(n * 0.005)))
    dup_idx = rng.choice(n, size=n_dup, replace=False)
    return pd.concat([df, df.iloc[dup_idx]], ignore_index=True)


def make_users(n: int, rng: np.random.Generator, fake: Faker) -> pd.DataFrame:
    """Return the users table. The header has spaces, as in the contract."""
    df = pd.DataFrame(
        {
            "user_id": np.arange(1, n + 1),
            "name": [fake.name() for _ in range(n)],
            "email": [fake.email() for _ in range(n)],
            "password": [f"{int(v):x}" for v in rng.integers(1 << 40, 1 << 50, size=n)],
            "Age": rng.integers(18, 61, size=n),
            "Gender": rng.choice(["Male", "Female"], size=n),
            "Marital Status": rng.choice(
                ["Single", "Married", "Prefer not to say"], size=n
            ),
            "Occupation": rng.choice(
                ["Student", "Employee", "Self Employeed", "House wife"], size=n
            ),
            "Monthly Income": rng.choice(
                ["No Income", "Below Rs.10000", "10001 to 25000",
                 "25001 to 50000", "More than 50000"],
                size=n,
            ),
            "Educational Qualifications": rng.choice(
                ["Graduate", "Post Graduate", "Ph.D", "School", "Uneducated"],
                size=n,
            ),
            "Family size": rng.integers(1, 7, size=n),
        }
    )
    return df[USER_COLUMNS]


def make_food(n: int, rng: np.random.Generator, fake: Faker) -> pd.DataFrame:
    """Return the food table. Food ids are fd0, fd1, and so on."""
    items = []
    for i in range(n):
        base = FOOD_ITEMS[i % len(FOOD_ITEMS)]
        items.append(base if i < len(FOOD_ITEMS) else f"{base} {i // len(FOOD_ITEMS) + 1}")
    veg = ["Non-veg" if any(w in it for w in NON_VEG_WORDS) else "Veg" for it in items]
    return pd.DataFrame(
        {"f_id": [f"fd{i}" for i in range(n)], "item": items, "veg_or_non_veg": veg}
    )


def make_menu(
    restaurant_ids: np.ndarray, food_ids: list[str], rng: np.random.Generator
) -> pd.DataFrame:
    """Return the menu table with 5 to 20 items for each restaurant."""
    rows = []
    counter = 0
    for rid in restaurant_ids:
        k = int(rng.integers(5, 21))
        k = min(k, len(food_ids))
        picks = rng.choice(len(food_ids), size=k, replace=False)
        cuisine = str(rng.choice(CUISINES))
        prices = rng.integers(50, 601, size=k)
        for p, price in zip(picks, prices):
            rows.append((f"mn{counter}", int(rid), food_ids[int(p)], cuisine, int(price)))
            counter += 1
    return pd.DataFrame(rows, columns=["menu_id", "r_id", "f_id", "cuisine", "price"])


def write_table(
    df: pd.DataFrame, out_dir: Path, table: str, file_stem: str | None = None
) -> Path:
    """Write a table to out_dir/table/<file_stem or table>.csv as UTF-8."""
    folder = Path(out_dir) / table
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{file_stem or table}.csv"
    df.to_csv(path, encoding="utf-8", index=False, lineterminator="\n")
    return path


# ---------------------------------------------------------------------------
# Facts, reviews and CLI
# ---------------------------------------------------------------------------

TS_FORMAT = "%Y-%m-%d %H:%M:%S"
PAYMENT_METHODS = ["UPI", "Card", "Cash", "Wallet"]

# Relative order volume for each hour of the day (peaks at lunch and dinner).
HOUR_WEIGHTS = np.array(
    [1, 1, 1, 1, 1, 1, 2, 3, 4, 4, 5, 8, 10, 9, 6, 5, 5, 6, 9, 11, 11, 9, 5, 2],
    dtype=float,
)
# Extra delivery minutes for each hour. Peak hours are slower.
HOUR_DELAY = np.array(
    [0, 0, 0, 0, 0, 0, 1, 2, 2, 2, 3, 6, 9, 8, 4, 3, 3, 4, 8, 11, 11, 8, 4, 1],
    dtype=float,
)

# Review templates. Every template has at least one keyword of its topic.
# The keyword lists are in the topic vocabulary of the project plan.
REVIEW_TEMPLATES: dict[str, dict[str, list[str]]] = {
    "food_quality": {
        "pos": [
            "The food was delicious and fresh. Great taste.",
            "Tasty meal with lovely flavour. Everything was fresh.",
            "Delicious and spicy, just how I like it.",
        ],
        "neg": [
            "The food was bland and cold when it came.",
            "Stale taste and no flavour at all.",
            "Bland curry and cold rice. Very disappointing.",
        ],
        "mixed": [
            "The taste was okay but a little bland.",
            "Fresh ingredients but the flavour was average.",
        ],
    },
    "delivery": {
        "pos": [
            "Quick delivery and the rider was on time.",
            "The order arrived early. Very quick delivery.",
            "Delivery was fast and the rider was kind.",
        ],
        "neg": [
            "Delivery was very late and the rider did not call.",
            "The order arrived late. Terrible delivery.",
            "Rider took a long time. The order was late again.",
        ],
        "mixed": [
            "Delivery was a little late but the rider was kind.",
            "The order arrived on time but the rider was in a hurry.",
        ],
    },
    "price": {
        "pos": [
            "Good value for the price. Worth it.",
            "Cheap and good. Great value.",
            "The price is fair and the meal is worth it.",
        ],
        "neg": [
            "Way too expensive for this quantity.",
            "Overpriced and not worth the money.",
            "The price is high. Very expensive.",
        ],
        "mixed": [
            "The price is okay but not cheap.",
            "Fair price, but the value could be better.",
        ],
    },
    "packaging": {
        "pos": [
            "Neat packaging. Everything was packed well.",
            "The container was sealed and nothing spilled.",
            "Good packaging and a tight container.",
        ],
        "neg": [
            "Packaging was poor and the gravy spilled.",
            "The container leaked and the bag was wet.",
            "Badly packed. Everything leaked in the bag.",
        ],
        "mixed": [
            "Packaging was fine but the container was loose.",
            "Packed well, but a little gravy spilled.",
        ],
    },
    "service": {
        "pos": [
            "Excellent service and polite staff.",
            "The support team was helpful and gave a quick refund.",
            "Friendly staff and great service.",
        ],
        "neg": [
            "Rude staff and no support.",
            "Poor service. The refund took many days.",
            "The staff was rude and the support did not help.",
        ],
        "mixed": [
            "Service was average and the staff was okay.",
            "Support answered, but the refund was slow.",
        ],
    },
}
TOPIC_ORDER = ["food_quality", "delivery", "price", "packaging", "service"]


def review_text_for(rating: int, topic: str, rng: np.random.Generator) -> str:
    """Return review text for a rating and a topic.

    Ratings 4 and 5 give positive text. Ratings 1 and 2 give negative text.
    Rating 3 gives mixed text.
    """
    if rating >= 4:
        bucket = "pos"
    elif rating <= 2:
        bucket = "neg"
    else:
        bucket = "mixed"
    options = REVIEW_TEMPLATES[topic][bucket]
    return options[int(rng.integers(0, len(options)))]


def _fmt_money(values: np.ndarray) -> np.ndarray:
    """Format numbers as strings with 2 decimals."""
    return np.char.mod("%.2f", values)


def make_orders_and_items(
    n_orders: int,
    first_order_id: int,
    first_item_id: int,
    restaurants: pd.DataFrame,
    users: pd.DataFrame,
    menu: pd.DataFrame,
    start: datetime,
    days: int,
    rng: np.random.Generator,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the orders table and the order_items table.

    Order ids grow with the order time.
    """
    rest_ids = np.sort(restaurants["id"].astype(int).unique())
    user_ids = users["user_id"].astype(int).to_numpy()

    menu_sorted = menu.assign(_r=menu["r_id"].astype(int)).sort_values(
        ["_r", "menu_id"], kind="stable"
    )
    menu_r = menu_sorted["_r"].to_numpy()
    starts = np.searchsorted(menu_r, rest_ids, side="left")
    ends = np.searchsorted(menu_r, rest_ids, side="right")
    has_menu = ends > starts
    rest_ids, starts, ends = rest_ids[has_menu], starts[has_menu], ends[has_menu]
    menu_ids = menu_sorted["menu_id"].to_numpy()
    menu_food = menu_sorted["f_id"].to_numpy()
    menu_price = menu_sorted["price"].astype(float).to_numpy()

    # Order level values.
    r_pos = rng.integers(0, len(rest_ids), size=n_orders)
    day = rng.integers(0, days, size=n_orders)
    hour = rng.choice(24, size=n_orders, p=HOUR_WEIGHTS / HOUR_WEIGHTS.sum())
    second_in_hour = rng.integers(0, 3600, size=n_orders)
    ts = (
        pd.Timestamp(start)
        + pd.to_timedelta(day, unit="D")
        + pd.to_timedelta(hour, unit="h")
        + pd.to_timedelta(second_in_hour, unit="s")
    )
    order_idx = np.argsort(ts.to_numpy(), kind="stable")
    r_pos, hour, ts = r_pos[order_idx], hour[order_idx], ts[order_idx]
    cancelled = rng.random(n_orders) < 0.12
    delivery = np.clip(
        np.round(15 + HOUR_DELAY[hour] + rng.gamma(3.0, 6.0, size=n_orders)), 10, 90
    ).astype(int)
    order_ids = np.arange(first_order_id, first_order_id + n_orders)

    # Item level values.
    n_items = rng.integers(1, 5, size=n_orders)
    item_order_pos = np.repeat(np.arange(n_orders), n_items)
    n_total = len(item_order_pos)
    item_r_pos = r_pos[item_order_pos]
    counts = (ends - starts)[item_r_pos]
    offset = np.floor(rng.random(n_total) * counts).astype(int)
    menu_row = starts[item_r_pos] + offset
    quantity = rng.integers(1, 5, size=n_total)
    unit_price = menu_price[menu_row]
    line_amount = np.round(quantity * unit_price, 2)

    order_amount = np.round(
        np.bincount(item_order_pos, weights=line_amount, minlength=n_orders), 2
    )

    ts_str = np.asarray(ts.strftime(TS_FORMAT))
    delivery_str = np.where(cancelled, "", delivery.astype(str))
    orders = pd.DataFrame(
        {
            "order_id": order_ids,
            "user_id": user_ids[rng.integers(0, len(user_ids), size=n_orders)],
            "r_id": rest_ids[r_pos],
            "order_ts": ts_str,
            "status": np.where(cancelled, "cancelled", "delivered"),
            "payment_method": rng.choice(PAYMENT_METHODS, size=n_orders),
            "delivery_minutes": delivery_str,
            "order_amount": _fmt_money(order_amount),
            "currency": "INR",
            "updated_at": ts_str,
        }
    )
    items = pd.DataFrame(
        {
            "order_item_id": np.arange(first_item_id, first_item_id + n_total),
            "order_id": order_ids[item_order_pos],
            "menu_id": menu_ids[menu_row],
            "f_id": menu_food[menu_row],
            "quantity": quantity,
            "unit_price": _fmt_money(unit_price),
            "line_amount": _fmt_money(line_amount),
        }
    )
    return orders, items


def make_reviews(
    orders: pd.DataFrame,
    first_review_id: int,
    review_rate: float,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Return the reviews table. Only delivered orders get reviews."""
    delivered = orders[orders["status"] == "delivered"]
    n = min(len(delivered), max(5, int(round(len(delivered) * review_rate))))
    pick = np.sort(rng.choice(len(delivered), size=n, replace=False))
    chosen = delivered.iloc[pick]
    rating = rng.choice([1, 2, 3, 4, 5], size=n, p=[0.08, 0.10, 0.17, 0.30, 0.35])
    topics = rng.choice(TOPIC_ORDER, size=n)
    text = [review_text_for(int(r), str(t), rng) for r, t in zip(rating, topics)]
    delay = pd.to_timedelta(rng.integers(3600, 48 * 3600 + 1, size=n), unit="s")
    review_ts = (pd.to_datetime(chosen["order_ts"].to_numpy()) + delay).strftime(TS_FORMAT)
    return pd.DataFrame(
        {
            "review_id": np.arange(first_review_id, first_review_id + n),
            "order_id": chosen["order_id"].to_numpy(),
            "user_id": chosen["user_id"].to_numpy(),
            "r_id": chosen["r_id"].to_numpy(),
            "rating": rating,
            "review_text": text,
            "review_ts": np.asarray(review_ts),
        }
    )


def _clear_lake(out_dir: Path) -> None:
    """Delete all CSV files in the folders of the 7 tables."""
    for table in TABLES:
        folder = Path(out_dir) / table
        if folder.is_dir():
            for f in folder.glob("*.csv"):
                f.unlink()


def generate(cfg: GenConfig) -> dict[str, int]:
    """Write all 7 tables into cfg.out_dir. Return the row count of each table."""
    Faker.seed(cfg.seed)
    fake = Faker("en_IN")
    rng = np.random.default_rng(cfg.seed)
    out = Path(cfg.out_dir)
    _clear_lake(out)

    sizes = dim_sizes(cfg.orders)
    restaurants = make_restaurants(sizes["restaurants"], rng, fake)
    users = make_users(sizes["users"], rng, fake)
    food = make_food(sizes["food"], rng, fake)
    menu = make_menu(
        np.arange(1, sizes["restaurants"] + 1), food["f_id"].tolist(), rng
    )
    start = datetime.combine(cfg.start_date, datetime.min.time())
    orders, items = make_orders_and_items(
        cfg.orders, 1, 1, restaurants, users, menu, start, cfg.days, rng
    )
    reviews = make_reviews(orders, 1, cfg.review_rate, rng)

    tables = {
        "restaurants": (restaurants, None),
        "users": (users, None),
        "food": (food, None),
        "menu": (menu, None),
        "orders": (orders, "orders_batch1"),
        "order_items": (items, "order_items_batch1"),
        "reviews": (reviews, "reviews_batch1"),
    }
    counts: dict[str, int] = {}
    for table, (df, stem) in tables.items():
        write_table(df, out, table, stem)
        counts[table] = len(df)
    return counts


@dataclass(frozen=True)
class Batch2Result:
    """Ids that the second batch created or changed."""

    new_order_ids: list[int]
    changed_order_ids: list[int]


def _read_all(out_dir: Path, table: str) -> pd.DataFrame:
    """Read all CSV files of one table as strings."""
    files = sorted((Path(out_dir) / table).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"no CSV files for table {table} in {out_dir}")
    frames = [
        pd.read_csv(f, encoding="utf-8", dtype=str, keep_default_na=False)
        for f in files
    ]
    return pd.concat(frames, ignore_index=True)


def generate_batch2(
    out_dir: Path, n_new: int, n_status_changes: int, seed: int
) -> Batch2Result:
    """Write a second batch of orders into an existing lake.

    The batch has n_new new orders with items and reviews.
    The batch also has n_status_changes delivered orders that change
    to the status cancelled. Each changed order gets a later updated_at.
    """
    out = Path(out_dir)
    rng = np.random.default_rng(seed)
    restaurants = _read_all(out, "restaurants")
    users = _read_all(out, "users")
    menu = _read_all(out, "menu")
    orders = _read_all(out, "orders")
    items = _read_all(out, "order_items")
    reviews = _read_all(out, "reviews")

    # The latest version of each order decides if the order is delivered.
    latest = orders.sort_values("updated_at", kind="stable").drop_duplicates(
        "order_id", keep="last"
    )
    delivered = latest[latest["status"] == "delivered"]
    if len(delivered) < n_status_changes:
        raise ValueError(
            f"cannot change {n_status_changes} orders: "
            f"only {len(delivered)} delivered orders exist"
        )

    first_order_id = int(orders["order_id"].astype(int).max()) + 1
    first_item_id = int(items["order_item_id"].astype(int).max()) + 1
    first_review_id = int(reviews["review_id"].astype(int).max()) + 1
    max_ts = pd.Timestamp(orders["order_ts"].max())
    max_updated = pd.Timestamp(orders["updated_at"].max())

    new_orders, new_items = make_orders_and_items(
        n_new, first_order_id, first_item_id, restaurants, users, menu,
        (max_ts + pd.Timedelta(seconds=1)).to_pydatetime(), 7, rng,
    )
    new_reviews = make_reviews(new_orders, first_review_id, 0.1, rng)

    pick = rng.choice(len(delivered), size=n_status_changes, replace=False)
    changed = delivered.iloc[np.sort(pick)].copy()
    changed["status"] = "cancelled"
    changed["delivery_minutes"] = ""
    changed["updated_at"] = (max_updated + pd.Timedelta(days=1)).strftime(TS_FORMAT)

    write_table(
        pd.concat([new_orders.astype(str), changed], ignore_index=True),
        out, "orders", "orders_batch2",
    )
    write_table(new_items, out, "order_items", "order_items_batch2")
    write_table(new_reviews, out, "reviews", "reviews_batch2")
    return Batch2Result(
        new_order_ids=[int(v) for v in new_orders["order_id"]],
        changed_order_ids=[int(v) for v in changed["order_id"]],
    )


def mutate_restaurants(out_dir: Path, n: int, seed: int) -> list[int]:
    """Change the rating and the cost of n restaurants in restaurants.csv.

    The function picks n distinct restaurants that have no duplicate row
    and a cost value. The new cost is the old cost plus 100.
    """
    out = Path(out_dir)
    rng = np.random.default_rng(seed)
    df = _read_all(out, "restaurants")
    once = ~df["id"].duplicated(keep=False)
    has_cost = df["cost"].str.replace(r"[^0-9]", "", regex=True) != ""
    candidates = df.index[once & has_cost].to_numpy()
    if len(candidates) < n:
        raise ValueError(f"cannot mutate {n} restaurants: only {len(candidates)} fit")
    chosen = np.sort(rng.choice(candidates, size=n, replace=False))
    valid = [f"{v / 10:.1f}" for v in range(30, 50)]
    for idx in chosen:
        options = [v for v in valid if v != df.at[idx, "rating"]]
        df.at[idx, "rating"] = options[int(rng.integers(0, len(options)))]
        old_cost = int(df.at[idx, "cost"].replace(",", "").replace("₹", "").strip())
        df.at[idx, "cost"] = "₹ {:,}".format(old_cost + 100)
    write_table(df, out, "restaurants")
    return [int(df.at[idx, "id"]) for idx in chosen]


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface of the generator."""
    parser = argparse.ArgumentParser(prog="python -m datagen.generate")
    parser.add_argument("--orders", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--review-rate", type=float, default=0.03)
    parser.add_argument("--batch2", type=int, default=None, metavar="N_NEW",
                        help="add a second batch with N_NEW new orders")
    parser.add_argument("--status-changes", type=int, default=0, metavar="M",
                        help="change M delivered orders to cancelled in batch 2")
    parser.add_argument("--mutate-restaurants", type=int, default=None, metavar="N",
                        help="change the rating and cost of N restaurants")
    args = parser.parse_args(argv)
    out_dir = args.out if args.out is not None else get_paths().lake_dir
    if args.batch2 is not None or args.mutate_restaurants is not None:
        # These options change the existing lake. They do not regenerate it.
        if args.batch2 is not None:
            res = generate_batch2(
                Path(out_dir), args.batch2, args.status_changes, args.seed
            )
            print(f"batch2: {len(res.new_order_ids)} new orders, "
                  f"{len(res.changed_order_ids)} status changes")
        if args.mutate_restaurants is not None:
            ids = mutate_restaurants(Path(out_dir), args.mutate_restaurants, args.seed)
            print(f"mutated restaurants: {ids}")
        return 0
    cfg = GenConfig(
        out_dir=Path(out_dir),
        orders=args.orders,
        seed=args.seed,
        review_rate=args.review_rate,
    )
    counts = generate(cfg)
    for table, n in counts.items():
        print(f"{table}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
