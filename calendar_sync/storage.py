from __future__ import annotations

import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator
from typing import Any


class TokenStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS oauth_tokens (
                    provider TEXT PRIMARY KEY,
                    token_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS oauth_states (
                    state TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    profile_id INTEGER,
                    code_verifier TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            state_columns = {row[1] for row in conn.execute("PRAGMA table_info(oauth_states)").fetchall()}
            if "profile_id" not in state_columns:
                conn.execute("ALTER TABLE oauth_states ADD COLUMN profile_id INTEGER")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS profile_oauth_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER NOT NULL,
                    provider TEXT NOT NULL,
                    token_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(profile_id, provider),
                    FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
                )
                """
            )
            self._migrate_profile_oauth_tokens_primary_key(conn)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS profile_yandex_credentials (
                    profile_id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL,
                    app_password TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    display_name TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    login TEXT NOT NULL UNIQUE,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    profile_id INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                "UPDATE profiles SET role = 'developer' WHERE role = '' OR role NOT IN ('developer', 'manager', 'leader')"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER,
                    display_name TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    calendar_id TEXT NOT NULL,
                    calendar_name TEXT NOT NULL DEFAULT '',
                    color TEXT,
                    writable INTEGER NOT NULL DEFAULT 1,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(profile_id, provider, calendar_id)
                )
                """
            )
            account_columns = {row[1] for row in conn.execute("PRAGMA table_info(accounts)").fetchall()}
            if "profile_id" not in account_columns:
                conn.execute("ALTER TABLE accounts ADD COLUMN profile_id INTEGER")
            if "writable" not in account_columns:
                conn.execute("ALTER TABLE accounts ADD COLUMN writable INTEGER NOT NULL DEFAULT 1")
            self._migrate_accounts_unique_scope(conn)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS teams (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS team_members (
                    team_id INTEGER NOT NULL,
                    account_id INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY(team_id, account_id),
                    FOREIGN KEY(team_id) REFERENCES teams(id) ON DELETE CASCADE,
                    FOREIGN KEY(account_id) REFERENCES accounts(id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS team_profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    team_id INTEGER NOT NULL,
                    profile_id INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    UNIQUE(team_id, profile_id),
                    FOREIGN KEY(team_id) REFERENCES teams(id) ON DELETE CASCADE,
                    FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
                )
                """
            )
            self._migrate_team_profiles_primary_key(conn)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_mirrors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    team_id INTEGER NOT NULL,
                    source_account_id INTEGER NOT NULL,
                    target_account_id INTEGER NOT NULL,
                    source_provider TEXT NOT NULL,
                    source_calendar_id TEXT NOT NULL,
                    source_event_id TEXT NOT NULL,
                    target_provider TEXT NOT NULL,
                    target_calendar_id TEXT NOT NULL,
                    target_event_id TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(team_id, source_account_id, target_account_id, source_event_id)
                )
                """
            )

    def _migrate_accounts_unique_scope(self, conn: sqlite3.Connection) -> None:
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'accounts'").fetchone()
        table_sql = str(row[0] if row else "")
        if "UNIQUE(profile_id, provider, calendar_id)" in table_sql:
            return
        conn.execute("ALTER TABLE accounts RENAME TO accounts_old")
        conn.execute(
            """
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER,
                display_name TEXT NOT NULL,
                provider TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                calendar_id TEXT NOT NULL,
                calendar_name TEXT NOT NULL DEFAULT '',
                color TEXT,
                writable INTEGER NOT NULL DEFAULT 1,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(profile_id, provider, calendar_id)
            )
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO accounts(
                id, profile_id, display_name, provider, email, calendar_id,
                calendar_name, color, writable, enabled, created_at, updated_at
            )
            SELECT id, profile_id, display_name, provider, email, calendar_id,
                   calendar_name, color, writable, enabled, created_at, updated_at
            FROM accounts_old
            ORDER BY id
            """
        )
        conn.execute("DROP TABLE accounts_old")

    def _migrate_profile_oauth_tokens_primary_key(self, conn: sqlite3.Connection) -> None:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(profile_oauth_tokens)").fetchall()}
        if "id" in columns:
            return
        conn.execute("ALTER TABLE profile_oauth_tokens RENAME TO profile_oauth_tokens_old")
        conn.execute(
            """
            CREATE TABLE profile_oauth_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                token_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(profile_id, provider),
                FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO profile_oauth_tokens(profile_id, provider, token_json, updated_at)
            SELECT profile_id, provider, token_json, updated_at
            FROM profile_oauth_tokens_old
            ORDER BY profile_id, provider
            """
        )
        conn.execute("DROP TABLE profile_oauth_tokens_old")

    def _migrate_team_profiles_primary_key(self, conn: sqlite3.Connection) -> None:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(team_profiles)").fetchall()}
        if "id" in columns:
            return
        conn.execute("ALTER TABLE team_profiles RENAME TO team_profiles_old")
        conn.execute(
            """
            CREATE TABLE team_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team_id INTEGER NOT NULL,
                profile_id INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                UNIQUE(team_id, profile_id),
                FOREIGN KEY(team_id) REFERENCES teams(id) ON DELETE CASCADE,
                FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO team_profiles(team_id, profile_id, created_at)
            SELECT team_id, profile_id, created_at
            FROM team_profiles_old
            ORDER BY team_id, profile_id
            """
        )
        conn.execute("DROP TABLE team_profiles_old")

    def create_profile(self, display_name: str, email: str = "", role: str = "") -> int:
        now = int(time.time())
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO profiles(display_name, email, role, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (display_name, email, role, now, now),
            )
        return int(cur.lastrowid)

    def count_profiles(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()
        return int(row[0])

    def count_users(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
        return int(row[0])

    def count_profiles_by_role(self, role: str) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM profiles WHERE role = ?", (role,)).fetchone()
        return int(row[0])

    def update_profile_role(self, profile_id: int, role: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE profiles SET role = ?, updated_at = ? WHERE id = ?",
                (role, int(time.time()), profile_id),
            )

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            profiles = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT id, display_name, email, role, created_at, updated_at
                    FROM profiles
                    ORDER BY display_name COLLATE NOCASE
                    """
                ).fetchall()
            ]
            accounts = conn.execute(
                """
                SELECT id, profile_id, display_name, provider, email, calendar_id, calendar_name, color, writable, enabled
                FROM accounts
                WHERE profile_id IS NOT NULL
                ORDER BY provider, calendar_name COLLATE NOCASE
                """
            ).fetchall()
        accounts_by_profile: dict[int, list[dict[str, Any]]] = {}
        for row in accounts:
            item = dict(row)
            profile_id = int(item.pop("profile_id"))
            accounts_by_profile.setdefault(profile_id, []).append(item)
        for profile in profiles:
            profile["accounts"] = accounts_by_profile.get(int(profile["id"]), [])
        return profiles

    def delete_profile(self, profile_id: int) -> None:
        with self._connect() as conn:
            user_rows = conn.execute("SELECT id FROM users WHERE profile_id = ?", (profile_id,)).fetchall()
            for row in user_rows:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (int(row[0]),))
            conn.execute("DELETE FROM users WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM team_profiles WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM profile_yandex_credentials WHERE profile_id = ?", (profile_id,))
            conn.execute("UPDATE accounts SET profile_id = NULL, updated_at = ? WHERE profile_id = ?", (int(time.time()), profile_id))
            conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))

    def create_user(self, login: str, password_salt: str, password_hash: str, profile_id: int) -> int:
        now = int(time.time())
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO users(login, password_salt, password_hash, profile_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (login, password_salt, password_hash, profile_id, now, now),
            )
        return int(cur.lastrowid)

    def get_user_by_login(self, login: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT id, login, password_salt, password_hash, profile_id, created_at, updated_at
                FROM users
                WHERE lower(login) = lower(?)
                """,
                (login,),
            ).fetchone()
        return dict(row) if row else None

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT id, login, password_salt, password_hash, profile_id, created_at, updated_at
                FROM users
                WHERE id = ?
                """,
                (user_id,),
            ).fetchone()
        return dict(row) if row else None

    def create_session(self, user_id: int, ttl_seconds: int = 7 * 24 * 60 * 60) -> str:
        now = int(time.time())
        token = secrets.token_urlsafe(32)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions(token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (token, user_id, now, now + ttl_seconds),
            )
        return token

    def get_session(self, token: str) -> dict[str, Any] | None:
        now = int(time.time())
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            row = conn.execute(
                """
                SELECT token, user_id, created_at, expires_at
                FROM sessions
                WHERE token = ?
                """,
                (token,),
            ).fetchone()
        return dict(row) if row else None

    def delete_session(self, token: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def create_state(self, provider: str, code_verifier: str, profile_id: int | None = None) -> str:
        state = secrets.token_urlsafe(32)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO oauth_states(state, provider, profile_id, code_verifier, created_at) VALUES (?, ?, ?, ?, ?)",
                (state, provider, profile_id, code_verifier, int(time.time())),
            )
        return state

    def consume_state(self, state: str, max_age_seconds: int = 900) -> tuple[str, str, int | None] | None:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT provider, code_verifier, created_at, profile_id FROM oauth_states WHERE state = ?",
                (state,),
            ).fetchone()
            conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
        if not row:
            return None
        provider, code_verifier, created_at, profile_id = row
        if now - int(created_at) > max_age_seconds:
            return None
        return str(provider), str(code_verifier), int(profile_id) if profile_id is not None else None

    def save_token(self, provider: str, token: dict[str, Any], profile_id: int | None = None) -> None:
        stored = dict(token)
        if "expires_in" in stored and "expires_at" not in stored:
            stored["expires_at"] = int(time.time()) + int(stored.get("expires_in", 0))
        with self._connect() as conn:
            if profile_id is None:
                conn.execute(
                    """
                    INSERT INTO oauth_tokens(provider, token_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(provider) DO UPDATE SET token_json = excluded.token_json, updated_at = excluded.updated_at
                    """,
                    (provider, json.dumps(stored), int(time.time())),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO profile_oauth_tokens(profile_id, provider, token_json, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(profile_id, provider) DO UPDATE SET token_json = excluded.token_json, updated_at = excluded.updated_at
                    """,
                    (profile_id, provider, json.dumps(stored), int(time.time())),
                )

    def get_token(self, provider: str, profile_id: int | None = None) -> dict[str, Any] | None:
        with self._connect() as conn:
            if profile_id is None:
                row = conn.execute(
                    "SELECT token_json FROM oauth_tokens WHERE provider = ?",
                    (provider,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT token_json FROM profile_oauth_tokens WHERE profile_id = ? AND provider = ?",
                    (profile_id, provider),
                ).fetchone()
        if not row:
            return None
        return json.loads(row[0])

    def delete_token(self, provider: str, profile_id: int | None = None) -> None:
        with self._connect() as conn:
            if profile_id is None:
                conn.execute("DELETE FROM oauth_tokens WHERE provider = ?", (provider,))
            else:
                conn.execute("DELETE FROM profile_oauth_tokens WHERE profile_id = ? AND provider = ?", (profile_id, provider))

    def save_yandex_credentials(
        self,
        profile_id: int,
        username: str,
        app_password: str,
        base_url: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO profile_yandex_credentials(profile_id, username, app_password, base_url, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(profile_id) DO UPDATE SET
                    username = excluded.username,
                    app_password = excluded.app_password,
                    base_url = excluded.base_url,
                    updated_at = excluded.updated_at
                """,
                (profile_id, username, app_password, base_url, int(time.time())),
            )

    def get_yandex_credentials(self, profile_id: int | None) -> dict[str, Any] | None:
        if profile_id is None:
            return None
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT profile_id, username, app_password, base_url, updated_at
                FROM profile_yandex_credentials
                WHERE profile_id = ?
                """,
                (profile_id,),
            ).fetchone()
        return dict(row) if row else None

    def delete_yandex_credentials(self, profile_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM profile_yandex_credentials WHERE profile_id = ?", (profile_id,))

    def upsert_account(
        self,
        display_name: str,
        provider: str,
        calendar_id: str,
        calendar_name: str = "",
        email: str = "",
        color: str | None = None,
        profile_id: int | None = None,
        writable: bool = True,
    ) -> int:
        now = int(time.time())
        with self._connect() as conn:
            if profile_id is None:
                row = conn.execute(
                    "SELECT id FROM accounts WHERE profile_id IS NULL AND provider = ? AND calendar_id = ?",
                    (provider, calendar_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT id FROM accounts WHERE profile_id = ? AND provider = ? AND calendar_id = ?",
                    (profile_id, provider, calendar_id),
                ).fetchone()
                if row is None:
                    row = conn.execute(
                        "SELECT id FROM accounts WHERE profile_id IS NULL AND provider = ? AND calendar_id = ?",
                        (provider, calendar_id),
                    ).fetchone()
            if row:
                conn.execute(
                    """
                    UPDATE accounts
                    SET profile_id = ?, display_name = ?, email = ?, calendar_name = ?,
                        color = ?, writable = ?, enabled = 1, updated_at = ?
                    WHERE id = ?
                    """,
                    (profile_id, display_name, email, calendar_name, color, int(writable), now, int(row[0])),
                )
                return int(row[0])
            cur = conn.execute(
                """
                INSERT INTO accounts(profile_id, display_name, provider, email, calendar_id, calendar_name, color, writable, enabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (profile_id, display_name, provider, email, calendar_id, calendar_name, color, int(writable), now, now),
            )
        return int(cur.lastrowid)

    def create_account(
        self,
        display_name: str,
        provider: str,
        calendar_id: str,
        calendar_name: str = "",
        email: str = "",
        color: str | None = None,
        profile_id: int | None = None,
        writable: bool = True,
    ) -> int:
        return self.upsert_account(display_name, provider, calendar_id, calendar_name, email, color, profile_id, writable)

    def list_accounts(self, profile_id: int | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            if profile_id is None:
                rows = conn.execute(
                    """
                    SELECT a.id, a.profile_id, a.display_name, a.provider, a.email, a.calendar_id, a.calendar_name,
                           a.color, a.writable, a.enabled, a.created_at, a.updated_at, p.display_name AS profile_name
                    FROM accounts a
                    LEFT JOIN profiles p ON p.id = a.profile_id
                    ORDER BY COALESCE(p.display_name, a.display_name) COLLATE NOCASE, a.provider
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT a.id, a.profile_id, a.display_name, a.provider, a.email, a.calendar_id, a.calendar_name,
                           a.color, a.writable, a.enabled, a.created_at, a.updated_at, p.display_name AS profile_name
                    FROM accounts a
                    LEFT JOIN profiles p ON p.id = a.profile_id
                    WHERE a.profile_id = ?
                    ORDER BY a.provider, a.calendar_name COLLATE NOCASE
                    """,
                    (profile_id,),
                ).fetchall()
        return [dict(row) for row in rows]

    def token_profile_ids(self, provider: str) -> list[int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT profile_id FROM profile_oauth_tokens WHERE provider = ? ORDER BY profile_id",
                (provider,),
            ).fetchall()
        return [int(row[0]) for row in rows]

    def attach_orphan_accounts(self, provider: str, profile_id: int) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE accounts
                SET profile_id = ?, updated_at = ?
                WHERE provider = ? AND profile_id IS NULL
                """,
                (profile_id, int(time.time()), provider),
            )
        return int(cur.rowcount)

    def set_account_enabled(self, account_id: int, enabled: bool) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET enabled = ?, updated_at = ? WHERE id = ?",
                (int(enabled), int(time.time()), account_id),
            )

    def delete_account(self, account_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM team_members WHERE account_id = ?", (account_id,))
            conn.execute("DELETE FROM sync_mirrors WHERE source_account_id = ? OR target_account_id = ?", (account_id, account_id))
            conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))

    def create_team(self, name: str, description: str = "") -> int:
        now = int(time.time())
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO teams(name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (name, description, now, now),
            )
        return int(cur.lastrowid)

    def list_teams(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            teams = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT id, name, description, created_at, updated_at
                    FROM teams
                    ORDER BY name COLLATE NOCASE
                    """
                ).fetchall()
            ]
            members = conn.execute(
                """
                SELECT tp.team_id, p.id, p.display_name, p.email, p.role,
                       COUNT(a.id) AS account_count,
                       SUM(CASE WHEN a.enabled = 1 THEN 1 ELSE 0 END) AS active_account_count
                FROM team_profiles tp
                JOIN profiles p ON p.id = tp.profile_id
                LEFT JOIN accounts a ON a.profile_id = p.id
                GROUP BY tp.team_id, p.id, p.display_name, p.email, p.role
                ORDER BY p.display_name COLLATE NOCASE
                """
            ).fetchall()
        by_team: dict[int, list[dict[str, Any]]] = {}
        for row in members:
            item = dict(row)
            team_id = int(item.pop("team_id"))
            by_team.setdefault(team_id, []).append(item)
        for team in teams:
            team["profiles"] = by_team.get(int(team["id"]), [])
            team["members"] = team["profiles"]
        return teams

    def delete_team(self, team_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM team_members WHERE team_id = ?", (team_id,))
            conn.execute("DELETE FROM team_profiles WHERE team_id = ?", (team_id,))
            conn.execute("DELETE FROM teams WHERE id = ?", (team_id,))

    def add_team_profile(self, team_id: int, profile_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO team_profiles(team_id, profile_id, created_at) VALUES (?, ?, ?)",
                (team_id, profile_id, int(time.time())),
            )

    def remove_team_profile(self, team_id: int, profile_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM team_profiles WHERE team_id = ? AND profile_id = ?",
                (team_id, profile_id),
            )

    def get_sync_mirror(
        self,
        team_id: int,
        source_account_id: int,
        target_account_id: int,
        source_event_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT id, target_event_id, content_hash
                FROM sync_mirrors
                WHERE team_id = ? AND source_account_id = ? AND target_account_id = ? AND source_event_id = ?
                """,
                (team_id, source_account_id, target_account_id, source_event_id),
            ).fetchone()
        return dict(row) if row else None

    def save_sync_mirror(
        self,
        team_id: int,
        source_account_id: int,
        target_account_id: int,
        source_provider: str,
        source_calendar_id: str,
        source_event_id: str,
        target_provider: str,
        target_calendar_id: str,
        target_event_id: str,
        content_hash: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_mirrors(
                    team_id, source_account_id, target_account_id,
                    source_provider, source_calendar_id, source_event_id,
                    target_provider, target_calendar_id, target_event_id,
                    content_hash, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(team_id, source_account_id, target_account_id, source_event_id) DO UPDATE SET
                    target_event_id = excluded.target_event_id,
                    content_hash = excluded.content_hash,
                    updated_at = excluded.updated_at
                """,
                (
                    team_id,
                    source_account_id,
                    target_account_id,
                    source_provider,
                    source_calendar_id,
                    source_event_id,
                    target_provider,
                    target_calendar_id,
                    target_event_id,
                    content_hash,
                    int(time.time()),
                ),
            )
