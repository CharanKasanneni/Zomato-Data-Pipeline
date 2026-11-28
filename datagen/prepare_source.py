"""Make four new source CSV files from the raw source files.

The new files keep the structure and the meaning of the source data.
It changes only the personal and name data:

* users.csv: new person name, new email and new password for each user.
* food.csv: new dish name for each dish. The veg or non-veg type stays the same.
* menu.csv: new restaurant ID and new price for each row.
* order_items.csv: new restaurant ID, new price and new line amount for each row.
  The line amount stays equal to the price times the quantity.

The tool changes each restaurant ID in the same way in both files.
The tool changes the price of a restaurant dish in the same way in both files.
The dish IDs, menu IDs, order IDs and quantities stay the same.
Every link between the files stays valid.

Run the tool from the zomato folder:

    python -m datagen.prepare_source --src <source dir> --dst <target dir> --seed 42
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import shutil
import time
from pathlib import Path
from typing import Iterable, Sequence

from faker import Faker

FILE_NAMES = ("users.csv", "food.csv", "menu.csv", "order_items.csv")
# New restaurant ID = (old ID * RID_MULTIPLIER + RID_OFFSET) modulo RID_MODULUS.
# The multiplier is odd and the modulus is a power of 2, so no two IDs collide.
RID_MULTIPLIER = 7919
RID_OFFSET = 100003
RID_MODULUS = 2**24
PRICE_FACTOR_MIN = 80
PRICE_FACTOR_SPAN = 46
EMAIL_DOMAINS = ("example.com", "example.net", "example.org")

# Column positions in users.csv. Column 0 is the unnamed index column.
USERS_NAME, USERS_EMAIL, USERS_PASSWORD, USERS_GENDER = 2, 3, 4, 6
# Column positions in food.csv.
FOOD_ITEM, FOOD_TYPE = 2, 3

# Column positions in menu.csv and order_items.csv.
MENU_RID, MENU_FID, MENU_PRICE = 2, 3, 5
ITEMS_RID, ITEMS_FID, ITEMS_PRICE, ITEMS_QTY, ITEMS_AMOUNT = 2, 3, 4, 5, 6

VEG = "Veg"
NONVEG = "Non-veg"


def _unique(words: str) -> tuple[str, ...]:
    """Split a text into words and remove duplicates. Keep the order."""
    return tuple(dict.fromkeys(words.split("|")))


# Word lists for dish names. A dish name is: base + style + form + portion.
VEG_BASES = _unique(
    "Paneer|Aloo|Gobi|Palak|Mushroom|Chana|Dal|Rajma|Bhindi|Baingan|Matar|Methi|"
    "Corn|Soya|Tofu|Jeera|Lauki|Karela|Tinda|Mix Veg|Kofta|Cheese|Capsicum|Onion|"
    "Tomato|Cabbage|Beetroot|Carrot|Spinach|Broccoli|Zucchini|Pumpkin|Peas|"
    "Moong|Masoor|Toor|Urad|Kala Chana|Lotus Stem|Raw Banana|Jackfruit|Sweet Potato|"
    "Baby Corn|Green Chilli|Garlic|Ginger|Coconut|Cashew|Almond|Peanut|Sprout|"
    "Millet|Quinoa|Oats|Veg Supreme|Veg Delight|Garden Fresh|Farmhouse|Corn Cheese|"
    "Mexican Bean|Falafel|Hummus|Pesto|Olive|Jalapeno|Paprika|Basil|Oregano|"
    "Mint|Lemon|Mango|Banana|Apple|Chocolate|Vanilla"
)
NONVEG_BASES = _unique(
    "Chicken|Mutton|Fish|Prawn|Egg|Keema|Lamb|Crab|Pomfret|Bombay Duck|Tuna|Salmon|"
    "Squid|Duck|Turkey|Bacon|Sausage|Pepperoni|Ham|Liver|Bhuna Chicken|Butter Chicken|"
    "Chicken Tikka|Mutton Seekh|Fish Fry|Egg Bhurji|Anda|Murgh|Gosht|Machhli|Jhinga|"
    "Boneless Chicken|Chicken Wings|Chicken Lollipop|Mutton Ribs|Basa|Rohu|Hilsa|"
    "Surmai|Bangda|Crispy Chicken|Smoked Chicken|Peri Peri Chicken|Chicken Supreme"
)
STYLES = _unique(
    "Tandoori|Masala|Butter|Kadai|Achari|Hyderabadi|Lucknowi|Punjabi|Goan|Chettinad|"
    "Malabar|Bengali|Kashmiri|Afghani|Peshawari|Mughlai|Handi|Dum|Tawa|Pepper|"
    "Garlic|Schezwan|Manchurian|Hot Garlic|Chilli|Honey Glazed|Smoky|Herb|"
    "Lemon Butter|Creamy|Spicy|Crispy|Roasted|Grilled|Stuffed|Royal|Special|"
    "Home Style|Street Style|Delhi Style|Mumbai Style|Dhaba Style|Classic|Signature"
)
VEG_FORMS = _unique(
    "Curry|Biryani|Wrap|Burger|Pizza|Roll|Bowl|Sandwich|Pulao|Fried Rice|Noodles|"
    "Momos|Tikka|Kebab|Salad|Soup|Paratha|Thali|Combo|Platter|Pasta|Tacos|"
    "Burrito|Samosa|Pakora|Cutlet|Tikki|Dosa|Uttapam|Sabzi|Gravy|Fry|Chaat|"
    "Skewers|Bites|Steak|Rice Bowl|Quesadilla|Calzone|Meal Box"
)
NONVEG_FORMS = _unique(
    "Curry|Biryani|Wrap|Burger|Pizza|Roll|Bowl|Sandwich|Pulao|Fried Rice|Noodles|"
    "Momos|Tikka|Kebab|Salad|Soup|Paratha|Thali|Combo|Platter|Pasta|Tacos|"
    "Burrito|Cutlet|Fry|Gravy|Skewers|Bites|Steak|Rice Bowl|Quesadilla|Meal Box|"
    "Sizzler|Roast|Korma|Kofta|Nuggets"
)
PORTIONS = _unique(
    "|(Half)|(Full)|[Regular]|[Large]|(2 Pcs)|(4 Pcs)|(6 Pcs)"
)


def _lists(kind: str) -> tuple[Sequence[str], Sequence[str], Sequence[str], Sequence[str]]:
    """Return the base, style, form and portion lists for one dish type."""
    if kind == NONVEG:
        return NONVEG_BASES, STYLES, NONVEG_FORMS, PORTIONS
    return VEG_BASES, STYLES, VEG_FORMS, PORTIONS


def name_space_size(kind: str) -> int:
    """Return the number of different dish names for one dish type."""
    size = 1
    for words in _lists(kind):
        size *= len(words)
    return size


class DishNamer:
    """Make new dish names from word lists.

    The same (type, old name) pair always gets the same new name.
    The new names of one type never collide with each other.
    The result does not depend on the order of the input.
    """

    def __init__(self, seed: int) -> None:
        self.seed = seed

    def _start_index(self, kind: str, old: str) -> int:
        """Return a stable start position in the name space for one old name."""
        digest = hashlib.blake2b(
            f"{self.seed}|{kind}|{old}".encode("utf-8"), digest_size=8
        ).digest()
        return int.from_bytes(digest, "big") % name_space_size(kind)

    @staticmethod
    def _compose(kind: str, index: int) -> str:
        """Build a dish name from a position in the name space."""
        bases, styles, forms, portions = _lists(kind)
        index, p = divmod(index, len(portions))
        index, f = divmod(index, len(forms))
        index, s = divmod(index, len(styles))
        b = index % len(bases)
        name = f"{bases[b]} {styles[s]} {forms[f]}"
        return f"{name} {portions[p]}" if portions[p] else name

    def build_mapping(
        self, pairs: Iterable[tuple[str, str]]
    ) -> dict[tuple[str, str], str]:
        """Return a map from (type, old name) to a new unique dish name.

        A new name never equals any old name in the input, in any letter case.
        """
        pairs = sorted(set(pairs))
        old_names = {old.lower() for _kind, old in pairs}
        mapping: dict[tuple[str, str], str] = {}
        taken: dict[str, set[int]] = {VEG: set(), NONVEG: set()}
        for kind, old in pairs:
            group = NONVEG if kind == NONVEG else VEG
            size = name_space_size(group)
            index = self._start_index(group, old)
            while True:
                name = self._compose(group, index)
                if index not in taken[group] and name.lower() not in old_names:
                    break
                index = (index + 1) % size
            taken[group].add(index)
            mapping[(kind, old)] = name
        return mapping


class PersonNamer:
    """Make new person names, emails and passwords with a seeded Faker."""

    def __init__(
        self, seed: int, old_names: set[str], old_emails: set[str] | None = None
    ) -> None:
        self.fake = Faker("en_US")
        self.fake.seed_instance(seed)
        self.old_names = old_names
        # A new email never equals an old email or another new email.
        self.emails: set[str] = set(old_emails or ())

    def first_name(self, gender: str) -> str:
        """Return a first name that fits the gender."""
        if gender == "Female":
            return self.fake.first_name_female()
        if gender == "Male":
            return self.fake.first_name_male()
        return self.fake.first_name()

    def full_name(self, gender: str) -> str:
        """Return a new full name. The name is not in the set of old names."""
        while True:
            name = f"{self.first_name(gender)} {self.fake.last_name()}"
            if name not in self.old_names:
                return name

    @staticmethod
    def _slug(text: str) -> str:
        """Return the text in lowercase with letters and digits only."""
        return re.sub(r"[^a-z0-9]", "", text.lower())

    def email(self, name: str) -> str:
        """Return a new unique lowercase email built from the name."""
        first, last = (self._slug(part) for part in (name.split()[0], name.split()[-1]))
        patterns = (
            f"{first}.{last}", f"{first}{last}", f"{first[0]}{last}",
            f"{last}.{first}", f"{first}_{last}",
        )
        local = self.fake.random_element(patterns)
        domain = self.fake.random_element(EMAIL_DOMAINS)
        candidate = f"{local}@{domain}"
        while candidate in self.emails:
            candidate = f"{local}{self.fake.random_int(1, 99999)}@{domain}"
        self.emails.add(candidate)
        return candidate

    def password(self) -> str:
        """Return a new random fake password."""
        return self.fake.password(
            length=10, special_chars=True, digits=True,
            upper_case=True, lower_case=True,
        )


def detect_line_ending(path: Path) -> str:
    """Return the line ending of a file: CRLF or LF."""
    with path.open("rb") as handle:
        head = handle.read(65536)
    return "\r\n" if b"\r\n" in head else "\n"


def _read_rows(path: Path) -> list[list[str]]:
    """Read all rows of a small CSV file."""
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


def _write_rows(path: Path, rows: list[list[str]], line_ending: str) -> None:
    """Write rows to a CSV file with the given line ending."""
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle, lineterminator=line_ending).writerows(rows)


def prepare_users(src: Path, dst: Path, seed: int) -> int:
    """Write users.csv with new name, email and password. Return the row count."""
    rows = _read_rows(src)
    body = rows[1:]
    namer = PersonNamer(
        seed, {r[USERS_NAME] for r in body}, {r[USERS_EMAIL].lower() for r in body}
    )
    old_passwords = {r[USERS_PASSWORD] for r in body}
    for row in body:
        row[USERS_NAME] = namer.full_name(row[USERS_GENDER])
        row[USERS_EMAIL] = namer.email(row[USERS_NAME])
        password = namer.password()
        while password in old_passwords:
            password = namer.password()
        row[USERS_PASSWORD] = password
    _write_rows(dst, rows, detect_line_ending(src))
    return len(body)


def prepare_food(src: Path, dst: Path, seed: int) -> int:
    """Write food.csv with new dish names. Return the row count.

    A row with an empty item keeps the empty item.
    """
    rows = _read_rows(src)
    body = rows[1:]
    mapping = DishNamer(seed).build_mapping(
        (r[FOOD_TYPE], r[FOOD_ITEM]) for r in body if r[FOOD_ITEM]
    )
    for row in body:
        if row[FOOD_ITEM]:
            row[FOOD_ITEM] = mapping[(row[FOOD_TYPE], row[FOOD_ITEM])]
    _write_rows(dst, rows, detect_line_ending(src))
    return len(body)


def new_restaurant_id(old: str) -> str:
    """Return the new restaurant ID for an old restaurant ID."""
    return str((int(old) * RID_MULTIPLIER + RID_OFFSET) % RID_MODULUS)


def price_factor(seed: int, restaurant_id: str, food_id: str) -> float:
    """Return the price factor of one restaurant dish, from 0.80 to 1.25.

    The factor depends on the old restaurant ID and the dish ID only.
    The same dish at the same restaurant gets the same factor in every file.
    """
    digest = hashlib.md5(f"{seed}:{restaurant_id}:{food_id}".encode()).digest()
    step = int.from_bytes(digest[:4], "big") % PRICE_FACTOR_SPAN
    return (PRICE_FACTOR_MIN + step) / 100


def _new_price(old: str, factor: float) -> int:
    """Return a new whole-number price. The price is never below 1."""
    return max(1, round(float(old) * factor))


def _menu_price_text(old: str, factor: float) -> str:
    """Return the new menu price text.

    A number such as 40.0 stays a number with one decimal.
    Text such as "Rs 200 FOR TWO" keeps its words. Only the digits change.
    """
    try:
        return f"{float(_new_price(old, factor)):.1f}"
    except ValueError:
        return re.sub(r"\d+", lambda m: str(_new_price(m.group(), factor)), old)


def prepare_menu(src: Path, dst: Path, seed: int) -> int:
    """Write menu.csv with new restaurant IDs and new prices. Return the row count.

    The price keeps the format of the source file, for example 40.0.
    """
    line_ending = detect_line_ending(src)
    count = 0
    with src.open(newline="", encoding="utf-8") as reader, dst.open(
        "w", newline="", encoding="utf-8"
    ) as writer:
        rows = csv.reader(reader)
        out = csv.writer(writer, lineterminator=line_ending)
        out.writerow(next(rows))
        for row in rows:
            factor = price_factor(seed, row[MENU_RID], row[MENU_FID])
            row[MENU_PRICE] = _menu_price_text(row[MENU_PRICE], factor)
            row[MENU_RID] = new_restaurant_id(row[MENU_RID])
            out.writerow(row)
            count += 1
    return count


def prepare_order_items(src: Path, dst: Path, seed: int) -> int:
    """Write order_items.csv with new restaurant IDs, prices and line amounts.

    The tool streams the file row by row. It never loads the whole file.
    """
    line_ending = detect_line_ending(src)
    count = 0
    with src.open(newline="", encoding="utf-8") as reader, dst.open(
        "w", newline="", encoding="utf-8"
    ) as writer:
        rows = csv.reader(reader)
        out = csv.writer(writer, lineterminator=line_ending)
        out.writerow(next(rows))
        for row in rows:
            factor = price_factor(seed, row[ITEMS_RID], row[ITEMS_FID])
            price = _new_price(row[ITEMS_PRICE], factor)
            row[ITEMS_PRICE] = str(price)
            row[ITEMS_AMOUNT] = str(price * int(row[ITEMS_QTY]))
            row[ITEMS_RID] = new_restaurant_id(row[ITEMS_RID])
            out.writerow(row)
            count += 1
    return count


def prepare_source(src_dir: Path, dst_dir: Path, seed: int = 42) -> dict[str, int]:
    """Make the four new source files. Return the data row count of each file."""
    src_dir, dst_dir = Path(src_dir), Path(dst_dir)
    if src_dir.resolve() == dst_dir.resolve():
        raise ValueError("The target folder must be different from the source folder.")
    for name in FILE_NAMES:
        if not (src_dir / name).is_file():
            raise FileNotFoundError(src_dir / name)
    dst_dir.mkdir(parents=True, exist_ok=True)
    return {
        "users.csv": prepare_users(src_dir / "users.csv", dst_dir / "users.csv", seed),
        "food.csv": prepare_food(src_dir / "food.csv", dst_dir / "food.csv", seed),
        "menu.csv": prepare_menu(src_dir / "menu.csv", dst_dir / "menu.csv", seed),
        "order_items.csv": prepare_order_items(
            src_dir / "order_items.csv", dst_dir / "order_items.csv", seed
        ),
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line tool."""
    parser = argparse.ArgumentParser(
        prog="python -m datagen.prepare_source",
        description="Make four new source CSV files with new names.",
    )
    parser.add_argument("--src", required=True, type=Path, help="source folder")
    parser.add_argument("--dst", required=True, type=Path, help="target folder")
    parser.add_argument("--seed", type=int, default=42, help="random seed")
    args = parser.parse_args(argv)
    started = time.time()
    counts = prepare_source(args.src, args.dst, args.seed)
    for name, count in counts.items():
        print(f"{name}: {count} rows")
    print(f"Done in {time.time() - started:.1f} seconds.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
