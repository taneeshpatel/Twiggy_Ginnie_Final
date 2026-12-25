"""Settings, read from the environment and from apps/api/.env."""

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

API_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = API_DIR.parent.parent
DATASET_DIR = Path(os.environ.get("DATASET_DIR") or REPO_DIR / "data" / "twiggy_genie_v1")
DEV_SECRET = "dev-only-secret-change-me-dev-only-secret"


# Raise it together with API_VERSION in packages/contracts whenever the website needs something new from the server.
API_VERSION = 28


class Config(BaseModel):
    host: str = "127.0.0.1"
    port: int = 4000
    # A postgresql:// address. Empty means a SQLite file, which is only for trying things out.
    database_url: str = ""
    jwt_secret: str = Field(DEV_SECRET, min_length=32)
    public_origin: str = "http://localhost:3000"
    env: str = "development"
    # True only behind a host's own proxy (docs/DEPLOYMENT.md): visitors are then told apart by X-Forwarded-For.
    trust_proxy: bool = False
    # demo: whole lifecycle in ~90 s; real: minutes, scaled to the ETA; test: only moves when told to.
    sim_speed: Literal["demo", "real", "test"] = "demo"
    eval_token_enabled: bool = True

    # Sign in with Google. Off until both are set.
    google_client_id: str = ""
    google_client_secret: str = ""
    google_token_url: str = "https://oauth2.googleapis.com/token"

    # Current weather, free for non-commercial use and without a key: https://open-meteo.com. "off" turns it off.
    weather_url: str = "https://api.open-meteo.com/v1/forecast"
    # Asked when that one refuses or is silent. It gets this site's address as the one who asks, as its terms want: https://api.met.no
    weather_backup_url: str = "https://api.met.no/weatherapi/locationforecast/2.0/compact"

    # Genie's models. The providers with a key are tried in this order, then the built-in rules.
    genie_providers: str = "gemini,groq"
    groq_api_key: str = ""
    groq_models: str = "openai/gpt-oss-120b,openai/gpt-oss-20b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_voice_model: str = "whisper-large-v3"
    google_generative_ai_api_key: str = ""
    genie_model: str = "gemini-3.5-flash-lite"
    genie_backup_models: str = "gemini-3.8-flash,gemma-4-31b-it,gemini-3.6-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    genie_thinking: Literal["low", "medium", "high"] = "low"
    genie_first_chunk_s: float = 6
    genie_llm_budget_s: float = 40
    genie_turn_deadline_s: float = 55
    genie_messages_per_minute: int = 15

    @field_validator("public_origin")
    @classmethod
    def _no_slash(cls, value: str) -> str:
        """A browser's Origin header never ends in a slash; an address copied from its address bar does."""
        return value.strip().rstrip("/")

    @field_validator("google_client_id", "google_client_secret")
    @classmethod
    def _as_copied(cls, value: str) -> str:
        """A host's settings page keeps a space or line end that was copied along, and Google then refuses the client."""
        return value.strip()

    @field_validator("genie_providers")
    @classmethod
    def _known_providers(cls, value: str) -> str:
        # Settings files from before Genie dropped OpenRouter still name it.
        names = [n for n in split_list(value.lower()) if n != "openrouter"]
        if unknown := set(names) - {"gemini", "groq"}:
            raise ValueError(f"GENIE_PROVIDERS knows gemini and groq, not {', '.join(sorted(unknown))}")
        return ",".join(names)

    @field_validator("genie_thinking", mode="before")
    @classmethod
    def _lowest_thinking(cls, value: str) -> str:
        """"low" is the least that both providers accept, so older settings such as "minimal" mean that."""
        return "low" if value in ("none", "minimal") else value

    @property
    def production(self) -> bool:
        return self.env == "production"


def split_list(names: str) -> list[str]:
    """The parts of a comma-separated setting, each once."""
    return list(dict.fromkeys(n.strip() for n in names.split(",") if n.strip()))


def load_config(**overrides) -> Config:
    load_dotenv(API_DIR / ".env")
    # An empty line in .env ("GROQ_API_KEY=") means "not set".
    values = {name: os.environ[name.upper()] for name in Config.model_fields if os.environ.get(name.upper())}
    config = Config.model_validate({**values, **overrides})
    if config.production and config.jwt_secret == DEV_SECRET:
        raise RuntimeError("Set JWT_SECRET in production.")
    return config
