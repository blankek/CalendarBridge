from __future__ import annotations

import urllib.parse
from typing import Any

from ..http import get_json
from ..models import Calendar, Event
from ..oauth import OAuthProvider, token_expiring
from ..storage import TokenStore


class GoogleCalendarProvider:
    api_base = "https://www.googleapis.com/calendar/v3"

    def __init__(self, oauth: OAuthProvider, store: TokenStore):
        self.oauth = oauth
        self.store = store

    @property
    def configured(self) -> bool:
        return self.oauth.configured

    def _access_token(self) -> str:
        token = self.store.get_token("google")
        if not token:
            raise RuntimeError("Google is not connected")
        if token_expiring(token):
            token = self.oauth.refresh(token["refresh_token"])
            self.store.save_token("google", token)
        return str(token["access_token"])

    def list_calendars(self) -> list[Calendar]:
        access_token = self._access_token()
        calendars: list[Calendar] = []
        page_token = ""
        while True:
            params = {"minAccessRole": "reader"}
            if page_token:
                params["pageToken"] = page_token
            payload = get_json(f"{self.api_base}/users/me/calendarList?{urllib.parse.urlencode(params)}", access_token)
            for item in payload.get("items", []):
                calendars.append(
                    Calendar(
                        provider="google",
                        id=item["id"],
                        name=item.get("summaryOverride") or item.get("summary") or item["id"],
                        color=item.get("backgroundColor"),
                    )
                )
            page_token = payload.get("nextPageToken", "")
            if not page_token:
                return calendars

    def list_events(self, start: str, end: str) -> list[Event]:
        access_token = self._access_token()
        events: list[Event] = []
        for calendar in self.list_calendars():
            page_token = ""
            while True:
                params: dict[str, Any] = {
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "timeMin": start,
                    "timeMax": end,
                }
                if page_token:
                    params["pageToken"] = page_token
                encoded_id = urllib.parse.quote(calendar.id, safe="")
                payload = get_json(f"{self.api_base}/calendars/{encoded_id}/events?{urllib.parse.urlencode(params)}", access_token)
                for item in payload.get("items", []):
                    start_value = item.get("start", {}).get("dateTime") or item.get("start", {}).get("date") or ""
                    end_value = item.get("end", {}).get("dateTime") or item.get("end", {}).get("date") or ""
                    events.append(
                        Event(
                            provider="google",
                            calendar_id=calendar.id,
                            calendar_name=calendar.name,
                            id=item.get("id", ""),
                            title=item.get("summary") or "(без названия)",
                            start=start_value,
                            end=end_value,
                            location=item.get("location", ""),
                            url=item.get("htmlLink", ""),
                            raw=item,
                        )
                    )
                page_token = payload.get("nextPageToken", "")
                if not page_token:
                    break
        return events
