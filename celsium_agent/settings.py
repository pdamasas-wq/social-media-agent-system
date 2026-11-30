"""Environment settings and YAML configuration loading.

Secrets come only from environment variables (or a local .env that is git-ignored).
Brand rules, platform rules, markets, competitors and permissions come from config/*.yaml.
"""
from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _project_root() -> Path:
    """Directory holding config/, prompts/, evals/ and alembic.ini.

    CELSIUM_HOME wins; otherwise the source checkout (editable install) or the current directory
    (Docker WORKDIR /app, where the package itself lives in site-packages).
    """
    env = os.environ.get("CELSIUM_HOME")
    if env:
        return Path(env).resolve()
    checkout = Path(__file__).resolve().parent.parent
    return checkout if (checkout / "config").is_dir() else Path.cwd()


ROOT = _project_root()
CONFIG_DIR = ROOT / "config"
PROMPTS_DIR = ROOT / "prompts" / "agents"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://celsium:celsium@localhost:5432/celsium"
    log_level: str = "INFO"
    log_json: bool = False
    timezone: str = "Europe/Vilnius"

    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-opus-5-5"
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_mode: Literal["live", "stub", "disabled"] = "live"
    celsium_anthropic_base_url: str = "https://api.anthropic.com"
    llm_monthly_budget_usd: float = 150.0

    meta_graph_version: str = "v23.0"
    meta_access_token: SecretStr | None = None
    meta_page_id: str | None = None
    meta_ig_user_id: str | None = None

    linkedin_access_token: SecretStr | None = None
    linkedin_organization_id: str | None = None
    linkedin_api_version: str = "202510"

    pinterest_access_token: SecretStr | None = None
    pinterest_default_board_id: str | None = None

    tiktok_access_token: SecretStr | None = None

    youtube_client_id: str | None = None
    youtube_client_secret: SecretStr | None = None
    youtube_refresh_token: SecretStr | None = None
    youtube_api_key: SecretStr | None = None

    ga4_property_id: str | None = None
    ga4_client_id: str | None = None
    ga4_client_secret: SecretStr | None = None
    ga4_refresh_token: SecretStr | None = None

    slack_bot_token: SecretStr | None = None
    slack_channel_id: str | None = None
    slack_webhook_url: SecretStr | None = None

    hf_embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    dashboard_user: str = "admin"
    dashboard_password: SecretStr = SecretStr("change-me")
    dashboard_base_url: str = "http://localhost:8000"

    http_timeout_s: float = 20.0
    user_agent: str = "CelsiumSocialAgent/0.1 (+https://celsiumwellness.com)"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def secret(value: SecretStr | None) -> str | None:
    """Return a secret's plain value, treating empty strings as missing."""
    if value is None:
        return None
    raw = value.get_secret_value().strip()
    return raw or None


@lru_cache
def load_yaml(name: str) -> dict[str, Any]:
    path = CONFIG_DIR / f"{name}.yaml"
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def config_hash(name: str) -> str:
    """SHA-256 of a config file, used to detect unapproved edits of protected files."""
    return hashlib.sha256((CONFIG_DIR / f"{name}.yaml").read_bytes()).hexdigest()


def brand() -> dict[str, Any]:
    return load_yaml("brand")


def platforms() -> dict[str, Any]:
    return load_yaml("platforms")


def markets() -> dict[str, Any]:
    return load_yaml("markets")


def competitors() -> dict[str, Any]:
    return load_yaml("competitors")


def permissions() -> dict[str, Any]:
    return load_yaml("permissions")


def strategy() -> dict[str, Any]:
    return load_yaml("strategy")
