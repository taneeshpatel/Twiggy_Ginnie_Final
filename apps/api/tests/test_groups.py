import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import update

from twiggy.db import Group
from twiggy.util import utcnow


@pytest.fixture(scope="module")
def menu(ctx):
    """An open Bengaluru restaurant with two plain veg dishes, a non-veg one and one with dairy."""
    for r in ctx.catalog.restaurants.values():
        dishes = ctx.catalog.by_restaurant[r.id]
        plain = [d for d in dishes if d.veg_type == "veg" and not d.allergens]
        nonveg = next((d for d in dishes if d.veg_type == "nonveg"), None)
        dairy = next((d for d in dishes if d.veg_type == "veg" and "dairy" in d.allergens), None)
        if r.city == "Bengaluru" and r.is_open and len(plain) >= 2 and nonveg and dairy:
            return {"restaurant": r, "a": plain[0].id, "b": plain[1].id, "nonveg": nonveg.id, "dairy": dairy.id}


@pytest.fixture
def share(web_user, menu):
    """A host with dish A in the cart, and the group they shared it as."""

    def make(**profile):
        host = web_user(**{"diet": "veg", **profile})
        host.call("POST", "/api/cart/items", {"dish_id": menu["a"]})
        return host, host.call("POST", "/api/groups", status=201)

    return make


def join(user, group, status=200) -> dict:
    return user.call("POST", "/api/groups/join", {"invite_token": group["invite_token"]}, status)


def set_line(user, group, dish_id, quantity, status=200) -> dict:
    return user.call("PUT", f"/api/groups/{group['group_id']}/lines/{dish_id}", {"quantity": quantity}, status)


def test_each_person_edits_only_their_own_lines_and_the_split_adds_up(ctx, share, web_user, menu):
    host, g = share()
    assert g["invite_token"].startswith("twg_inv_")
    friend = web_user(diet="nonveg")
    view = join(friend, g)
    assert not view["is_host"]
    assert (view["lines"][0]["dish_id"], view["lines"][0]["mine"]) == (menu["a"], False)

    price = lambda key: ctx.catalog.dishes[menu[key]].price
    view = set_line(friend, g, menu["b"], 2)
    assert view["total_inr"] == price("a") + 2 * price("b") == sum(x["total_inr"] for x in view["split"])
    assert len(view["split"]) == 2

    # The same dish from two people is two lines, added up in the cart.
    set_line(friend, g, menu["a"], 1)
    assert next(i for i in host.call("GET", "/api/cart")["items"] if i["dish_id"] == menu["a"])["quantity"] == 2
    set_line(friend, g, menu["a"], 0)
    left = [x for x in host.call("GET", f"/api/groups/{g['group_id']}")["lines"] if x["dish_id"] == menu["a"]]
    assert [x["mine"] for x in left] == [True]


def test_a_friends_edit_invalidates_the_hosts_preview_and_one_order_comes_out(share, web_user, menu):
    host, g = share(budget_inr=5000)  # room for two people's food, so one approval is enough
    friend = web_user(diet="veg")
    join(friend, g)
    preview = lambda: {"confirmation_id": host.call("POST", "/api/checkout/preview")["confirmation_id"]}
    old = preview()
    set_line(friend, g, menu["b"], 1)
    host.call("POST", "/api/checkout/place", old, 409)
    body = preview()
    with ThreadPoolExecutor(2) as pool:
        orders = list(pool.map(lambda _: host.request("POST", "/api/checkout/place", json=body).json()["order_id"], range(2)))
    assert orders[0] == orders[1]
    # Once placed, the group is closed and the link stops working.
    set_line(friend, g, menu["b"], 3, 410)
    join(web_user(diet="veg"), g, 410)


def test_only_members_can_see_or_edit(share, web_user, menu):
    _, g = share()
    stranger = web_user(diet="veg")
    stranger.call("GET", f"/api/groups/{g['group_id']}", status=403)
    set_line(stranger, g, menu["a"], 1, 403)
    join(stranger, {"invite_token": "twg_inv_notarealinvite000"}, 404)
    # A participant's checkout is their own empty cart, never the host's.
    join(stranger, g)
    assert stranger.call("POST", "/api/checkout/preview", status=422)["error"] == "CART_EMPTY"


def test_a_guest_who_leaves_takes_their_lines_along(share, web_user, menu):
    host, g = share()
    friend = web_user(diet="veg")
    join(friend, g)
    set_line(friend, g, menu["b"], 1)
    assert friend.request("DELETE", f"/api/groups/{g['group_id']}/members/me").status_code == 204
    assert [i["dish_id"] for i in host.call("GET", "/api/cart")["items"]] == [menu["a"]]
    friend.call("GET", f"/api/groups/{g['group_id']}", status=403)


def test_expired_invites_fail(ctx, share, web_user):
    _, g = share()
    with ctx.db.tx() as s:
        s.execute(update(Group).where(Group.id == g["group_id"]).values(expires_at=utcnow() - timedelta(minutes=1)))
    assert join(web_user(diet="veg"), g, 410)["error"] == "INVITE_EXPIRED"


def test_shared_dishes_respect_everyones_limits_without_saying_whose(share, web_user, menu):
    _, g = share(allergens=["dairy"])
    friend = web_user(diet="nonveg")
    join(friend, g)
    refused = json.dumps(set_line(friend, g, menu["dairy"], 1, 422)).lower()
    assert not any(word in refused for word in ("dairy", "allerg", "vegetarian"))
    set_line(friend, g, menu["nonveg"], 1, 422)
    view = json.dumps(friend.call("GET", f"/api/groups/{g['group_id']}"))
    assert "allergens" not in view and "diet" not in view


def test_the_group_menu_uses_the_hosts_address(share, web_user, menu):
    _, g = share()
    friend = web_user(diet="nonveg", address={"label": "Home", "line": "1 Marine Drive", "city": "Mumbai", "lat": 18.94, "lng": 72.82})
    join(friend, g)
    m = friend.call("GET", f"/api/groups/{g['group_id']}/menu")
    assert m["restaurant"]["restaurant_id"] == menu["restaurant"].id
    assert "description" not in m["restaurant"]
    allowed = {d["dish_id"]: d["allowed_for_you"] for d in m["dishes"]}
    assert allowed[menu["a"]] and not allowed[menu["nonveg"]]
    set_line(friend, g, menu["a"], 1)


def test_the_hosts_own_cart_edits_change_only_their_own_lines(share, web_user, menu):
    host, g = share()
    friend = web_user(diet="veg")
    join(friend, g)
    set_line(friend, g, menu["a"], 1)
    host.call("POST", "/api/cart/items", {"dish_id": menu["b"]})
    host.call("PATCH", f"/api/cart/items/{menu['a']}", {"quantity": 1})  # the friend's one stays
    view = host.call("GET", f"/api/groups/{g['group_id']}")
    assert [(x["dish_id"], x["mine"]) for x in view["lines"]] == [(menu["a"], False), (menu["b"], True)]
    assert host.call("DELETE", f"/api/cart/items/{menu['a']}", status=409)["error"] == "GROUP_LOCKED"
    # An expired or emptied group order is no dead end: clearing the cart ends it.
    host.call("DELETE", "/api/cart")
    host.call("GET", f"/api/groups/{g['group_id']}", status=403)
    host.call("POST", "/api/cart/items", {"dish_id": menu["b"]})


def test_the_host_can_remove_someone_and_stop_sharing(share, web_user, menu):
    host, g = share()
    rahul, other = web_user(name="Rahul A", diet="veg"), web_user(name="Rahul B", diet="veg")
    for friend in (rahul, other):
        join(friend, g)
        set_line(friend, g, menu["b"], 1)
    view = host.call("GET", f"/api/groups/{g['group_id']}")
    friends = [p for p in view["split"] if not p["mine"]]
    assert [p["name"] for p in friends] == ["Rahul", "Rahul"] and friends[0]["member"] != friends[1]["member"]
    rahul.call("DELETE", f"/api/groups/{g['group_id']}/members/{friends[1]['member']}", status=403)
    view = host.call("DELETE", f"/api/groups/{g['group_id']}/members/{friends[0]['member']}")
    assert view["members"] == 2 and next(x for x in view["lines"] if not x["mine"])["quantity"] == 1
    rahul.call("GET", f"/api/groups/{g['group_id']}", status=403)
    join(rahul, g, 404)  # the old link
    set_line(other, g, menu["a"], 0, 404)  # the host's dish, not theirs
    assert other.request("DELETE", f"/api/groups/{g['group_id']}").status_code == 403
    assert host.request("DELETE", f"/api/groups/{g['group_id']}").status_code == 204
    assert [i["dish_id"] for i in host.call("GET", "/api/cart")["items"]] == [menu["a"]]
    other.call("GET", f"/api/groups/{g['group_id']}", status=403)
