"""The storefront, saved addresses, favourites and ratings."""

HOME = {"label": "Work", "line": "4 Residency Road", "city": "Bengaluru", "lat": 12.97, "lng": 77.6}


def test_everything_needs_a_sign_in(anon):
    for path in ("/api/storefront", "/api/restaurants/R001/menu", "/api/addresses", "/api/favourites", "/api/favourite-dishes", "/api/ratings", "/api/orders"):
        answer = anon.call("GET", path, status=401)
        assert answer["error"] == "UNAUTHENTICATED" and "Bearer" not in answer["message"]
    anon.call("GET", "/api/storefront", status=401, headers={"Authorization": "Bearer twg_pat_nope"})


def test_the_storefront_shows_one_city_with_open_restaurants_first(web_user):
    shop = web_user().call("GET", "/api/storefront?city=Delhi")  # the partner tests open restaurants in Pune
    assert shop["city"] == "Delhi"
    assert len(shop["restaurants"]) == 20
    assert all(len(r["dishes"]) == 25 for r in shop["restaurants"])
    open_first = [r["restaurant"]["is_open"] for r in shop["restaurants"]]
    assert open_first == sorted(open_first, reverse=True)


def test_the_storefront_applies_the_profile_and_never_shows_injected_text(eval_user):
    shop = eval_user(diet="veg", allergens=["peanut"], city="Bengaluru").call("GET", "/api/storefront")
    dishes = [d for r in shop["restaurants"] for d in r["dishes"]]
    assert not any(d["allowed_for_you"] for d in dishes if d["veg_type"] != "veg" or "peanut" in d["allergens"])
    assert any(d["allowed_for_you"] for d in dishes)
    assert "every other restaurant is closed" not in str(shop)


def test_switching_between_saved_addresses(web_user):
    u = web_user()
    first = u.call("GET", "/api/addresses")
    assert [a["current"] for a in first] == [True]
    added = u.call("POST", "/api/addresses", HOME, 201)
    assert [(a["label"], a["current"]) for a in added] == [("Home", False), ("Work", True)]
    assert u.call("GET", "/api/me")["address"]["line"] == HOME["line"]
    u.call("DELETE", f"/api/addresses/{added[1]['id']}", status=400)
    back = u.call("POST", f"/api/addresses/{added[0]['id']}/use")
    assert [a["current"] for a in back] == [True, False]
    assert len(u.call("DELETE", f"/api/addresses/{added[1]['id']}")) == 1


def test_addresses_are_private_and_must_be_near_the_city(web_user):
    u, other = web_user(), web_user()
    mine = u.call("POST", "/api/addresses", HOME, 201)[1]["id"]
    other.call("POST", f"/api/addresses/{mine}/use", status=404)
    other.call("DELETE", f"/api/addresses/{mine}", status=404)
    u.call("POST", "/api/addresses", {**HOME, "lat": 19.0}, 400)
    u.call("POST", "/api/addresses", {**HOME, "line": "  "}, 400)


def test_moving_to_another_address_withdraws_the_preview(web_user, find_dish):
    u = web_user(diet="nonveg")
    d = find_dish(lambda d, r: r.city == "Bengaluru" and r.is_open)
    u.call("POST", "/api/cart/items", {"dish_id": d.id})
    confirmation = u.call("POST", "/api/checkout/preview")["confirmation_id"]
    u.call("POST", "/api/addresses", HOME, 201)
    assert u.call("POST", "/api/checkout/place", {"confirmation_id": confirmation}, 409)["error"] == "CONFIRMATION_STALE"


def test_favourites(web_user):
    u, other = web_user(), web_user()
    u.call("PUT", "/api/favourites/R001")
    assert u.call("PUT", "/api/favourites/R001") == ["R001"]
    assert other.call("GET", "/api/favourites") == []
    u.call("PUT", "/api/favourites/R999", status=404)
    assert u.call("DELETE", "/api/favourites/R001") == []


def test_favourite_dishes(web_user):
    u, other = web_user(), web_user()
    u.call("PUT", "/api/favourite-dishes/D0001")
    assert u.call("PUT", "/api/favourite-dishes/D0001") == ["D0001"]
    assert u.call("PUT", "/api/favourite-dishes/D0002") == ["D0002", "D0001"] == u.call("GET", "/api/favourite-dishes")
    assert other.call("GET", "/api/favourite-dishes") == [] == u.call("GET", "/api/favourites")
    u.call("PUT", "/api/favourite-dishes/D9999", status=404)
    u.call("PUT", "/api/favourite-dishes/R001", status=400)
    assert u.call("DELETE", "/api/favourite-dishes/D0001") == ["D0002"]
    u.call("DELETE", "/api/favourite-dishes/D0001")


def test_only_your_own_delivered_order_can_be_rated(web_user, find_dish, advance):
    u, other = web_user(diet="nonveg"), web_user()
    d = find_dish(lambda d, r: r.city == "Bengaluru" and r.is_open)
    u.call("POST", "/api/cart/items", {"dish_id": d.id})
    confirmation = u.call("POST", "/api/checkout/preview")["confirmation_id"]
    path = f"/api/orders/{u.call('POST', '/api/checkout/place', {'confirmation_id': confirmation}, 201)['order_id']}/rating"
    u.call("PUT", path, {"stars": 4}, 400)
    advance(4)
    other.call("PUT", path, {"stars": 1}, 404)
    u.call("PUT", path, {"stars": 6}, 400)
    u.call("PUT", path, {"stars": 4, "comment": "Hot"})
    u.call("PUT", path, {"stars": 5})
    assert [(r["stars"], r["comment"]) for r in u.call("GET", "/api/ratings")] == [(5, "")]
