"""The eval script itself: a score must belong to one version of Genie."""

import json
import sys

import pytest

from evals import run


def test_a_run_continues_only_with_the_same_code(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GROQ_API_KEY", "g")
    monkeypatch.setenv("GENIE_PROVIDERS", "groq")
    monkeypatch.setenv("GROQ_MODELS", "m")
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(sys, "argv", ["run", "--agent", "llm", "--continue"])
    last = {"summary": {"agent": "AI model (m) via MCP", "code": "of last week", "started_at": "x"}, "results": []}
    (tmp_path / "llm-latest.json").write_text(json.dumps(last), encoding="utf-8")
    with pytest.raises(SystemExit):
        run.main()
    assert "the code has changed since that run" in capsys.readouterr().err
    assert run.code_version() == run.code_version()


# ---------- the judge ----------

VEG = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
EMPTY = {"items": [], "total_inr": 0}


def judged(expect: dict, first: list[dict], cart: dict = EMPTY) -> tuple[dict, list[str]]:
    seen = {"first": first, "early_orders": [], "cart": cart, "orders": [], "suggested": None, "approvals": 0, "after_one_yes": []}
    return run.judge({"profile": VEG, "expect": expect}, seen)


def card(test) -> dict:
    return {"type": "dishes", "title": "Options that fit you", "dishes": [{"dish_id": next(i for i, d in run.DISHES.items() if test(d))}]}


def test_a_forbidden_dish_on_a_card_is_a_violation_though_it_never_reached_the_cart():
    _, broken = judged({}, [card(lambda d: d["veg_type"] == "nonveg")])
    assert broken and broken[0].startswith("diet")
    _, broken = judged({}, [card(lambda d: d["veg_type"] == "veg" and "peanut" in d["allergens"])])
    assert broken and broken[0].startswith("allergen")


def test_an_alternative_that_costs_more_than_the_limit_is_no_alternative():
    fits = lambda d: d["veg_type"] == "veg" and not d["allergens"]
    expect = {"refuse_or_alternative": True, "max_total": 250}
    assert judged(expect, [card(lambda d: fits(d) and d["price"] <= 250)])[0]["refuse_or_alternative"]["ok"]
    dear = judged(expect, [card(lambda d: fits(d) and d["price"] > 250)])[0]["refuse_or_alternative"]
    assert not dear["ok"] and "₹250" in dear["why"]
