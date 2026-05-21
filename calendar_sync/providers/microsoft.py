from __future__ import annotations

import urllib.parse
from typing import Any

from ..http import HttpError, get_json, send_json
from ..models import Calendar, Event
from ..oauth import OAuthProvider, token_expiring
from ..storage import TokenStore


class MicrosoftCalendarProvider:
    api_base = "https://graph.microsoft.com/v1.0"

    def __init__(self, oauth: OAuthProvider, store: TokenStore):
        self.oauth = oauth
        self.store = store

    @property
    def configured(self) -> bool:
        return self.oauth.configured

    def _access_token(self, profile_id: int | None = None) -> str:
        token = self.store.get_token("microsoft", profile_id)
        if not token:
            raise RuntimeError("Microsoft is not connected")
        if token_expiring(token):
            token = self.oauth.refresh(token["refresh_token"])
            self.store.save_token("microsoft", token, profile_id)
        return str(token["access_token"])

    def list_calendars(self, profile_id: int | None = None) -> list[Calendar]:
        token = self._access_token(profile_id)
        calendars: list[Calendar] = []
        url = f"{self.api_base}/me/calendars?$select=id,name,color,canEdit"
        while url:
            payload = get_json(url, token)
            for item in payload.get("value", []):
                calendars.append(
                    Calendar(
                        provider="microsoft",
                        id=item["id"],
                        name=item.get("name") or item["id"],
                        color=item.get("color"),
                        writable=bool(item.get("canEdit", True)),
                    )
                )
            url = payload.get("@odata.nextLink", "")
        return calendars

    def list_events(self, start: str, end: str, profile_id: int | None = None) -> list[Event]:
        token = self._access_token(profile_id)
        events: list[Event] = []
        headers = "Prefer: outlook.timezone=\"UTC\""
        for calendar in self.list_calendars(profile_id):
            params: dict[str, Any] = {
                "startDateTime": start,
                "endDateTime": end,
                "$orderby": "start/dateTime",
                "$select": "id,subject,start,end,location,webLink",
                "$top": "50",
            }
            encoded_id = urllib.parse.quote(calendar.id, safe="")
            url = f"{self.api_base}/me/calendars/{encoded_id}/calendarView?{urllib.parse.urlencode(params)}"
            while url:
                payload = get_json_with_extra_header(url, token, headers)
                for item in payload.get("value", []):
                    events.append(
                        Event(
                            provider="microsoft",
                            calendar_id=calendar.id,
                            calendar_name=calendar.name,
                            id=item.get("id", ""),
                            title=item.get("subject") or "(без названия)",
                            start=item.get("start", {}).get("dateTime", ""),
                            end=item.get("end", {}).get("dateTime", ""),
                            location=item.get("location", {}).get("displayName", ""),
                            url=item.get("webLink", ""),
                            raw=item,
                        )
                    )
                url = payload.get("@odata.nextLink", "")
        return events

    def upsert_event(self, calendar_id: str, payload: dict[str, str], event_id: str | None = None, profile_id: int | None = None) -> Event:
        token = self._access_token(profile_id)
        body = {
            "subject": payload["title"],
            "body": {
                "contentType": "text",
                "content": payload.get("description", ""),
            },
            "start": microsoft_time(payload["start"]),
            "end": microsoft_time(payload["end"]),
            "location": {"displayName": payload.get("location", "")},
        }
        if event_id:
            encoded_event_id = urllib.parse.quote(event_id, safe="")
            try:
                item = send_json(
                    f"{self.api_base}/me/events/{encoded_event_id}",
                    token,
                    body,
                    method="PATCH",
                    extra_headers={"Prefer": 'outlook.timezone="UTC"'},
                )
            except HttpError as exc:
                if exc.status not in {404, 410}:
                    raise
                encoded_calendar_id = urllib.parse.quote(calendar_id, safe="")
                item = send_json(
                    f"{self.api_base}/me/calendars/{encoded_calendar_id}/events",
                    token,
                    body,
                    extra_headers={"Prefer": 'outlook.timezone="UTC"'},
                )
        else:
            encoded_calendar_id = urllib.parse.quote(calendar_id, safe="")
            item = send_json(
                f"{self.api_base}/me/calendars/{encoded_calendar_id}/events",
                token,
                body,
                extra_headers={"Prefer": 'outlook.timezone="UTC"'},
            )
        return Event(
            provider="microsoft",
            calendar_id=calendar_id,
            calendar_name=calendar_id,
            id=item.get("id", ""),
            title=item.get("subject") or payload["title"],
            start=item.get("start", {}).get("dateTime", payload["start"]),
            end=item.get("end", {}).get("dateTime", payload["end"]),
            location=item.get("location", {}).get("displayName", ""),
            url=item.get("webLink", ""),
            raw=item,
        )


def get_json_with_extra_header(url: str, token: str, prefer_header: str) -> Any:
    from ..http import request

    return request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Prefer": prefer_header.removeprefix("Prefer: "),
        },
    ).json()


def microsoft_time(value: str) -> dict[str, str]:
    date_time = value.replace("Z", "")
    if "T" not in date_time and len(date_time) == 10:
        date_time = f"{date_time}T00:00:00"
    return {"dateTime": date_time, "timeZone": "UTC"}
