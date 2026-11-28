"""Tests for datagen.prepare_source.

All tests use tiny CSV files in tmp_path. No test reads the large source files.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest

from datagen import prepare_source as rp

USERS_HEADER = (
    ",user_id,name,email,password,Age,Gender,Marital Status,Occupation,"
    "Monthly Income,Educational Qualifications,Family size"
)
FOOD_HEADER = ",f_id,item,veg_or_non_veg"
MENU_HEADER = ",menu_id,r_id,f_id,cuisine,price"
ITEMS_HEADER = "order_item_id,order_id,r_id,f_id,price,quantity,line_amount"


def _write(path: Path, lines: list[str], eol: str) -> None:
    """Write lines to a file with one fixed line ending."""
    path.write_bytes((eol.join(lines) + eol).encode("utf-8"))


def _rows(path: Path) -> list[list[str]]:
    """Read all CSV rows of a file as lists of strings."""
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


@pytest.fixture()
def src(tmp_path: Path) -> Path:
    """Return a source folder with four tiny CSV files."""
    folder = tmp_path / "src"
    folder.mkdir()
    _write(
        folder / "users.csv",
        [
            USERS_HEADER,
            "0,1,Alice Old,alice.old@example.com,Pw1!abcdef,20,Female,Single,Student,No Income,Graduate,4",
            "1,2,Bob Old,bob.old@example.org,Pw2!abcdef,35,Male,Married,Employee,Above 50000,Post Graduate,3",
            "2,3,Cara Old,cara@example.net,Pw3!abcdef,41,Female,Married,House wife,No Income,Graduate,5",
        ],
        "\r\n",
    )
    _write(
        folder / "food.csv",
        [
            FOOD_HEADER,
            "0,fd0,Aloo Tikki Burger,Veg",
            "1,fd1,Chicken Burger,Non-veg",
            '2,fd2,"Rice, Dal & Papad",Veg',
            "3,fd3,Aloo Tikki Burger,Veg",
            "4,fd4,Mixed Platter,Veg",
            "5,fd5,Mixed Platter,Non-veg",
            "6,fd6,,",
        ],
        "\r\n",
    )
    _write(
        folder / "menu.csv",
        [
            MENU_HEADER,
            '0,mn0,567335,fd0,"Beverages,Pizzas",40.0',
            "1,mn1,567335,fd1,Beverages,65.0",
        ],
        "\r\n",
    )
    _write(
        folder / "order_items.csv",
        [ITEMS_HEADER, "1,1,366828,fd0,223,1,223", "2,2,100236,fd1,87,2,174"],
        "\n",
    )
    return folder


@pytest.fixture()
def dst(tmp_path: Path, src: Path) -> Path:
    """Return the output folder after one run."""
    out = tmp_path / "dst"
    rp.prepare_source(src, out, seed=42)
    return out


# ---------------------------------------------------------------- word lists


def test_word_lists_have_no_duplicates() -> None:
    for words in (
        rp.VEG_BASES, rp.NONVEG_BASES, rp.STYLES, rp.VEG_FORMS,
        rp.NONVEG_FORMS, rp.PORTIONS,
    ):
        assert len(words) == len(set(words))


def test_name_space_is_large_enough_for_real_data() -> None:
    assert rp.name_space_size("Veg") >= 800_000
    assert rp.name_space_size("Non-veg") >= 400_000


# ---------------------------------------------------------------------- food


def test_food_keeps_structure_ids_and_type(src: Path, dst: Path) -> None:
    old, new = _rows(src / "food.csv"), _rows(dst / "food.csv")
    assert new[0] == old[0]
    assert len(new) == len(old)
    for o, n in zip(old[1:], new[1:]):
        assert (n[0], n[1], n[3]) == (o[0], o[1], o[3])


def test_food_items_are_new(src: Path, dst: Path) -> None:
    old, new = _rows(src / "food.csv"), _rows(dst / "food.csv")
    for o, n in zip(old[1:], new[1:]):
        if o[2]:
            assert n[2] and n[2] != o[2]


def test_food_blank_item_stays_blank(src: Path, dst: Path) -> None:
    assert _rows(dst / "food.csv")[-1] == ["6", "fd6", "", ""]


def test_food_same_old_name_gives_same_new_name(dst: Path) -> None:
    new = _rows(dst / "food.csv")
    assert new[1][2] == new[4][2]


def test_food_same_name_with_two_types_gets_type_style_names(dst: Path) -> None:
    new = _rows(dst / "food.csv")
    assert new[5][2] != new[6][2]


def test_veg_names_use_veg_words_and_nonveg_names_use_nonveg_words() -> None:
    namer = rp.DishNamer(seed=1)
    mapping = namer.build_mapping(
        [("Veg", f"v{i}") for i in range(300)]
        + [("Non-veg", f"n{i}") for i in range(300)]
    )
    for (kind, _old), new in mapping.items():
        words = set(new.replace("(", " ").replace("[", " ").split())
        if kind == "Veg":
            assert not words & {"Chicken", "Mutton", "Fish", "Prawn", "Egg", "Keema"}
            assert any(new.startswith(b + " ") for b in rp.VEG_BASES)
        else:
            assert any(new.startswith(b + " ") for b in rp.NONVEG_BASES)


def test_new_dish_names_are_unique_per_type() -> None:
    namer = rp.DishNamer(seed=3)
    pairs = [("Veg", f"dish {i}") for i in range(5000)]
    mapping = namer.build_mapping(pairs)
    assert len(set(mapping.values())) == len(pairs)


def test_new_name_never_equals_any_old_name() -> None:
    namer = rp.DishNamer(seed=2)
    first = namer.build_mapping([("Veg", "x")])[("Veg", "x")]
    # Use the first new name as an old name of another dish. It must not come back.
    mapping = namer.build_mapping([("Veg", "x"), ("Veg", first)])
    assert first not in mapping.values()


def test_mapping_does_not_depend_on_input_order() -> None:
    pairs = [("Veg", f"dish {i}") for i in range(500)]
    a = rp.DishNamer(seed=5).build_mapping(pairs)
    b = rp.DishNamer(seed=5).build_mapping(list(reversed(pairs)))
    assert a == b


def test_mapping_changes_with_seed() -> None:
    pairs = [("Veg", f"dish {i}") for i in range(200)]
    a = rp.DishNamer(seed=5).build_mapping(pairs)
    b = rp.DishNamer(seed=6).build_mapping(pairs)
    assert a != b


# --------------------------------------------------------------------- users


def test_users_keep_structure_and_attributes(src: Path, dst: Path) -> None:
    old, new = _rows(src / "users.csv"), _rows(dst / "users.csv")
    assert new[0] == old[0]
    assert len(new) == len(old)
    keep = [0, 1, 5, 6, 7, 8, 9, 10, 11]
    for o, n in zip(old[1:], new[1:]):
        assert [n[i] for i in keep] == [o[i] for i in keep]


def test_users_name_email_password_are_new(src: Path, dst: Path) -> None:
    old, new = _rows(src / "users.csv"), _rows(dst / "users.csv")
    old_names = {r[2] for r in old[1:]}
    for o, n in zip(old[1:], new[1:]):
        assert n[2] and n[2] not in old_names
        assert n[3] != o[3]
        assert n[4] and n[4] != o[4]


def test_users_emails_are_unique_lowercase_and_match_name(dst: Path) -> None:
    new = _rows(dst / "users.csv")[1:]
    emails = [r[3] for r in new]
    assert len(set(emails)) == len(emails)
    for name, email in ((r[2], r[3]) for r in new):
        assert email == email.lower()
        assert "@" in email
        local = email.split("@")[0]
        first, last = (re.sub(r"[^a-z0-9]", "", p.lower()) for p in (name.split()[0], name.split()[-1]))
        assert first in local or last in local


def test_many_users_get_unique_emails(tmp_path: Path) -> None:
    folder = tmp_path / "many"
    folder.mkdir()
    lines = [USERS_HEADER] + [
        f"{i},{i + 1},N{i},e{i}@example.com,p{i},30,Male,Single,Student,No Income,Graduate,2"
        for i in range(3000)
    ]
    _write(folder / "users.csv", lines, "\r\n")
    out = tmp_path / "many_out.csv"
    rp.prepare_users(folder / "users.csv", out, seed=9)
    emails = [r[3] for r in _rows(out)[1:]]
    assert len(set(emails)) == 3000


def test_new_emails_never_equal_old_emails(tmp_path: Path) -> None:
    namer = rp.PersonNamer(seed=1, old_names=set(), old_emails=set())
    first = namer.email("Ann Lee")
    again = rp.PersonNamer(seed=1, old_names=set(), old_emails={first})
    assert again.email("Ann Lee") != first


def test_users_name_follows_gender(tmp_path: Path) -> None:
    namer = rp.PersonNamer(seed=1, old_names=set())
    male = {namer.first_name("Male") for _ in range(200)}
    female = {namer.first_name("Female") for _ in range(200)}
    assert male.isdisjoint(female) or len(male & female) < 20


# ---------------------------------------------------------- determinism etc.


def test_same_seed_gives_identical_output(tmp_path: Path, src: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    rp.prepare_source(src, a, seed=42)
    rp.prepare_source(src, b, seed=42)
    for name in rp.FILE_NAMES:
        assert (a / name).read_bytes() == (b / name).read_bytes()


def test_different_seed_gives_different_users(tmp_path: Path, src: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    rp.prepare_source(src, a, seed=1)
    rp.prepare_source(src, b, seed=2)
    assert (a / "users.csv").read_bytes() != (b / "users.csv").read_bytes()


# ------------------------------------------------ menu and order_items content


def test_menu_has_new_restaurant_ids_and_prices(src: Path, dst: Path) -> None:
    old, new = _rows(src / "menu.csv")[1:], _rows(dst / "menu.csv")[1:]
    assert len(old) == len(new)
    for o, n in zip(old, new):
        assert n[2] == rp.new_restaurant_id(o[2]) and n[2] != o[2]
        assert (n[0], n[1], n[3], n[4]) == (o[0], o[1], o[3], o[4])
        assert re.fullmatch(r"\d+\.0", n[5])
    assert b'"Beverages,Pizzas"' in (dst / "menu.csv").read_bytes()


def test_order_items_have_new_values_and_correct_line_amount(
    src: Path, dst: Path
) -> None:
    old, new = _rows(src / "order_items.csv")[1:], _rows(dst / "order_items.csv")[1:]
    assert len(old) == len(new)
    for o, n in zip(old, new):
        assert n[2] == rp.new_restaurant_id(o[2])
        assert (n[0], n[1], n[3], n[5]) == (o[0], o[1], o[3], o[5])
        assert int(n[6]) == int(n[4]) * int(n[5])
        assert int(n[4]) >= 1


def test_same_dish_at_same_restaurant_gets_same_price_in_both_files(
    src: Path, dst: Path
) -> None:
    menu = {(r[2], r[3]): float(r[5]) for r in _rows(dst / "menu.csv")[1:]}
    items = {(r[2], r[3]): float(r[4]) for r in _rows(dst / "order_items.csv")[1:]}
    old_menu = {(r[2], r[3]): float(r[5]) for r in _rows(src / "menu.csv")[1:]}
    old_items = {(r[2], r[3]): float(r[4]) for r in _rows(src / "order_items.csv")[1:]}
    for (rid, fid), price in old_menu.items():
        key = (rp.new_restaurant_id(rid), fid)
        assert menu[key] == max(1, round(price * rp.price_factor(42, rid, fid)))
    for (rid, fid), price in old_items.items():
        key = (rp.new_restaurant_id(rid), fid)
        assert items[key] == max(1, round(price * rp.price_factor(42, rid, fid)))


def test_menu_price_text_keeps_words_and_changes_digits() -> None:
    assert rp._menu_price_text("200 FOR TWO", 1.0) == "200 FOR TWO"
    assert rp._menu_price_text("200 FOR TWO", 1.5) == "300 FOR TWO"
    assert rp._menu_price_text("40.0", 1.5) == "60.0"
    assert rp._menu_price_text("", 1.5) == ""


def test_restaurant_id_mapping_has_no_collision() -> None:
    ids = range(0, 50_000)
    assert len({rp.new_restaurant_id(str(i)) for i in ids}) == len(ids)


def test_price_factor_range_and_determinism() -> None:
    factors = {rp.price_factor(42, str(i), "fd1") for i in range(500)}
    assert all(0.80 <= f <= 1.25 for f in factors)
    assert rp.price_factor(42, "7", "fd1") == rp.price_factor(42, "7", "fd1")


def test_line_endings_are_kept(src: Path, dst: Path) -> None:
    for name in rp.FILE_NAMES:
        old = (src / name).read_bytes()
        new = (dst / name).read_bytes()
        assert new.count(b"\r\n") == old.count(b"\r\n")
        assert new.count(b"\n") == old.count(b"\n")


def test_links_stay_valid(src: Path, dst: Path) -> None:
    food_ids = {r[1] for r in _rows(dst / "food.csv")[1:]}
    menu_ids = {r[3] for r in _rows(dst / "menu.csv")[1:]}
    item_ids = {r[3] for r in _rows(dst / "order_items.csv")[1:]}
    assert menu_ids <= food_ids
    assert item_ids <= food_ids


# ------------------------------------------------------------------ CLI, safety


def test_prepare_source_returns_row_counts(tmp_path: Path, src: Path) -> None:
    counts = rp.prepare_source(src, tmp_path / "o", seed=42)
    assert counts == {"users.csv": 3, "food.csv": 7, "menu.csv": 2, "order_items.csv": 2}


def test_cli_makes_all_four_files(tmp_path: Path, src: Path) -> None:
    out = tmp_path / "cli_out"
    code = rp.main(["--src", str(src), "--dst", str(out), "--seed", "42"])
    assert code == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(rp.FILE_NAMES)


def test_refuses_to_write_into_source(src: Path) -> None:
    with pytest.raises(ValueError):
        rp.prepare_source(src, src, seed=42)


def test_missing_source_file_raises(tmp_path: Path, src: Path) -> None:
    (src / "menu.csv").unlink()
    with pytest.raises(FileNotFoundError):
        rp.prepare_source(src, tmp_path / "o", seed=42)
