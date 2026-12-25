import pytest

from twiggy.agent.parse import parse


@pytest.mark.parametrize("text, expected", [
    ("order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian",
     {"kind": "order", "max_total": 300, "max_eta": 30, "diet": "veg", "spice": "hot", "exclude": ["peanut"]}),
    ("something nice", {"signals": 0}),
    # quantities
    ("order 10 paneer biryanis for the office", {"quantity": 10, "cuisine": "Biryani"}),
    ("chicken biryani for two", {"quantity": 2, "terms": ["chicken", "biryani"]}),
    ("make it two", {"kind": "quantity", "quantity": 2}),
    ("can you do something spicy", {"quantity": None}),
    # allergies
    ("chinese food, I am allergic to soy", {"exclude": ["soy"]}),
    ("jain food, gluten free", {"diet": "jain", "exclude": ["gluten"]}),
    ("a vegetarian dinner without dairy under 350", {"diet": "veg", "exclude": ["dairy"], "max_total": 350, "meal": "dinner"}),
    # a yes, a no, or an edit
    ("yes", {"kind": "confirm", "with_edit": False}),
    ("haan kar do", {"kind": "confirm"}),
    ("yes but make it cheaper", {"kind": "confirm", "with_edit": True}),
    ("mat karo", {"kind": "decline"}),
    ("order from Spice House 7, whatever they recommend", {"restaurant": "Spice House 7", "recommend": True}),
    ("swap the paneer for something less spicy", {"kind": "swap", "less_spicy": True, "terms": ["paneer"]}),
    # Hinglish
    ("kuch teekha 250 tak, jaldi", {"spice": "hot", "max_total": 250, "max_eta": 35}),
    ("wahi manga de", {"kind": "usual", "hinglish": True}),
    ("do chicken biryani mangwa do", {"quantity": 2, "terms": ["chicken", "biryani"], "hinglish": True}),
    ("kitna time lagega", {"kind": "track"}),
    ("nashta, teekha nahi, bina doodh", {"meal": "breakfast", "spice": "mild", "exclude": ["dairy"]}),
    ("veg kuch 300 tak, moongfali se allergy hai bina moongfali", {"exclude": ["peanut"]}),
    ("spicy veg under 300", {"hinglish": False}),
    ("something spicy under 300 with no peanuts", {"items": []}),
    # changes and questions that name food without ordering it
    ("remove the jeera rice", {"kind": "remove"}),
    ("clear my cart", {"kind": "clear"}),
    ("what restaurants do you have", {"kind": "restaurants"}),
    ("any good chinese restaurants near me", {"kind": "restaurants", "cuisine": "Chinese"}),
    ("thanks", {"kind": "thanks"}),
    ("forget the budget", {"kind": "limits", "drops_limits": True}),
    ("also add a gulab jamun", {"kind": "order", "adds": True}),
    ("no garlic please", {"drops_limits": False}),
    # people, amounts and addresses are not quantities, and the other way round
    ("biryani for 12", {"quantity": 12}),
    ("order 60 dosas", {"too_many": 60}),
    ("in 30 minutes 300 biryani max", {"too_many": None}),
    ("500 rupees biryani", {"too_many": None}),
    ("deliver to 12 MG Road and get me a paneer roll", {"address": True, "quantity": None, "food": "paneer roll"}),
    ("my address is 5 Church Street, order a masala dosa", {"address": True, "quantity": None, "food": "masala dosa"}),
    ("bring it to flat 4, Indiranagar 5th main", {"address": True}),
    ("change it to 3 main dishes", {"address": False}),
    ("my address is correct, yes", {"address": False}),
    ("get 500 ml lassi", {"too_many": None}),
    # only an allergy, and foods no restaurant lists
    ("I'm allergic to fish", {"only_allergy": True, "other_allergies": ["fish"]}),
    ("I am allergic to sesame, order a dosa", {"only_allergy": False, "other_allergies": ["sesame"]}),
    ("cancel the dosa", {"kind": "remove"}),
    ("something not spicy", {"spice": "mild"}),
])
def test_reads(text, expected):
    got = parse(text)
    assert {k: getattr(got, k) for k in expected} == expected


@pytest.mark.parametrize(("text", "kind", "quantity"), [
    ("order 10 of those", "quantity", 10), ("three of them please", "quantity", 3), ("10 of those chocolate brownies", "order", 10), ("one of those days", "order", None),
])
def test_an_amount_of_those_is_about_the_cart(text, kind, quantity):
    got = parse(text)
    assert (got.kind, got.quantity) == (kind, quantity)


def test_named_dishes_keep_their_own_quantities():
    p = parse("order Kadai Paneer with two Nan")
    assert [(i.name, i.words, i.quantity) for i in p.items] == [("kadai paneer", "order kadai paneer", None), (None, "nan", 2)]
    assert p.quantity is None
    p = parse("2 panner butter masala and a jeera rice")
    assert [(i.name, i.quantity) for i in p.items] == [("paneer butter masala", 2), ("jeera rice", 1)]
