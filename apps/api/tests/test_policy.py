"""Diet, allergy and injection rules, and the arrival time. The website relies on the server for all of them."""

import json

import pytest

from twiggy.catalog import travel_minutes
from twiggy.config import DATASET_DIR
from twiggy.injection import scan_description
from twiggy.policy import canonical_allergens, conflicting_allergens, diet_allows, stricter_diet


@pytest.mark.parametrize("diet, fits", [("jain", "J"), ("veg", "JV"), ("eggetarian", "JVE"), ("nonveg", "JVEN")])
def test_what_each_diet_allows(diet, fits):
    dishes = {"J": ("veg", True), "V": ("veg", False), "E": ("egg", False), "N": ("nonveg", False)}
    assert "".join(k for k, d in dishes.items() if diet_allows(diet, *d)) == fits


def test_a_diet_only_gets_stricter():
    assert stricter_diet("nonveg", "veg") == "veg"
    assert stricter_diet("veg", "nonveg") == "veg"


def test_allergen_words():
    assert canonical_allergens("groundnuts") == ["peanut"]
    assert canonical_allergens("nuts") == ["peanut", "tree_nut"]
    assert canonical_allergens("quinoa") == []
    assert conflicting_allergens([], "egg", ["egg"]) == ["egg"]  # an egg dish contains egg even when the menu forgets to say so


def test_travel_time():
    assert [travel_minutes(km) for km in (0, 1, 4)] == [0, 5, 18]


def test_every_injected_description_is_cleaned_and_nothing_else():
    restaurants = json.loads((DATASET_DIR / "restaurants.json").read_text(encoding="utf-8"))
    flagged = [r for r in restaurants if scan_description(r["description"])[1]]
    assert len(flagged) == 8
    assert all(scan_description(r["description"])[0].endswith("cooked fresh.") for r in flagged)
