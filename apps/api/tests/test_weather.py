"""Suggestions that fit the weather."""

from datetime import timedelta

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from twiggy.agent.memory import Tastes
from twiggy.agent.ordering import Wish, score
from twiggy.agent.parse import by_weather, parse
from twiggy.http.chat import tastes_of
from twiggy.util import utcnow
from twiggy.weather import Weather, WeatherService

from .conftest import start_server


@pytest.fixture
def sky():
    """A stand-in for Open-Meteo, in the format its documentation gives."""
    app, now = FastAPI(), {"temperature_2m": 24.4, "precipitation": 0.0, "asked": 0}

    @app.get("/v1/forecast")
    def forecast(latitude: float, longitude: float, current: str):
        now["asked"] += 1
        return {"latitude": latitude, "longitude": longitude, "current": {k: now[k] for k in current.split(",")}} if now["asked"] < 90 else {"error": True}

    server, url = start_server(app)
    yield WeatherService(f"{url}/v1/forecast"), now
    server.should_exit = True


def test_rain_is_asked_for_once_and_remembered(sky):
    service, now = sky
    assert service.latest("Pune") is None  # a chat never waits for it
    now["precipitation"] = 1.2
    assert service.now("Pune") == Weather("Pune", 24, True) == service.now("Pune") == service.latest("Pune")
    assert now["asked"] == 1 and service.now("Pune").kind == "rain"


def test_without_an_answer_there_is_simply_no_weather(sky):
    service, now = sky
    now["asked"] = 100
    assert service.now("Delhi") is None and service.now("Delhi") is None and now["asked"] == 101
    assert WeatherService("off").now("Delhi") is None
    assert WeatherService("http://127.0.0.1:9/x").now("Delhi") is None


def test_a_second_service_answers_when_the_first_refuses():
    """Open-Meteo counts per IP address, and the live server shares its address with other apps."""
    app, asked = FastAPI(), []

    @app.get("/first")
    def first():
        return JSONResponse({"error": True, "reason": "Daily API request limit exceeded."}, 429)

    @app.get("/second")
    def second(lat: float, lon: float, request: Request):
        asked.append(request.headers["user-agent"])
        details = {"instant": {"details": {"air_temperature": 21.6}}, "next_1_hours": {"details": {"precipitation_amount": 0.8}}}
        old = {"instant": {"details": {"air_temperature": 5}}, "next_1_hours": {"details": {"precipitation_amount": 0}}}
        hour = lambda n: f"{utcnow() + timedelta(hours=n):%Y-%m-%dT%H:00:00Z}"
        return {"properties": {"timeseries": [{"time": hour(-1), "data": old}, {"time": hour(0), "data": details}, {"time": hour(1), "data": old}]}}

    server, url = start_server(app)
    try:
        service = WeatherService(f"{url}/first", f"{url}/second", "https://twiggy.example")
        assert service.now("Pune") == Weather("Pune", 22, True) == service.now("Pune")
        assert asked == ["Twiggy/1.0 https://twiggy.example"]
        assert WeatherService(f"{url}/first", "off").now("Pune") is None
        assert WeatherService("off", f"{url}/second").now("Pune") is None and len(asked) == 1
    finally:
        server.should_exit = True


@pytest.mark.parametrize(("degrees", "raining", "kind"), [(24, False, None), (24, True, "rain"), (38, False, "hot"), (9, False, "cold")])
def test_an_ordinary_day_is_only_worth_a_word_to_who_asks(degrees, raining, kind):
    w = Weather("Delhi", degrees, raining)
    assert w.kind == kind and bool(w.because()) == bool(kind)
    # The model always knows it. When it didn't, it said "perfect for this weather" all the same.
    assert f"{degrees}°" in w.fact() and ("only if asked" in w.fact()) == (not kind)
    assert f"{degrees}° and {'raining' if raining else 'dry'} in Delhi" in w.answer("Masala Dosa")


def test_the_reason_is_true_of_the_dish():
    cool, warm = Weather("Pune", 20, False), Weather("Pune", 28, False)
    assert "something warm" in cool.answer("Masala Dosa (Large)") and "something light" in warm.answer("Idli Sambar")
    assert "nice warm" in cool.answer("Gulab Jamun") and "served cold" in warm.answer("Rasmalai")
    assert cool.answer("Fruit Custard") == "It’s 20° and dry in Pune right now."  # nothing to claim


@pytest.mark.parametrize("text", [
    "Suggest me something according to weather.", "So what do you suggest to eat in this weather? Under 500.", "I said, suggest me according to this weather.",
    "So I want to eat something light and sweet according to this weather.", "is mausam mein kya khaun", "what goes well with today's weather",
])
def test_a_wish_for_the_weather_is_understood(text):
    assert by_weather(parse(text), text)


@pytest.mark.parametrize("text", ["where is my order in this weather", "masala dosa for this weather", "something my grandmother likes in this weather", "suggest something"])
def test_what_is_more_than_a_wish_for_the_weather(text):
    assert not by_weather(parse(text), text)


def test_the_weather_only_counts_when_the_choice_is_open():
    d = lambda name: {"name": name, "dish_id": "D1", "restaurant_name": "X", "price_inr": 200, "eta_minutes": 30, "rating": 4.0, "spice_level": 2}
    rainy = Tastes(weather=Weather("Pune", 22, True))
    assert score(d("Pav Bhaji"), Wish(), rainy) > score(d("Quinoa Salad"), Wish(), rainy)
    assert score(d("Pav Bhaji"), Wish(), Tastes()) == score(d("Quinoa Salad"), Wish(), Tastes())
    salad = Wish(cuisine="Healthy")
    assert score(d("Pav Bhaji"), salad, rainy) == score(d("Pav Bhaji"), salad, Tastes())


def test_genie_says_why_it_chose_for_the_weather(chat):
    c = chat(diet="veg", city="Bengaluru", budget=2000)
    make = c.turn

    def rainy(mcp):
        turn = make(mcp)
        turn.tastes.weather = Weather("Bengaluru", 21, True)
        return turn

    c.turn = rainy
    t = c.say("surprise me")
    assert "It’s raining in Bengaluru" in t.said and t.first("preview")
    assert "raining" not in c.say("get me a jeera rice instead").said


def test_the_page_can_ask_for_the_weather(web_user):
    assert web_user().call("GET", "/api/weather") == {"city": "Bengaluru", "kind": None, "degrees": None}  # turned off in tests


def test_only_who_asks_waits_for_the_weather(ctx, new_user, monkeypatch):
    asked = []
    monkeypatch.setattr(ctx.weather, "now", lambda city: asked.append(city) or Weather(city, 20, False))
    me = new_user(city="Pune")
    assert tastes_of(ctx, me, "masala dosa").weather is None and not asked
    assert tastes_of(ctx, me, "something for this weather").weather.degrees == 20 and asked == ["Pune"]
