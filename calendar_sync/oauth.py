from __future__ import annotations

import base64
import hashlib
import secrets
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any

from .http import basic_auth, post_form


def pkce_verifier() -> str:
    return secrets.token_urlsafe(64)[:96]


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


@dataclass(frozen=True)
class OAuthProvider:
    name: str
    client_id: str
    client_secret: str
    auth_url: str
    token_url: str
    redirect_uri: str
    scopes: str
    use_basic_auth: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.client_id)

    def authorization_url(self, state: str, code_verifier: str) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": self.scopes,
            "state": state,
            "code_challenge": pkce_challenge(code_verifier),
            "code_challenge_method": "S256",
        }
        if self.name == "google":
            params["access_type"] = "offline"
            params["prompt"] = "consent"
            params["include_granted_scopes"] = "true"
        if self.name == "microsoft":
            params["response_mode"] = "query"
        return self.auth_url + "?" + urllib.parse.urlencode(params)

    def exchange_code(self, code: str, code_verifier: str) -> dict[str, Any]:
        data = {
            "client_id": self.client_id,
            "client_secret": None if self.use_basic_auth else self.client_secret,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.redirect_uri,
            "code_verifier": code_verifier,
        }
        auth = basic_auth(self.client_id, self.client_secret) if self.use_basic_auth and self.client_secret else None
        token = post_form(self.token_url, data, auth=auth)
        token["created_at"] = int(time.time())
        if "expires_in" in token:
            token["expires_at"] = int(time.time()) + int(token["expires_in"])
        return token

    def refresh(self, refresh_token: str) -> dict[str, Any]:
        data = {
            "client_id": self.client_id,
            "client_secret": None if self.use_basic_auth else self.client_secret,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }
        if self.name in {"google", "microsoft"}:
            data["scope"] = self.scopes
        auth = basic_auth(self.client_id, self.client_secret) if self.use_basic_auth and self.client_secret else None
        token = post_form(self.token_url, data, auth=auth)
        token.setdefault("refresh_token", refresh_token)
        token["created_at"] = int(time.time())
        if "expires_in" in token:
            token["expires_at"] = int(time.time()) + int(token["expires_in"])
        return token


def token_expiring(token: dict[str, Any], margin_seconds: int = 120) -> bool:
    expires_at = int(token.get("expires_at") or 0)
    return not expires_at or expires_at <= int(time.time()) + margin_seconds
