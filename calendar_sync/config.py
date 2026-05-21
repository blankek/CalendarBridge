from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path | None = None, override: bool = False) -> None:
    env_path = path or ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if override:
            os.environ[key] = value
        else:
            os.environ.setdefault(key, value)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    base_url: str
    app_secret: str
    token_db_path: Path
    google_client_id: str
    google_client_secret: str
    google_scopes: str
    microsoft_client_id: str
    microsoft_client_secret: str
    microsoft_tenant: str
    microsoft_scopes: str
    yandex_username: str
    yandex_app_password: str
    yandex_caldav_base_url: str

    @property
    def google_redirect_uri(self) -> str:
        return f"{self.base_url}/auth/google/callback"

    @property
    def microsoft_redirect_uri(self) -> str:
        return f"{self.base_url}/auth/microsoft/callback"


def get_settings(override_env: bool = False) -> Settings:
    load_dotenv(override=override_env)
    return Settings(
        host=env("APP_HOST", "127.0.0.1"),
        port=int(env("APP_PORT", "8000")),
        base_url=env("APP_BASE_URL", "http://localhost:8000").rstrip("/"),
        app_secret=env("APP_SECRET", "dev-only-change-me"),
        token_db_path=ROOT / env("TOKEN_DB_PATH", "data/calendar_tokens.sqlite3"),
        google_client_id=env("GOOGLE_CLIENT_ID"),
        google_client_secret=env("GOOGLE_CLIENT_SECRET"),
        google_scopes=env("GOOGLE_SCOPES", "https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/calendar.events"),
        microsoft_client_id=env("MICROSOFT_CLIENT_ID"),
        microsoft_client_secret=env("MICROSOFT_CLIENT_SECRET"),
        microsoft_tenant=env("MICROSOFT_TENANT", "common"),
        microsoft_scopes=env("MICROSOFT_SCOPES", "openid profile email offline_access User.Read Calendars.ReadWrite"),
        yandex_username=env("YANDEX_USERNAME"),
        yandex_app_password=env("YANDEX_APP_PASSWORD"),
        yandex_caldav_base_url=env("YANDEX_CALDAV_BASE_URL", "https://caldav.yandex.ru").rstrip("/"),
    )
