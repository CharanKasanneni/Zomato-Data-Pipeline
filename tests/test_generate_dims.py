"""Tests for the dimension generator."""
import numpy as np
import pandas as pd
from faker import Faker

from datagen.generate import (
    dim_sizes,
    make_food,
    make_menu,
    make_restaurants,
    make_users,
    write_table,
)


def _gen(seed=1, n=500):
    rng = np.random.default_rng(seed)
    fake = Faker("en_IN")
    Faker.seed(seed)
    return rng, fake, n


def test_dim_sizes_default():
    s = dim_sizes(100_000)
    assert (s["restaurants"], s["users"], s["food"]) == (2000, 10000, 1000)


def test_dim_sizes_minimums():
    s = dim_sizes(500)
    assert (s["restaurants"], s["users"], s["food"]) == (20, 50, 30)


def test_restaurants_have_messy_values():
    rng, fake, n = _gen(1, 500)
    df = make_restaurants(n, rng, fake)
    assert (df["rating"] == "--").any()
    assert df["cost"].str.contains("₹").any()
    assert df["id"].duplicated().any()


def test_users_header_exact():
    rng, fake, _ = _gen()
    df = make_users(60, rng, fake)
    assert list(df.columns) == [
        "user_id", "name", "email", "password", "Age", "Gender",
        "Marital Status", "Occupation", "Monthly Income",
        "Educational Qualifications", "Family size",
    ]
    assert df["Age"].astype(int).between(18, 60).all()


def test_menu_refs_valid():
    rng, fake, _ = _gen()
    rest = make_restaurants(30, rng, fake)
    food = make_food(40, rng, fake)
    menu = make_menu(rest["id"].unique(), food["f_id"].tolist(), rng)
    assert menu["r_id"].isin(rest["id"]).all()
    assert menu["f_id"].isin(food["f_id"]).all()
    assert menu["menu_id"].is_unique
    counts = menu.groupby("r_id").size()
    assert counts.between(5, 20).all()
    assert menu["price"].astype(float).between(50, 600).all()


def test_rupee_roundtrip_utf8(tmp_path):
    df = pd.DataFrame({"id": ["1"], "cost": ["₹ 1,200"]})
    path = write_table(df, tmp_path, "restaurants")
    back = pd.read_csv(path, encoding="utf-8", dtype=str)
    assert back["cost"].iloc[0] == "₹ 1,200"


def test_deterministic_seed():
    a = make_restaurants(100, *_gen(3, 100)[:2])
    b = make_restaurants(100, *_gen(3, 100)[:2])
    pd.testing.assert_frame_equal(a, b)
    ua = make_users(60, *_gen(3)[:2])
    ub = make_users(60, *_gen(3)[:2])
    pd.testing.assert_frame_equal(ua, ub)
