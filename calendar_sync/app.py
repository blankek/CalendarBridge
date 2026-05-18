from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .config import Settings, get_settings
from .models import Event
from .oauth import OAuthProvider
from .providers.google import GoogleCalendarProvider
from .providers.microsoft import MicrosoftCalendarProvider
from .providers.yandex_caldav import YandexCalDAVProvider, YandexCredentials
from .storage import TokenStore


class CalendarSyncApp:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.store = TokenStore(settings.token_db_path)
        self.google_oauth = OAuthProvider(
            name="google",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            auth_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            redirect_uri=settings.google_redirect_uri,
            scopes=settings.google_scopes,
        )
        self.microsoft_oauth = OAuthProvider(
            name="microsoft",
            client_id=settings.microsoft_client_id,
            client_secret=settings.microsoft_client_secret,
            auth_url=f"https://login.microsoftonline.com/{settings.microsoft_tenant}/oauth2/v2.0/authorize",
            token_url=f"https://login.microsoftonline.com/{settings.microsoft_tenant}/oauth2/v2.0/token",
            redirect_uri=settings.microsoft_redirect_uri,
            scopes=settings.microsoft_scopes,
        )
        self.google = GoogleCalendarProvider(self.google_oauth, self.store)
        self.microsoft = MicrosoftCalendarProvider(self.microsoft_oauth, self.store)
        self.yandex = YandexCalDAVProvider(
            YandexCredentials(
                username=settings.yandex_username,
                app_password=settings.yandex_app_password,
                base_url=settings.yandex_caldav_base_url,
            )
        )

    def reload_config(self) -> None:
        self.__init__(get_settings(override_env=True))

    def oauth_provider(self, name: str) -> OAuthProvider:
        if name == "google":
            return self.google_oauth
        if name == "microsoft":
            return self.microsoft_oauth
        raise KeyError(name)

    def status(self) -> dict[str, Any]:
        yandex_connected = self.yandex.configured and not self.store.is_provider_disabled("yandex")
        return {
            "google": {
                "configured": self.google.configured,
                "connected": self.store.get_token("google") is not None,
                "auth_path": "/auth/google/start",
                "connect_path": None,
                "disconnect_path": "/disconnect/google",
            },
            "microsoft": {
                "configured": self.microsoft.configured,
                "connected": self.store.get_token("microsoft") is not None,
                "auth_path": "/auth/microsoft/start",
                "connect_path": None,
                "disconnect_path": "/disconnect/microsoft",
            },
            "yandex": {
                "configured": self.yandex.configured,
                "connected": yandex_connected,
                "auth_path": None,
                "connect_path": "/connect/yandex",
                "disconnect_path": "/disconnect/yandex",
            },
        }

    def events(self, start: str | None = None, end: str | None = None) -> tuple[list[Event], list[dict[str, str]]]:
        now = datetime.now(timezone.utc)
        start = start or now.isoformat().replace("+00:00", "Z")
        end = end or (now + timedelta(days=14)).isoformat().replace("+00:00", "Z")
        events: list[Event] = []
        errors: list[dict[str, str]] = []
        for name, provider in (
            ("google", self.google),
            ("microsoft", self.microsoft),
            ("yandex", self.yandex),
        ):
            if not provider.configured:
                continue
            if self.store.is_provider_disabled(name):
                continue
            if name in {"google", "microsoft"} and self.store.get_token(name) is None:
                continue
            try:
                events.extend(provider.list_events(start, end))
            except Exception as exc:  # noqa: BLE001 - surface provider errors in local UI.
                errors.append({"provider": name, "error": str(exc)})
        events.sort(key=lambda event: event.sort_key())
        return events, errors
