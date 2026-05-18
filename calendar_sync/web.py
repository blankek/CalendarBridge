from __future__ import annotations

import json
import mimetypes
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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
                self.send_json(APP.status())
            elif parsed.path == "/api/events":
                query = urllib.parse.parse_qs(parsed.query)
                events, errors = APP.events(
                    first(query.get("from")),
                    first(query.get("to")),
                )
                self.send_json(
                    {
                        "events": [event.__dict__ for event in events],
                        "errors": errors,
                    }
                )
            elif parsed.path.startswith("/auth/") and parsed.path.endswith("/start"):
                provider_name = parsed.path.split("/")[2]
                self.start_oauth(provider_name)
            elif parsed.path.startswith("/auth/") and parsed.path.endswith("/callback"):
                provider_name = parsed.path.split("/")[2]
                self.finish_oauth(provider_name, parsed.query)
            elif parsed.path.startswith("/connect/"):
                provider_name = parsed.path.split("/")[2]
                self.connect_provider(provider_name)
            elif parsed.path.startswith("/disconnect/"):
                provider_name = parsed.path.split("/")[2]
                self.disconnect_provider(provider_name)
            else:
                self.send_error(404)
        except Exception as exc:  # noqa: BLE001 - local dev server should show actionable errors.
            self.send_json({"error": str(exc)}, status=500)

    def start_oauth(self, provider_name: str) -> None:
        provider = APP.oauth_provider(provider_name)
        if not provider.configured:
            self.send_json({"error": f"{provider_name} OAuth is not configured"}, status=400)
            return
        verifier = pkce_verifier()
        state = APP.store.create_state(provider_name, verifier)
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
        state_data = APP.store.consume_state(state)
        if not state_data or state_data[0] != provider_name:
            self.send_json({"error": "Invalid or expired OAuth state"}, status=400)
            return
        provider = APP.oauth_provider(provider_name)
        token = provider.exchange_code(code, state_data[1])
        APP.store.save_token(provider_name, token)
        self.redirect("/")

    def connect_provider(self, provider_name: str) -> None:
        if provider_name != "yandex":
            self.redirect(f"/auth/{provider_name}/start")
            return
        APP.reload_config()
        APP.store.set_provider_disabled("yandex", False)
        self.redirect("/")

    def disconnect_provider(self, provider_name: str) -> None:
        if provider_name == "yandex":
            APP.store.set_provider_disabled("yandex", True)
        else:
            APP.store.delete_token(provider_name)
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
        <p>Google, Outlook и Yandex в одном локальном календарном окне.</p>
      </div>
      <button id="refresh" title="Загрузить события заново">Обновить события</button>
    </section>
    <section class="providers" id="providers"></section>
    <section class="toolbar">
      <label>С <input id="from" type="datetime-local"></label>
      <label>По <input id="to" type="datetime-local"></label>
    </section>
    <section id="errors" class="errors"></section>
    <section id="events" class="events"></section>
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
