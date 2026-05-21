from __future__ import annotations

import urllib.parse
from typing import Any

from ..http import HttpError, get_json, send_json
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

    def _access_token(self, profile_id: int | None = None) -> str:
        token = self.store.get_token("google", profile_id)
        if not token:
            raise RuntimeError("Google is not connected")
        if token_expiring(token):
            token = self.oauth.refresh(token["refresh_token"])
            self.store.save_token("google", token, profile_id)
        return str(token["access_token"])

    def list_calendars(self, profile_id: int | None = None) -> list[Calendar]:
        access_token = self._access_token(profile_id)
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
                        writable=item.get("accessRole") in {"owner", "writer"},
                    )
                )
            page_token = payload.get("nextPageToken", "")
            if not page_token:
                return calendars

    def list_events(self, start: str, end: str, profile_id: int | None = None) -> list[Event]:
        access_token = self._access_token(profile_id)
        events: list[Event] = []
        for calendar in self.list_calendars(profile_id):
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

    def upsert_event(self, calendar_id: str, payload: dict[str, str], event_id: str | None = None, profile_id: int | None = None) -> Event:
        access_token = self._access_token(profile_id)
        encoded_calendar_id = urllib.parse.quote(calendar_id, safe="")
        body = {
            "summary": payload["title"],
            "description": payload.get("description", ""),
            "location": payload.get("location", ""),
            "start": google_time(payload["start"]),
            "end": google_time(payload["end"]),
        }
        if event_id:
            encoded_event_id = urllib.parse.quote(event_id, safe="")
            try:
                item = send_json(
                    f"{self.api_base}/calendars/{encoded_calendar_id}/events/{encoded_event_id}",
                    access_token,
                    body,
                    method="PATCH",
                )
            except HttpError as exc:
                if exc.status not in {404, 410}:
                    raise
                item = send_json(f"{self.api_base}/calendars/{encoded_calendar_id}/events", access_token, body)
        else:
            item = send_json(f"{self.api_base}/calendars/{encoded_calendar_id}/events", access_token, body)
        return Event(
            provider="google",
            calendar_id=calendar_id,
            calendar_name=calendar_id,
            id=item.get("id", ""),
            title=item.get("summary") or payload["title"],
            start=item.get("start", {}).get("dateTime") or item.get("start", {}).get("date") or payload["start"],
            end=item.get("end", {}).get("dateTime") or item.get("end", {}).get("date") or payload["end"],
            location=item.get("location", ""),
            url=item.get("htmlLink", ""),
            raw=item,
        )


def google_time(value: str) -> dict[str, str]:
    if "T" not in value and len(value) == 10:
        return {"date": value}
    if value.endswith("Z") or has_timezone_offset(value):
        return {"dateTime": value}
    return {"dateTime": value, "timeZone": "UTC"}


def has_timezone_offset(value: str) -> bool:
    if len(value) < 6:
        return False
    tail = value[-6:]
    return tail[0] in {"+", "-"} and tail[3] == ":"
