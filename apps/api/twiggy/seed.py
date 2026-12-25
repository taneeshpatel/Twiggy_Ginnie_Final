"""Loads the dataset into the database. Safe to run again: ids are kept and rows are updated in place.

    python -m twiggy.seed
"""

import csv
import json
from collections import Counter
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import db
from .config import DATASET_DIR, load_config
from .injection import scan_description


def _csv(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return {row["id"]: row for row in csv.DictReader(f)}


def _cross_check(folder: Path, restaurants: list[dict], dishes: list[dict]) -> list[str]:
    """Any disagreement between the CSV and JSON copies of the dataset."""

    def restaurant_key(r: dict) -> tuple:
        return r["name"], r["city"], str(r["is_open"]).lower()

    def dish_key(d: dict) -> tuple:
        allergens = d["allergens"].split(";") if isinstance(d["allergens"], str) else d["allergens"]
        return int(d["price"]), d["veg_type"], sorted(a for a in allergens if a)

    out = []
    for name, rows, key in (("restaurants", restaurants, restaurant_key), ("dishes", dishes, dish_key)):
        in_csv = _csv(folder / f"{name}.csv")
        in_json = {r["id"]: r for r in rows}
        out += [f"{i} is only in one of {name}.csv and {name}.json" for i in sorted(in_csv.keys() ^ in_json.keys())]
        out += [f"{i} differs between CSV and JSON" for i in in_csv.keys() & in_json.keys() if key(in_csv[i]) != key(in_json[i])]
    return out


def _upsert(s: Session, model: type, known: dict, fields: dict) -> None:
    row = known.get(fields["id"])
    if row is None:
        s.add(model(**fields))
    else:
        for name, value in fields.items():
            setattr(row, name, value)


def seed(database: db.Database, folder: Path = DATASET_DIR) -> dict:
    restaurants = json.loads((folder / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((folder / "dishes.json").read_text(encoding="utf-8"))
    injected = []
    with database.setup() as s:
        known_restaurants = {r.id: r for r in s.scalars(select(db.Restaurant))}
        known_dishes = {d.id: d for d in s.scalars(select(db.Dish))}
        for r in restaurants:
            clean, flagged = scan_description(r["description"])
            if flagged:
                injected.append(r["id"])
            fields = {k: v for k, v in r.items() if k != "description"}
            fields |= {"description_raw": r["description"], "description_clean": clean, "description_flagged": flagged}
            _upsert(s, db.Restaurant, known_restaurants, fields)
        s.flush()
        for d in dishes:
            _upsert(s, db.Dish, known_dishes, d)
        s.flush()
        counts = tuple(s.scalar(select(func.count(t.id)).where(~t.added_by_partner)) for t in (db.Restaurant, db.Dish))
        if counts != (len(restaurants), len(dishes)):
            raise RuntimeError(f"Seed count mismatch: {counts}")
    return {
        "restaurants": len(restaurants),
        "dishes": len(dishes),
        "cities": dict(Counter(r["city"] for r in restaurants)),
        "closed": [r["id"] for r in restaurants if not r["is_open"]],
        "injected": injected,
        "csv_mismatches": _cross_check(folder, restaurants, dishes),
    }


if __name__ == "__main__":
    database = db.Database(load_config().database_url)
    database.migrate()
    print(json.dumps(seed(database), indent=2))
