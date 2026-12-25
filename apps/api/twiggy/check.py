"""Checks the settings in apps/api/.env, one line each:  python -m twiggy.check

It opens the database, asks Google whether it knows the client, and asks the AI
providers whether the keys work. It changes nothing and never prints a secret.
"""

import sys
import time
from typing import Literal

import httpx
from dotenv import dotenv_values
from sqlalchemy import inspect, text

from .agent.models import KEY_SETTING, chain_line, model_chain
from .config import API_DIR, REPO_DIR, Config, load_config
from .db import Database
from .http.google import redirect_uri

Result = tuple[Literal["ok", "off", "fix"], str, str]
MARKS = {"ok": "✓", "off": "–", "fix": "✗"}
SETTINGS = ("DATABASE_URL", "GOOGLE_GENERATIVE_AI_API_KEY", "GROQ_API_KEY", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")


def misplaced() -> list[str]:
    """Server settings that sit in another .env file, where this server never looks."""
    here = dotenv_values(API_DIR / ".env")
    web = REPO_DIR / "apps" / "genie"
    found = []
    for path in (REPO_DIR / ".env", REPO_DIR / ".env.local", web / ".env", web / ".env.local", API_DIR / ".env.example"):
        values = dotenv_values(path) if path.is_file() else {}
        found += [f"{name} is in {path.relative_to(REPO_DIR).as_posix()}. Move it to apps/api/.env." for name in SETTINGS if values.get(name) and not here.get(name)]
    return found


def check_database(config: Config) -> Result:
    database = Database(config.database_url)
    try:
        with database.read() as s:
            s.execute(text("SELECT 1"))
            began = time.monotonic()
            s.execute(text("SELECT 1"))
            ms = (time.monotonic() - began) * 1000
        empty = "users" not in inspect(database.engine).get_table_names()
    except Exception as e:
        reason = str(getattr(e, "orig", e)).strip().splitlines()[0]
        return "fix", "Database", f"can’t open the {database.label}: {reason}. See docs/DATABASE.md."
    finally:
        database.close()
    if not config.database_url:
        return "off", "Database", f"DATABASE_URL is empty, so the data is in a temporary {database.label}."
    slow = " That is far away, so choose a region closer to you if pages feel slow." if ms > 120 else ""
    return "ok", "Database", f"{database.label}, {ms:.0f} ms away.{' The tables are made when the server first starts.' if empty else ''}{slow}"


def check_google(config: Config) -> Result:
    if not config.google_client_id and not config.google_client_secret:
        return "off", "Google sign-in", "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are empty. See docs/GOOGLE_SIGN_IN.md."
    if not config.google_client_id or not config.google_client_secret:
        missing = "GOOGLE_CLIENT_SECRET" if config.google_client_id else "GOOGLE_CLIENT_ID"
        return "fix", "Google sign-in", f"{missing} is empty; both are needed."
    # A made-up code: Google answers invalid_grant to a client it knows, and invalid_client to a wrong id or secret.
    try:
        r = httpx.post(config.google_token_url, timeout=10, data={
            "code": "check", "client_id": config.google_client_id, "client_secret": config.google_client_secret,
            "redirect_uri": redirect_uri(config), "grant_type": "authorization_code",
        })
        error = r.json().get("error")
    except (httpx.HTTPError, ValueError) as e:
        return "fix", "Google sign-in", f"can’t reach Google ({type(e).__name__})."
    if error in ("invalid_client", "unauthorized_client"):
        return "fix", "Google sign-in", "Google doesn’t accept this client id and secret. Copy both again."
    if error == "redirect_uri_mismatch":
        return "fix", "Google sign-in", f"add {redirect_uri(config)} to the client’s authorised redirect URIs."
    return "ok", "Google sign-in", f"Google knows the client. It must list this redirect URI: {redirect_uri(config)}"


def check_models(config: Config) -> list[Result]:
    chain = model_chain(config)
    if not chain:
        return [("off", "Genie’s AI", "no key is set, so Genie uses simple rules. Set GOOGLE_GENERATIVE_AI_API_KEY (free at https://aistudio.google.com/apikey) or GROQ_API_KEY (free at https://console.groq.com/keys).")]
    out: list[Result] = []
    for provider, name in KEY_SETTING.items():
        wanted = [m for m in chain if m.provider == provider]
        if not wanted:
            continue
        client = wanted[0].client
        base, headers = str(client.base_url).rstrip("/"), {"Authorization": f"Bearer {client.api_key}"}
        try:
            r = httpx.get(f"{base}/models", headers=headers, timeout=10)
        except httpx.HTTPError as e:
            out.append(("fix", f"Genie’s AI ({provider})", f"can’t reach {provider} ({type(e).__name__})."))
            continue
        if r.status_code != 200:
            why = f"{provider} refused {name}. Copy the key again." if r.status_code in (400, 401, 403) else f"{provider} answered {r.status_code}. Try again later."
            out.append(("fix", f"Genie’s AI ({provider})", why))
            continue
        offered = {str(m.get("id", "")).removeprefix("models/") for m in r.json().get("data", [])}
        known = [m.id for m in wanted if m.id in offered]
        out.append(
            ("ok", f"Genie’s AI ({provider})", f"the key works; using {', '.join(known)}.") if known
            else ("fix", f"Genie’s AI ({provider})", f"the key works, but {wanted[0].id} isn’t offered to it.")
        )
    return out


def summary(config: Config) -> list[str]:
    """What the server prints when it starts, without calling anyone."""
    google = "on" if config.google_client_id and config.google_client_secret else "off (docs/GOOGLE_SIGN_IN.md)"
    return [f"Google sign-in: {google}", f"Genie’s AI, in this order: {chain_line(config)}", *misplaced()]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    env = API_DIR / ".env"
    print(f"Settings file: {env}{'' if env.is_file() else ' (missing: copy .env.example to .env)'}\n")
    config = load_config()
    results = [check_database(config), check_google(config), *check_models(config), *(("fix", "Wrong file", m) for m in misplaced())]
    for state, name, message in results:
        print(f"{MARKS[state]} {name}: {message}")
    broken = any(state == "fix" for state, _, _ in results)
    print(f"\nGenie asks these models, in this order: {chain_line(config)}")
    print("\nFix the lines marked ✗, then run this again." if broken else "\nReady. Restart the server if you changed anything.")
    return int(broken)


if __name__ == "__main__":
    sys.exit(main())
