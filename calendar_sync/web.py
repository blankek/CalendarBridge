from __future__ import annotations

import json
import mimetypes
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .app import CalendarSyncApp
from .config import ROOT, get_settings
from .oauth import pkce_verifier


APP = CalendarSyncApp(get_settings())
STATIC_DIR = ROOT / "static"


class Handler(BaseHTTPRequestHandler):
    server_version = "CalendarSyncStarter/0.1"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        try:
            if parsed.path == "/":
                self.send_html(index_html())
            elif parsed.path.startswith("/static/"):
                self.send_static(parsed.path.removeprefix("/static/"))
            elif parsed.path == "/api/status":
                query = urllib.parse.parse_qs(parsed.query)
                profile_id = first(query.get("profile_id"))
                self.send_json(APP.status(int(profile_id)) if profile_id else APP.status())
            elif parsed.path == "/api/events":
                query = urllib.parse.parse_qs(parsed.query)
                team_id = first(query.get("team_id"))
                profile_id = first(query.get("profile_id"))
                events, errors = APP.events(
                    first(query.get("from")),
                    first(query.get("to")),
                    int(team_id) if team_id else None,
                    int(profile_id) if profile_id else None,
                )
                self.send_json(
                    {
                        "events": [event.__dict__ for event in events],
                        "errors": errors,
                    }
                )
            elif parsed.path == "/api/profiles":
                self.send_json(APP.profiles())
            elif parsed.path == "/api/accounts":
                query = urllib.parse.parse_qs(parsed.query)
                profile_id = first(query.get("profile_id"))
                self.send_json(APP.accounts(int(profile_id)) if profile_id else APP.accounts())
            elif parsed.path == "/api/teams":
                query = urllib.parse.parse_qs(parsed.query)
                profile_id = first(query.get("profile_id"))
                self.send_json(APP.teams_for_profile(int(profile_id)) if profile_id else APP.teams())
            elif parsed.path == "/api/sync-plan":
                self.send_json(APP.sync_plan())
            elif parsed.path.startswith("/auth/") and parsed.path.endswith("/start"):
                provider_name = parsed.path.split("/")[2]
                query = urllib.parse.parse_qs(parsed.query)
                profile_id = first(query.get("profile_id"))
                self.start_oauth(provider_name, int(profile_id) if profile_id else None)
            elif parsed.path.startswith("/auth/") and parsed.path.endswith("/callback"):
                provider_name = parsed.path.split("/")[2]
                self.finish_oauth(provider_name, parsed.query)
            elif parsed.path.startswith("/disconnect/"):
                provider_name = parsed.path.split("/")[2]
                query = urllib.parse.parse_qs(parsed.query)
                profile_id = first(query.get("profile_id"))
                self.disconnect_provider(provider_name, int(profile_id) if profile_id else None)
            else:
                self.send_error(404)
        except Exception as exc:  # noqa: BLE001 - local dev server should show actionable errors.
            self.send_json({"error": str(exc)}, status=403 if isinstance(exc, PermissionError) else 500)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        try:
            payload = self.read_json()
            if parsed.path == "/api/profiles":
                profile_id = APP.create_profile(payload)
                self.send_json({"id": profile_id, "profiles": APP.profiles()}, status=201)
            elif parsed.path.startswith("/api/profiles/") and parsed.path.endswith("/role"):
                profile_id = int(parsed.path.split("/")[3])
                APP.update_profile_role(profile_id, payload)
                self.send_json({"profiles": APP.profiles(), "teams": APP.teams(), "sync_plan": APP.sync_plan()})
            elif parsed.path == "/api/accounts":
                account_id = APP.create_account(payload)
                self.send_json({"id": account_id, "accounts": APP.accounts()}, status=201)
            elif parsed.path == "/api/yandex-credentials":
                APP.save_yandex_credentials(payload)
                profile_id = int(payload["profile_id"]) if payload.get("profile_id") else None
                self.send_json(
                    {
                        "status": APP.status(profile_id),
                        "profiles": APP.profiles(),
                        "accounts": APP.accounts(),
                        "sync_plan": APP.sync_plan(),
                    }
                )
            elif parsed.path == "/api/accounts/discover":
                profile_id = int(payload["profile_id"]) if payload.get("profile_id") else None
                imported, errors = APP.discover_accounts(profile_id)
                self.send_json({"imported": imported, "errors": errors, "accounts": APP.accounts(), "profiles": APP.profiles()})
            elif parsed.path == "/api/sync":
                actor_profile_id = int(payload["actor_profile_id"]) if payload.get("actor_profile_id") else None
                self.send_json(APP.run_sync(first_value(payload.get("from")), first_value(payload.get("to")), actor_profile_id=actor_profile_id))
            elif parsed.path.startswith("/api/accounts/") and parsed.path.endswith("/enabled"):
                account_id = int(parsed.path.split("/")[3])
                APP.set_account_enabled(account_id, bool(payload.get("enabled")))
                self.send_json({"accounts": APP.accounts(), "sync_plan": APP.sync_plan()})
            elif parsed.path == "/api/teams":
                team_id = APP.create_team(payload)
                self.send_json({"id": team_id, "teams": APP.teams()}, status=201)
            elif parsed.path.startswith("/api/teams/") and parsed.path.endswith("/members"):
                team_id = int(parsed.path.split("/")[3])
                APP.add_team_profile(team_id, int(payload["profile_id"]), payload)
                self.send_json({"teams": APP.teams(), "sync_plan": APP.sync_plan()})
            else:
                self.send_error(404)
        except Exception as exc:  # noqa: BLE001 - local dev server should show actionable errors.
            self.send_json({"error": str(exc)}, status=403 if isinstance(exc, PermissionError) else 500)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        try:
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 3 and parts[:2] == ["api", "accounts"]:
                APP.delete_account(int(parts[2]))
                self.send_json({"accounts": APP.accounts(), "teams": APP.teams(), "sync_plan": APP.sync_plan()})
            elif len(parts) == 3 and parts[:2] == ["api", "profiles"]:
                APP.delete_profile(int(parts[2]), query_payload(parsed))
                self.send_json({"profiles": APP.profiles(), "accounts": APP.accounts(), "teams": APP.teams(), "sync_plan": APP.sync_plan()})
            elif len(parts) == 3 and parts[:2] == ["api", "teams"]:
                APP.delete_team(int(parts[2]), query_payload(parsed))
                self.send_json({"teams": APP.teams(), "sync_plan": APP.sync_plan()})
            elif len(parts) == 5 and parts[:2] == ["api", "teams"] and parts[3] == "members":
                APP.remove_team_profile(int(parts[2]), int(parts[4]), query_payload(parsed))
                self.send_json({"teams": APP.teams(), "sync_plan": APP.sync_plan()})
            else:
                self.send_error(404)
        except Exception as exc:  # noqa: BLE001 - local dev server should show actionable errors.
            self.send_json({"error": str(exc)}, status=403 if isinstance(exc, PermissionError) else 500)

    def start_oauth(self, provider_name: str, profile_id: int | None = None) -> None:
        provider = APP.oauth_provider(provider_name)
        if not provider.configured:
            self.send_json({"error": f"{provider_name} OAuth is not configured"}, status=400)
            return
        if profile_id is None:
            self.send_json({"error": "Select a profile before connecting a calendar provider"}, status=400)
            return
        verifier = pkce_verifier()
        state = APP.create_oauth_state(provider_name, verifier, profile_id)
        self.redirect(provider.authorization_url(state, verifier))

    def finish_oauth(self, provider_name: str, raw_query: str) -> None:
        query = urllib.parse.parse_qs(raw_query)
        if "error" in query:
            self.send_html(f"<h1>OAuth error</h1><pre>{html_escape(first(query['error']) or '')}</pre>")
            return
        code = first(query.get("code"))
        state = first(query.get("state"))
        if not code or not state:
            self.send_json({"error": "Missing code or state"}, status=400)
            return
        state_data = APP.consume_oauth_state(state)
        if not state_data or state_data[0] != provider_name:
            self.send_json({"error": "Invalid or expired OAuth state"}, status=400)
            return
        provider = APP.oauth_provider(provider_name)
        token = provider.exchange_code(code, state_data[1])
        APP.save_oauth_token(provider_name, token, state_data[2])
        try:
            APP.discover_accounts(state_data[2])
        except Exception:
            pass
        self.redirect("/")

    def disconnect_provider(self, provider_name: str, profile_id: int | None = None) -> None:
        if provider_name == "yandex":
            APP.delete_yandex_credentials(profile_id)
        else:
            APP.delete_oauth_token(provider_name, profile_id)
        self.redirect("/")

    def send_static(self, name: str) -> None:
        path = (STATIC_DIR / name).resolve()
        if not str(path).startswith(str(STATIC_DIR.resolve())) or not path.exists():
            self.send_error(404)
            return
        body = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, payload: object, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def send_html(self, body: str, status: int = 200) -> None:
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.end_headers()


def first(values: list[str] | None) -> str | None:
    return values[0] if values else None


def first_value(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        return str(value[0]) if value else None
    return str(value)


def query_payload(parsed: urllib.parse.ParseResult) -> dict[str, Any]:
    query = urllib.parse.parse_qs(parsed.query)
    actor_profile_id = first(query.get("actor_profile_id"))
    return {"actor_profile_id": actor_profile_id}


def html_escape(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def index_html() -> str:
    return """<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Calendar Sync</title>
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <main class="layout">
    <section class="topbar">
      <div>
        <h1>Calendar Sync</h1>
        <p>Расписание команды из Google, Outlook и Yandex календарей.</p>
      </div>
      <div class="actions">
        <button id="profile-open" class="primary" title="Открыть профиль">Профиль</button>
        <button id="sync-now" title="Скопировать события между календарями команды">Синхронизировать</button>
        <button id="refresh" title="Загрузить события заново">Обновить события</button>
      </div>
    </section>
    <section class="schedule-shell">
      <div class="schedule-head">
        <div>
          <h2>Расписание</h2>
          <div id="schedule-range" class="source"></div>
          <label class="schedule-team">Команда <select id="schedule-team"></select></label>
        </div>
        <section class="toolbar">
          <label>С <input id="from" type="datetime-local"></label>
          <label>По <input id="to" type="datetime-local"></label>
        </section>
      </div>
      <section id="errors" class="errors"></section>
      <section id="events" class="schedule"></section>
    </section>
    <aside id="profile-panel" class="profile-panel hidden">
      <div class="panel">
        <div class="panel-head">
          <div>
            <h2>Профиль</h2>
            <div id="access-note" class="source"></div>
          </div>
          <button id="profile-close" title="Закрыть">Закрыть</button>
        </div>
        <section class="providers" id="providers"></section>
        <nav class="tabs">
          <button class="tab active" data-tab="profile">Пользователь</button>
          <button class="tab" data-tab="calendars">Календари</button>
          <button class="tab" data-tab="teams">Команды</button>
          <button class="tab leader-only" data-tab="overview">Обзор</button>
        </nav>
        <section id="profile-view" class="view">
          <form id="profile-form" class="form-grid">
            <input name="display_name" placeholder="Имя пользователя" required>
            <input name="email" placeholder="Email">
            <select name="role" class="leader-only">
              <option value="developer">Разработчик</option>
              <option value="manager">Менеджер</option>
              <option value="leader">Руководитель</option>
            </select>
            <button type="submit" class="primary">Создать профиль</button>
          </form>
          <section id="profiles" class="list"></section>
        </section>
        <section id="calendars-view" class="view hidden">
          <div class="panel-head">
            <h2>Календари выбранного профиля</h2>
            <div class="actions">
              <select id="profile-select"></select>
              <button id="discover-accounts">Импортировать подключенные календари</button>
            </div>
          </div>
          <form id="account-form" class="form-grid">
            <input name="display_name" placeholder="Название календаря в профиле" required>
            <select name="provider" required>
              <option value="google">Google</option>
              <option value="microsoft">Outlook</option>
              <option value="yandex">Yandex</option>
            </select>
            <input name="email" placeholder="Email">
            <input name="calendar_id" placeholder="Calendar ID" required>
            <input name="calendar_name" placeholder="Название календаря">
            <button type="submit" class="primary">Добавить календарь</button>
          </form>
          <section id="accounts" class="list"></section>
        </section>
        <section id="teams-view" class="view hidden">
          <div class="panel-head">
            <h2>Команды</h2>
          </div>
          <form id="team-form" class="form-grid">
            <input name="name" placeholder="Название команды" required>
            <input name="description" placeholder="Описание">
            <button type="submit" class="primary">Создать команду</button>
          </form>
          <section id="teams" class="list"></section>
          <section id="sync-plan" class="sync-plan"></section>
        </section>
        <section id="overview-view" class="view hidden">
          <div class="panel-head">
            <h2>Администрирование</h2>
          </div>
          <section id="leader-overview" class="list"></section>
        </section>
      </div>
    </aside>
  </main>
  <script src="/static/app.js"></script>
</body>
</html>"""


def main() -> None:
    settings = APP.settings
    server = ThreadingHTTPServer((settings.host, settings.port), Handler)
    print(f"Calendar Sync running at {settings.base_url}")
    server.serve_forever()


if __name__ == "__main__":
    main()
