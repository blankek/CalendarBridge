from __future__ import annotations

import json
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any


class TokenStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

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
                    code_verifier TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS provider_flags (
                    provider TEXT PRIMARY KEY,
                    disabled INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL
                )
                """
            )

    def create_state(self, provider: str, code_verifier: str) -> str:
        state = secrets.token_urlsafe(32)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO oauth_states(state, provider, code_verifier, created_at) VALUES (?, ?, ?, ?)",
                (state, provider, code_verifier, int(time.time())),
            )
        return state

    def consume_state(self, state: str, max_age_seconds: int = 900) -> tuple[str, str] | None:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT provider, code_verifier, created_at FROM oauth_states WHERE state = ?",
                (state,),
            ).fetchone()
            conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
        if not row:
            return None
        provider, code_verifier, created_at = row
        if now - int(created_at) > max_age_seconds:
            return None
        return str(provider), str(code_verifier)

    def save_token(self, provider: str, token: dict[str, Any]) -> None:
        stored = dict(token)
        if "expires_in" in stored and "expires_at" not in stored:
            stored["expires_at"] = int(time.time()) + int(stored.get("expires_in", 0))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO oauth_tokens(provider, token_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(provider) DO UPDATE SET token_json = excluded.token_json, updated_at = excluded.updated_at
                """,
                (provider, json.dumps(stored), int(time.time())),
            )
        self.set_provider_disabled(provider, False)

    def get_token(self, provider: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT token_json FROM oauth_tokens WHERE provider = ?",
                (provider,),
            ).fetchone()
        if not row:
            return None
        return json.loads(row[0])

    def delete_token(self, provider: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM oauth_tokens WHERE provider = ?", (provider,))

    def is_provider_disabled(self, provider: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT disabled FROM provider_flags WHERE provider = ?",
                (provider,),
            ).fetchone()
        return bool(row and row[0])

    def set_provider_disabled(self, provider: str, disabled: bool) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO provider_flags(provider, disabled, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(provider) DO UPDATE SET disabled = excluded.disabled, updated_at = excluded.updated_at
                """,
                (provider, int(disabled), int(time.time())),
            )
