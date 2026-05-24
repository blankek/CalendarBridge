from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import Settings
from .models import Event
from .oauth import OAuthProvider
from .providers.google import GoogleCalendarProvider
from .providers.microsoft import MicrosoftCalendarProvider
from .providers.yandex_caldav import YandexCalDAVProvider, YandexCredentials
from .storage import TokenStore


ROLES = {"developer": "Разработчик", "manager": "Менеджер", "leader": "Руководитель"}
TEAM_MANAGER_ROLES = {"manager", "leader"}
OAUTH_PROVIDERS = {"google", "microsoft"}
PASSWORD_ITERATIONS = 120_000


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

    def oauth_provider(self, name: str) -> OAuthProvider:
        if name == "google":
            return self.google_oauth
        if name == "microsoft":
            return self.microsoft_oauth
        raise KeyError(name)

    def create_oauth_state(self, provider_name: str, verifier: str, profile_id: int) -> str:
        return self.store.create_state(provider_name, verifier, profile_id)

    def consume_oauth_state(self, state: str) -> tuple[str, str, int | None] | None:
        return self.store.consume_state(state)

    def save_oauth_token(self, provider_name: str, token: dict[str, Any], profile_id: int | None) -> None:
        self.store.save_token(provider_name, token, profile_id)

    def delete_oauth_token(self, provider_name: str, profile_id: int | None) -> None:
        self.store.delete_token(provider_name, profile_id)

    def register_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        login = normalize_login(required(payload, "login"))
        password = required(payload, "password")
        if self.store.get_user_by_login(login):
            raise ValueError("Login already exists")
        role = "leader" if self.store.count_users() == 0 else "developer"
        profile_id = self.store.create_profile(display_name=login, email="", role=role)
        salt, password_hash = hash_password(password)
        user_id = self.store.create_user(login, salt, password_hash, profile_id)
        token = self.store.create_session(user_id)
        user = self.store.get_user_by_id(user_id)
        return {"session_token": token, "user": self.public_user(user)}

    def login_user(self, payload: dict[str, Any]) -> dict[str, Any]:
        login = normalize_login(required(payload, "login"))
        password = required(payload, "password")
        user = self.store.get_user_by_login(login)
        if not user or not verify_password(password, str(user["password_salt"]), str(user["password_hash"])):
            raise PermissionError("Invalid login or password")
        token = self.store.create_session(int(user["id"]))
        return {"session_token": token, "user": self.public_user(user)}

    def logout_user(self, token: str | None) -> None:
        if token:
            self.store.delete_session(token)

    def current_user(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        session = self.store.get_session(token)
        if not session:
            return None
        user = self.store.get_user_by_id(int(session["user_id"]))
        return self.public_user(user) if user else None

    def public_user(self, user: dict[str, Any] | None) -> dict[str, Any]:
        if not user:
            raise PermissionError("Authentication required")
        profile = self.profile_by_id(int(user["profile_id"]))
        return {
            "id": int(user["id"]),
            "login": user["login"],
            "profile_id": int(user["profile_id"]),
            "profile": profile,
        }

    def status(self, profile_id: int | None = None) -> dict[str, Any]:
        yandex_credentials = self.store.get_yandex_credentials(profile_id)
        yandex_connected = yandex_credentials is not None
        return {
            "google": {
                "configured": self.google.configured,
                "connected": self.store.get_token("google", profile_id) is not None if profile_id else False,
                "auth_path": f"/auth/google/start?profile_id={profile_id}" if profile_id else None,
                "connect_path": None,
                "disconnect_path": f"/disconnect/google?profile_id={profile_id}" if profile_id else None,
            },
            "microsoft": {
                "configured": self.microsoft.configured,
                "connected": self.store.get_token("microsoft", profile_id) is not None if profile_id else False,
                "auth_path": f"/auth/microsoft/start?profile_id={profile_id}" if profile_id else None,
                "connect_path": None,
                "disconnect_path": f"/disconnect/microsoft?profile_id={profile_id}" if profile_id else None,
            },
            "yandex": {
                "configured": yandex_connected,
                "connected": yandex_connected,
                "username": yandex_credentials["username"] if yandex_credentials else "",
                "base_url": yandex_credentials["base_url"] if yandex_credentials else self.settings.yandex_caldav_base_url,
                "auth_path": None,
                "connect_path": None,
                "disconnect_path": f"/disconnect/yandex?profile_id={profile_id}" if profile_id else None,
            },
        }

    def events(
        self,
        start: str | None = None,
        end: str | None = None,
        team_id: int | None = None,
        viewer_profile_id: int | None = None,
    ) -> tuple[list[Event], list[dict[str, str]]]:
        self.repair_orphan_accounts()
        now = datetime.now(timezone.utc)
        start = start or now.isoformat().replace("+00:00", "Z")
        end = end or (now + timedelta(days=14)).isoformat().replace("+00:00", "Z")
        events: list[Event] = []
        errors: list[dict[str, str]] = []
        if team_id is None or viewer_profile_id is None:
            return events, errors
        team = self.team_by_id(team_id)
        if not team or not self.can_view_team(team, viewer_profile_id):
            return events, errors
        accounts = self.accounts_for_team(team)
        for account in accounts:
            try:
                events.extend(self.events_for_account(account, start, end))
            except Exception as exc:  # noqa: BLE001 - surface account errors in local UI.
                errors.append({"provider": account["provider"], "error": f"{account['display_name']}: {exc}"})
        events.sort(key=lambda event: event.sort_key())
        return events, errors

    def profiles(self) -> list[dict[str, Any]]:
        self.repair_orphan_accounts()
        return self.store.list_profiles()

    def accounts(self, profile_id: int | None = None) -> list[dict[str, Any]]:
        self.repair_orphan_accounts()
        return self.store.list_accounts(profile_id)

    def teams(self) -> list[dict[str, Any]]:
        return self.store.list_teams()

    def teams_for_profile(self, profile_id: int | None) -> list[dict[str, Any]]:
        if profile_id is None:
            return []
        profile = self.profile_by_id(profile_id)
        if self.profile_can_manage_teams(profile):
            return self.teams()
        return [team for team in self.teams() if self.profile_in_team(team, profile_id)]

    def create_profile(self, payload: dict[str, Any]) -> int:
        role = self.role_for_new_profile(payload)
        return self.store.create_profile(
            display_name=required(payload, "display_name"),
            email=str(payload.get("email") or ""),
            role=role,
        )

    def update_profile_role(self, profile_id: int, payload: dict[str, Any]) -> None:
        self.require_leader(payload)
        role = normalize_role(str(payload.get("role") or "developer"))
        current = self.profile_by_id(profile_id)
        if not current:
            raise ValueError("Profile not found")
        if current.get("role") == "leader" and role != "leader" and self.store.count_profiles_by_role("leader") <= 1:
            raise PermissionError("Нельзя понизить последнего руководителя")
        self.store.update_profile_role(profile_id, role)

    def create_account(self, payload: dict[str, Any]) -> int:
        profile_id = int(payload["profile_id"]) if payload.get("profile_id") else None
        return self.store.create_account(
            display_name=required(payload, "display_name"),
            provider=required(payload, "provider"),
            calendar_id=required(payload, "calendar_id"),
            calendar_name=str(payload.get("calendar_name") or ""),
            email=str(payload.get("email") or ""),
            color=payload.get("color") or None,
            profile_id=profile_id,
            writable=bool(payload.get("writable", True)),
        )

    def repair_orphan_accounts(self) -> None:
        for provider in OAUTH_PROVIDERS:
            profile_ids = self.store.token_profile_ids(provider)
            if len(profile_ids) == 1:
                self.store.attach_orphan_accounts(provider, profile_ids[0])

    def create_team(self, payload: dict[str, Any]) -> int:
        self.require_team_manager(payload)
        return self.store.create_team(
            name=required(payload, "name"),
            description=str(payload.get("description") or ""),
        )

    def save_yandex_credentials(self, payload: dict[str, Any]) -> None:
        profile_id = int(payload["profile_id"]) if payload.get("profile_id") else None
        if profile_id is None:
            raise ValueError("Select a profile before connecting Yandex Calendar")
        username = required(payload, "username")
        existing = self.store.get_yandex_credentials(profile_id)
        app_password = str(payload.get("app_password") or "").strip()
        if not app_password and existing:
            app_password = str(existing["app_password"])
        if not app_password:
            raise ValueError("Missing required field: app_password")
        base_url = str(payload.get("base_url") or self.settings.yandex_caldav_base_url).strip().rstrip("/")
        self.store.save_yandex_credentials(profile_id, username, app_password, base_url)

    def delete_yandex_credentials(self, profile_id: int | None) -> None:
        if profile_id is None:
            raise ValueError("Select a profile before disconnecting Yandex Calendar")
        self.store.delete_yandex_credentials(profile_id)

    def discover_accounts(self, profile_id: int | None = None) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        imported: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        for name in ("google", "microsoft", "yandex"):
            provider = self.provider_by_name(name, profile_id)
            if not provider.configured:
                continue
            if name in OAUTH_PROVIDERS and (
                profile_id is None or self.store.get_token(name, profile_id) is None
            ):
                continue
            try:
                calendars = provider.list_calendars(profile_id) if name in OAUTH_PROVIDERS else provider.list_calendars()
                yandex_username = self.yandex_username(profile_id)
                for calendar in calendars:
                    account_id = self.store.upsert_account(
                        display_name=calendar.name,
                        provider=name,
                        calendar_id=calendar.id,
                        calendar_name=calendar.name,
                        email=guess_email(name, calendar.id, yandex_username),
                        color=calendar.color,
                        profile_id=profile_id,
                        writable=calendar.writable,
                    )
                    imported.append({"id": account_id, "provider": name, "calendar_name": calendar.name})
            except Exception as exc:  # noqa: BLE001 - shown in local UI.
                errors.append({"provider": name, "error": str(exc)})
        return imported, errors

    def set_account_enabled(self, account_id: int, enabled: bool) -> None:
        self.store.set_account_enabled(account_id, enabled)

    def delete_account(self, account_id: int) -> None:
        self.store.delete_account(account_id)

    def delete_profile(self, profile_id: int, payload: dict[str, Any]) -> None:
        self.require_leader(payload)
        profile = self.profile_by_id(profile_id)
        if profile and profile.get("role") == "leader" and self.store.count_profiles_by_role("leader") <= 1:
            raise PermissionError("Нельзя удалить последнего руководителя")
        self.store.delete_profile(profile_id)

    def delete_team(self, team_id: int, payload: dict[str, Any]) -> None:
        self.require_team_manager(payload)
        self.store.delete_team(team_id)

    def add_team_profile(self, team_id: int, profile_id: int, payload: dict[str, Any]) -> None:
        self.require_team_manager(payload)
        self.store.add_team_profile(team_id, profile_id)

    def remove_team_profile(self, team_id: int, profile_id: int, payload: dict[str, Any]) -> None:
        self.require_team_manager(payload)
        self.store.remove_team_profile(team_id, profile_id)

    def sync_plan(self) -> dict[str, Any]:
        teams = self.teams()
        links: list[dict[str, Any]] = []
        for team in teams:
            enabled_accounts = self.accounts_for_team(team)
            writable_targets = [account for account in enabled_accounts if self.account_can_write(account)]
            for source in enabled_accounts:
                for target in writable_targets:
                    if source["id"] == target["id"]:
                        continue
                    links.append(
                        {
                            "team_id": team["id"],
                            "team_name": team["name"],
                            "source_account_id": source["id"],
                            "source": source_display(source),
                            "target_account_id": target["id"],
                            "target": source_display(target),
                        }
                    )
        return {"teams": teams, "links": links, "link_count": len(links)}

    def run_sync(
        self,
        start: str | None = None,
        end: str | None = None,
        team_id: int | None = None,
        actor_profile_id: int | None = None,
    ) -> dict[str, Any]:
        self.require_team_manager({"actor_profile_id": actor_profile_id})
        now = datetime.now(timezone.utc)
        start = start or now.isoformat().replace("+00:00", "Z")
        end = end or (now + timedelta(days=14)).isoformat().replace("+00:00", "Z")
        report: dict[str, Any] = {"created": 0, "updated": 0, "skipped": 0, "errors": []}
        teams = [team for team in self.teams() if team_id is None or int(team["id"]) == team_id]
        for team in teams:
            members = self.accounts_for_team(team)
            writable_targets = [account for account in members if self.account_can_write(account)]
            source_events_by_account: dict[int, list[Event]] = {}
            for source in members:
                try:
                    source_events_by_account[int(source["id"])] = self.events_for_account(source, start, end)
                except Exception as exc:  # noqa: BLE001 - reported to UI.
                    report["errors"].append({"account": source_display(source), "error": str(exc)})
            for source in members:
                for event in source_events_by_account.get(int(source["id"]), []):
                    for target in writable_targets:
                        if int(source["id"]) == int(target["id"]):
                            continue
                        try:
                            action = self.mirror_event(team, source, target, event)
                            report[action] += 1
                        except Exception as exc:  # noqa: BLE001 - reported to UI.
                            report["errors"].append(
                                {
                                    "team": team["name"],
                                    "source": source_display(source),
                                    "target": source_display(target),
                                    "event": event.title,
                                    "error": str(exc),
                                }
                            )
        return report

    def accounts_for_team(self, team: dict[str, Any]) -> list[dict[str, Any]]:
        accounts: list[dict[str, Any]] = []
        for profile in team.get("profiles", []):
            for account in self.store.list_accounts(int(profile["id"])):
                if not account["enabled"]:
                    continue
                account["profile_id"] = profile["id"]
                account["profile_name"] = profile["display_name"]
                account["profile_email"] = profile.get("email", "")
                if not self.account_provider_connected(account):
                    continue
                accounts.append(account)
        return accounts

    def team_by_id(self, team_id: int) -> dict[str, Any] | None:
        for team in self.teams():
            if int(team["id"]) == int(team_id):
                return team
        return None

    def profile_in_team(self, team: dict[str, Any], profile_id: int) -> bool:
        return any(int(profile["id"]) == int(profile_id) for profile in team.get("profiles", []))

    def can_view_team(self, team: dict[str, Any], profile_id: int) -> bool:
        profile = self.profile_by_id(profile_id)
        if self.profile_can_manage_teams(profile):
            return True
        return self.profile_in_team(team, profile_id)

    def account_provider_connected(self, account: dict[str, Any]) -> bool:
        provider = account["provider"]
        if provider in OAUTH_PROVIDERS:
            profile_id = account.get("profile_id")
            return bool(profile_id and self.store.get_token(provider, int(profile_id)))
        if provider == "yandex":
            profile_id = account.get("profile_id")
            return bool(profile_id and self.store.get_yandex_credentials(int(profile_id)))
        return False

    def account_can_write(self, account: dict[str, Any]) -> bool:
        if not bool(account.get("writable", 1)):
            return False
        provider = account["provider"]
        calendar_name = str(account.get("calendar_name") or account.get("display_name") or "").lower()
        calendar_id = str(account.get("calendar_id") or "").lower()
        if provider == "google" and "#holiday@" in calendar_id:
            return False
        if provider == "microsoft" and (
            "дни рождения" in calendar_name
            or "birthday" in calendar_name
            or "праздник" in calendar_name
            or "holiday" in calendar_name
        ):
            return False
        return True

    def events_for_account(self, account: dict[str, Any], start: str, end: str) -> list[Event]:
        if not self.account_provider_connected(account):
            return []
        account_profile_id = int(account["profile_id"]) if account.get("profile_id") else None
        provider = self.provider_by_name(account["provider"], account_profile_id)
        profile_id = account_profile_id if account["provider"] in OAUTH_PROVIDERS else None
        events = provider.list_events(start, end, profile_id=profile_id) if account["provider"] in OAUTH_PROVIDERS else provider.list_events(start, end)
        return [
            event
            for event in events
            if event.calendar_id == account["calendar_id"] and not is_bridge_event(event)
        ]

    def mirror_event(
        self,
        team: dict[str, Any],
        source: dict[str, Any],
        target: dict[str, Any],
        event: Event,
    ) -> str:
        payload = mirror_payload(team, source, event)
        content_hash = event_hash(payload)
        existing = self.store.get_sync_mirror(
            int(team["id"]),
            int(source["id"]),
            int(target["id"]),
            event.id,
        )
        target_profile_id = int(target["profile_id"]) if target.get("profile_id") else None
        target_provider = self.provider_by_name(target["provider"], target_profile_id)
        mirrored = target_provider.upsert_event(
            target["calendar_id"],
            payload,
            event_id=existing["target_event_id"] if existing else None,
            profile_id=target_profile_id if target["provider"] in OAUTH_PROVIDERS else None,
        )
        self.store.save_sync_mirror(
            team_id=int(team["id"]),
            source_account_id=int(source["id"]),
            target_account_id=int(target["id"]),
            source_provider=source["provider"],
            source_calendar_id=source["calendar_id"],
            source_event_id=event.id,
            target_provider=target["provider"],
            target_calendar_id=target["calendar_id"],
            target_event_id=mirrored.id,
            content_hash=content_hash,
        )
        return "updated" if existing else "created"

    def provider_by_name(self, name: str, profile_id: int | None = None) -> Any:
        if name == "google":
            return self.google
        if name == "microsoft":
            return self.microsoft
        if name == "yandex":
            return self.yandex_provider(profile_id)
        raise KeyError(name)

    def yandex_provider(self, profile_id: int | None) -> YandexCalDAVProvider:
        credentials = self.store.get_yandex_credentials(profile_id)
        return YandexCalDAVProvider(
            YandexCredentials(
                username=str(credentials["username"]) if credentials else "",
                app_password=str(credentials["app_password"]) if credentials else "",
                base_url=str(credentials["base_url"]) if credentials else self.settings.yandex_caldav_base_url,
            )
        )

    def yandex_username(self, profile_id: int | None) -> str:
        credentials = self.store.get_yandex_credentials(profile_id)
        return str(credentials["username"]) if credentials else ""

    def require_team_manager(self, payload: dict[str, Any]) -> None:
        actor_profile_id = payload.get("actor_profile_id")
        if not actor_profile_id:
            raise PermissionError("Для управления командами выберите профиль менеджера или руководителя")
        profile = self.profile_by_id(int(actor_profile_id))
        if not self.profile_can_manage_teams(profile):
            raise PermissionError("Управление командами доступно только менеджеру или руководителю")

    def require_leader(self, payload: dict[str, Any]) -> None:
        actor_profile_id = payload.get("actor_profile_id")
        profile = self.profile_by_id(int(actor_profile_id)) if actor_profile_id else None
        if not profile or profile.get("role") != "leader":
            raise PermissionError("Это действие доступно только руководителю")

    def profile_by_id(self, profile_id: int) -> dict[str, Any] | None:
        for profile in self.profiles():
            if int(profile["id"]) == profile_id:
                return profile
        return None

    def profile_can_manage_teams(self, profile: dict[str, Any] | None) -> bool:
        return bool(profile and profile.get("role") in TEAM_MANAGER_ROLES)

    def role_for_new_profile(self, payload: dict[str, Any]) -> str:
        if self.store.count_profiles() == 0:
            return "leader"
        requested = normalize_role(str(payload.get("role") or "developer"))
        if requested == "developer":
            return "developer"
        actor_profile_id = payload.get("actor_profile_id")
        actor = self.profile_by_id(int(actor_profile_id)) if actor_profile_id else None
        return requested if actor and actor.get("role") == "leader" else "developer"


def required(payload: dict[str, Any], key: str) -> str:
    value = str(payload.get(key) or "").strip()
    if not value:
        raise ValueError(f"Missing required field: {key}")
    return value


def normalize_role(role: str) -> str:
    normalized = role.strip().lower()
    if normalized not in ROLES:
        raise ValueError(f"Unknown role: {role}")
    return normalized


def normalize_login(login: str) -> str:
    normalized = login.strip().lower()
    if len(normalized) < 3:
        raise ValueError("Login must contain at least 3 characters")
    return normalized


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        PASSWORD_ITERATIONS,
    ).hex()
    return salt, digest


def verify_password(password: str, salt: str, expected_hash: str) -> bool:
    _, actual_hash = hash_password(password, salt)
    return hmac.compare_digest(actual_hash, expected_hash)


def guess_email(provider: str, calendar_id: str, yandex_username: str) -> str:
    if provider == "google" and "@" in calendar_id:
        return calendar_id
    if provider == "yandex":
        return yandex_username
    return ""


def is_bridge_event(event: Event) -> bool:
    if event.title.startswith("CalendarBridge:"):
        return True
    raw = event.raw or {}
    description = str(raw.get("description") or raw.get("DESCRIPTION") or "")
    return "CalendarBridge-Sync:" in description


def mirror_payload(team: dict[str, Any], source: dict[str, Any], event: Event) -> dict[str, str]:
    owner = source.get("profile_name") or source["display_name"]
    description = [
        "CalendarBridge-Sync:",
        f"team_id={team['id']}",
        f"team={team['name']}",
        f"source_profile_id={source.get('profile_id', '')}",
        f"source_profile={owner}",
        f"source_account_id={source['id']}",
        f"source_account={source['display_name']}",
        f"source_provider={source['provider']}",
        f"source_calendar_id={source['calendar_id']}",
        f"source_event_id={event.id}",
    ]
    if event.url:
        description.append(f"source_url={event.url}")
    return {
        "title": f"CalendarBridge: {owner} - {event.title}",
        "start": event.start,
        "end": event.end,
        "location": event.location,
        "description": "\n".join(description),
    }


def event_hash(payload: dict[str, str]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def source_display(account: dict[str, Any]) -> str:
    owner = account.get("profile_name")
    if owner:
        return f"{owner} / {account['display_name']}"
    return account["display_name"]
