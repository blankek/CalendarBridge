from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import Body, Cookie, Depends, FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.wsgi import WSGIMiddleware

from .app import CalendarSyncApp
from .config import ROOT, get_settings
from .oauth import pkce_verifier


APP = CalendarSyncApp(get_settings())
STATIC_DIR = ROOT / "static"
SESSION_COOKIE = "calendarbridge_session"
SESSION_MAX_AGE = 7 * 24 * 60 * 60

WEB_APP = FastAPI(title="CalendarBridge API")
WEB_APP.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def mount_django_admin() -> bool:
    try:
        import django
        from django.contrib.admin import __file__ as admin_file
        from django.core.wsgi import get_wsgi_application
    except ImportError:
        return False

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "calendar_sync.django_admin.settings")
    django.setup()
    admin_static = Path(admin_file).resolve().parent / "static"
    WEB_APP.mount("/admin-static", StaticFiles(directory=admin_static), name="django-admin-static")
    WEB_APP.mount("/admin", WSGIMiddleware(get_wsgi_application()))
    return True


DJANGO_ADMIN_ENABLED = mount_django_admin()


@WEB_APP.exception_handler(PermissionError)
async def permission_error_handler(_: Request, exc: PermissionError) -> JSONResponse:
    return JSONResponse({"error": str(exc)}, status_code=403)


@WEB_APP.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse({"error": str(exc)}, status_code=400)


def session_token(token: str | None = Cookie(default=None, alias=SESSION_COOKIE)) -> str | None:
    return token


def current_user(token: str | None = Depends(session_token)) -> dict[str, Any]:
    user = APP.current_user(token)
    if not user:
        raise PermissionError("Authentication required")
    return user


def profile_id_for_user(
    user: dict[str, Any],
    requested_profile_id: object | None = None,
    allow_leader_choice: bool = False,
) -> int:
    own_profile_id = int(user["profile_id"])
    requested = first_value(requested_profile_id)
    if not requested:
        return own_profile_id
    profile = user.get("profile") or {}
    if allow_leader_choice and profile.get("role") == "leader":
        return int(requested)
    return own_profile_id


@WEB_APP.get("/", response_class=HTMLResponse)
def index() -> str:
    return index_html()


@WEB_APP.get("/api/me")
def me(token: str | None = Depends(session_token)) -> Any:
    user = APP.current_user(token)
    if not user:
        return JSONResponse({"user": None}, status_code=401)
    return {"user": user}


@WEB_APP.post("/api/register")
def register(payload: dict[str, Any] | None = Body(default=None)) -> JSONResponse:
    result = APP.register_user(payload or {})
    response = JSONResponse({"user": result["user"]}, status_code=201)
    set_session_cookie(response, result["session_token"])
    return response


@WEB_APP.post("/api/login")
def login(payload: dict[str, Any] | None = Body(default=None)) -> JSONResponse:
    result = APP.login_user(payload or {})
    response = JSONResponse({"user": result["user"]})
    set_session_cookie(response, result["session_token"])
    return response


@WEB_APP.post("/api/logout")
def logout(token: str | None = Depends(session_token)) -> JSONResponse:
    APP.logout_user(token)
    response = JSONResponse({"ok": True})
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@WEB_APP.get("/api/status")
def status(
    profile_id: int | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    return APP.status(profile_id_for_user(user, profile_id))


@WEB_APP.get("/api/events")
def events(
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = Query(default=None),
    team_id: int | None = Query(default=None),
    profile_id: int | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    viewer_profile_id = profile_id_for_user(user, profile_id)
    loaded_events, errors = APP.events(from_, to, team_id, viewer_profile_id)
    return {
        "events": [event.__dict__ for event in loaded_events],
        "errors": errors,
    }


@WEB_APP.get("/api/profiles")
def profiles(_: dict[str, Any] = Depends(current_user)) -> list[dict[str, Any]]:
    return APP.profiles()


@WEB_APP.get("/api/accounts")
def accounts(
    profile_id: int | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> list[dict[str, Any]]:
    selected_profile_id = profile_id_for_user(user, profile_id, allow_leader_choice=True)
    return APP.accounts(selected_profile_id) if selected_profile_id else APP.accounts()


@WEB_APP.get("/api/teams")
def teams(
    profile_id: int | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> list[dict[str, Any]]:
    return APP.teams_for_profile(profile_id_for_user(user, profile_id))


@WEB_APP.get("/api/sync-plan")
def sync_plan(_: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return APP.sync_plan()


@WEB_APP.post("/api/profiles")
def create_profile(
    payload: dict[str, Any] | None = Body(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = dict(payload or {})
    data["actor_profile_id"] = user["profile_id"]
    profile_id = APP.create_profile(data)
    return {"id": profile_id, "profiles": APP.profiles()}


@WEB_APP.post("/api/profiles/{profile_id}/role")
def update_profile_role(
    profile_id: int,
    payload: dict[str, Any] | None = Body(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = dict(payload or {})
    data["actor_profile_id"] = user["profile_id"]
    APP.update_profile_role(profile_id, data)
    return {"profiles": APP.profiles(), "teams": APP.teams(), "sync_plan": APP.sync_plan()}


@WEB_APP.post("/api/accounts")
def create_account(
    payload: dict[str, Any] | None = Body(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = dict(payload or {})
    data["profile_id"] = profile_id_for_user(user, data.get("profile_id"), allow_leader_choice=True)
    account_id = APP.create_account(data)
    return {"id": account_id, "accounts": APP.accounts()}


@WEB_APP.post("/api/yandex-credentials")
def save_yandex_credentials(
    payload: dict[str, Any] | None = Body(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = dict(payload or {})
    data["profile_id"] = profile_id_for_user(user, data.get("profile_id"), allow_leader_choice=True)
    APP.save_yandex_credentials(data)
    profile_id = int(data["profile_id"]) if data.get("profile_id") else None
    return {
        "status": APP.status(profile_id),
        "profiles": APP.profiles(),
        "accounts": APP.accounts(),
        "sync_plan": APP.sync_plan(),
    }


@WEB_APP.post("/api/accounts/discover")
def discover_accounts(
    payload: dict[str, Any] | None = Body(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = dict(payload or {})
    profile_id = profile_id_for_user(user, data.get("profile_id"), allow_leader_choice=True)
    imported, errors = APP.discover_accounts(profile_id)
    return {"imported": imported, "errors": errors, "accounts": APP.accounts(), "profiles": APP.profiles()}


@WEB_APP.post("/api/sync")
def run_sync(
    payload: dict[str, Any] | None = Body(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = payload or {}
    return APP.run_sync(first_value(data.get("from")), first_value(data.get("to")), actor_profile_id=user["profile_id"])


@WEB_APP.post("/api/accounts/{account_id}/enabled")
def set_account_enabled(
    account_id: int,
    payload: dict[str, Any] | None = Body(default=None),
    _: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = payload or {}
    APP.set_account_enabled(account_id, bool(data.get("enabled")))
    return {"accounts": APP.accounts(), "sync_plan": APP.sync_plan()}


@WEB_APP.post("/api/teams")
def create_team(
    payload: dict[str, Any] | None = Body(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = dict(payload or {})
    data["actor_profile_id"] = user["profile_id"]
    team_id = APP.create_team(data)
    return {"id": team_id, "teams": APP.teams()}


@WEB_APP.post("/api/teams/{team_id}/members")
def add_team_profile(
    team_id: int,
    payload: dict[str, Any] | None = Body(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    data = dict(payload or {})
    data["actor_profile_id"] = user["profile_id"]
    APP.add_team_profile(team_id, int(data["profile_id"]), data)
    return {"teams": APP.teams(), "sync_plan": APP.sync_plan()}


@WEB_APP.delete("/api/accounts/{account_id}")
def delete_account(account_id: int, _: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    APP.delete_account(account_id)
    return {"accounts": APP.accounts(), "teams": APP.teams(), "sync_plan": APP.sync_plan()}


@WEB_APP.delete("/api/profiles/{profile_id}")
def delete_profile(profile_id: int, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    APP.delete_profile(profile_id, {"actor_profile_id": user["profile_id"]})
    return {"profiles": APP.profiles(), "accounts": APP.accounts(), "teams": APP.teams(), "sync_plan": APP.sync_plan()}


@WEB_APP.delete("/api/teams/{team_id}")
def delete_team(team_id: int, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    APP.delete_team(team_id, {"actor_profile_id": user["profile_id"]})
    return {"teams": APP.teams(), "sync_plan": APP.sync_plan()}


@WEB_APP.delete("/api/teams/{team_id}/members/{profile_id}")
def remove_team_profile(
    team_id: int,
    profile_id: int,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    APP.remove_team_profile(team_id, profile_id, {"actor_profile_id": user["profile_id"]})
    return {"teams": APP.teams(), "sync_plan": APP.sync_plan()}


@WEB_APP.get("/auth/{provider_name}/start")
def start_oauth(
    provider_name: str,
    profile_id: int | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> RedirectResponse:
    provider = APP.oauth_provider(provider_name)
    if not provider.configured:
        raise ValueError(f"{provider_name} OAuth is not configured")
    selected_profile_id = profile_id_for_user(user, profile_id)
    verifier = pkce_verifier()
    state = APP.create_oauth_state(provider_name, verifier, selected_profile_id)
    return RedirectResponse(provider.authorization_url(state, verifier))


@WEB_APP.get("/auth/{provider_name}/callback")
def finish_oauth(provider_name: str, request: Request) -> Any:
    query = request.query_params
    if "error" in query:
        return HTMLResponse(f"<h1>OAuth error</h1><pre>{html_escape(query.get('error', ''))}</pre>")
    code = query.get("code")
    state = query.get("state")
    if not code or not state:
        return JSONResponse({"error": "Missing code or state"}, status_code=400)
    state_data = APP.consume_oauth_state(state)
    if not state_data or state_data[0] != provider_name:
        return JSONResponse({"error": "Invalid or expired OAuth state"}, status_code=400)
    provider = APP.oauth_provider(provider_name)
    token = provider.exchange_code(code, state_data[1])
    APP.save_oauth_token(provider_name, token, state_data[2])
    try:
        APP.discover_accounts(state_data[2])
    except Exception:
        pass
    return RedirectResponse("/")


@WEB_APP.get("/disconnect/{provider_name}")
def disconnect_provider(
    provider_name: str,
    profile_id: int | None = Query(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> RedirectResponse:
    selected_profile_id = profile_id_for_user(user, profile_id)
    if provider_name == "yandex":
        APP.delete_yandex_credentials(selected_profile_id)
    else:
        APP.delete_oauth_token(provider_name, selected_profile_id)
    return RedirectResponse("/")


def set_session_cookie(response: JSONResponse, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_MAX_AGE,
        path="/",
        httponly=True,
        samesite="lax",
    )


def first_value(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        return str(value[0]) if value else None
    return str(value)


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
  <section id="auth-view" class="auth-shell hidden">
    <div class="auth-card">
      <h1>Calendar Sync</h1>
      <p>Войдите или зарегистрируйтесь, чтобы открыть личный профиль календарей.</p>
      <div class="auth-choice">
        <button id="auth-login-open" class="primary" type="button">Войти</button>
        <button id="auth-register-open" type="button">Зарегистрироваться</button>
      </div>
      <div class="auth-forms">
        <form id="login-form" class="auth-form hidden">
          <h2>Вход</h2>
          <input name="login" placeholder="Логин" autocomplete="username" required>
          <input name="password" type="password" placeholder="Пароль" autocomplete="current-password" required>
          <button type="submit" class="primary">Войти</button>
        </form>
        <form id="register-form" class="auth-form hidden">
          <h2>Регистрация</h2>
          <input name="login" placeholder="Логин" autocomplete="username" required>
          <input name="password" type="password" placeholder="Пароль" autocomplete="new-password" required>
          <button type="submit" class="primary">Создать аккаунт</button>
        </form>
      </div>
      <div id="auth-message" class="errors"></div>
    </div>
  </section>
  <main id="app-shell" class="layout hidden">
    <section class="topbar">
      <div>
        <h1>Calendar Sync</h1>
        <p>Расписание команды из Google, Outlook и Yandex календарей.</p>
      </div>
      <div class="actions">
        <button id="profile-open" class="primary" title="Открыть профиль">Профиль</button>
        <button id="sync-now" title="Скопировать события между календарями команды">Синхронизировать</button>
        <button id="refresh" title="Загрузить события заново">Обновить события</button>
        <button id="logout" title="Выйти из профиля">Выйти</button>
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
    import uvicorn

    settings = APP.settings
    print(f"Calendar Sync running at {settings.base_url}")
    uvicorn.run(WEB_APP, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
