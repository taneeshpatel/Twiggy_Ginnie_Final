"""python -m twiggy.check: says what is wrong with the settings, without showing a secret."""

import httpx
import pytest

from twiggy import check
from twiggy.config import Config


@pytest.fixture
def answer(monkeypatch):
    """Makes every outside service give one answer."""

    def set_to(status: int, body: dict) -> None:
        reply = lambda url, **_: httpx.Response(status, json=body, request=httpx.Request("GET", url))  # noqa: E731
        monkeypatch.setattr(httpx, "get", reply)
        monkeypatch.setattr(httpx, "post", reply)

    return set_to


def test_an_unreachable_database_is_reported_without_the_password():
    state, _, message = check.check_database(Config(database_url="postgresql://twiggy:hunter2@127.0.0.1:1/twiggy"))
    assert state == "fix" and "hunter2" not in message and "docs/DATABASE.md" in message


@pytest.mark.parametrize("error, state", [("invalid_grant", "ok"), ("invalid_client", "fix"), ("redirect_uri_mismatch", "fix")])
def test_google_is_asked_about_the_client(answer, error, state):
    answer(400, {"error": error})
    got = check.check_google(Config(google_client_id="id", google_client_secret="s3cret"))
    assert got[0] == state and "s3cret" not in got[2]
    assert check.check_google(Config(google_client_id="id"))[0] == "fix"
    assert check.check_google(Config())[0] == "off"


def test_ai_keys_and_models(answer):
    config = Config(groq_api_key="gsk_secret")
    answer(200, {"data": [{"id": id} for id in config.groq_models.split(",")]})
    assert check.check_models(config)[0][0] == "ok"
    answer(200, {"data": [{"id": "something-else"}]})
    assert "isn’t offered" in check.check_models(config)[0][2]
    answer(401, {})
    assert check.check_models(config)[0][0] == "fix" and "gsk_secret" not in str(check.check_models(config))
    assert check.check_models(Config())[0][0] == "off"


def test_a_setting_in_the_wrong_file_is_pointed_out(tmp_path, monkeypatch):
    api, web = tmp_path / "apps" / "api", tmp_path / "apps" / "genie"
    api.mkdir(parents=True), web.mkdir(parents=True)
    monkeypatch.setattr(check, "API_DIR", api)
    monkeypatch.setattr(check, "REPO_DIR", tmp_path)
    (web / ".env.local").write_text("DATABASE_URL=postgresql://u:pw@host/db\n", encoding="utf-8")
    assert check.misplaced() == ["DATABASE_URL is in apps/genie/.env.local. Move it to apps/api/.env."]
    (api / ".env").write_text("DATABASE_URL=postgresql://u:pw@host/db\n", encoding="utf-8")
    assert check.misplaced() == []
