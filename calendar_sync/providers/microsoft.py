from __future__ import annotations

import urllib.parse
from typing import Any

from ..http import get_json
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

    def _access_token(self) -> str:
        token = self.store.get_token("microsoft")
        if not token:
            raise RuntimeError("Microsoft is not connected")
        if token_expiring(token):
            token = self.oauth.refresh(token["refresh_token"])
            self.store.save_token("microsoft", token)
        return str(token["access_token"])

    def list_calendars(self) -> list[Calendar]:
        token = self._access_token()
        calendars: list[Calendar] = []
        url = f"{self.api_base}/me/calendars?$select=id,name,color"
        while url:
            payload = get_json(url, token)
            for item in payload.get("value", []):
                calendars.append(
                    Calendar(
                        provider="microsoft",
                        id=item["id"],
                        name=item.get("name") or item["id"],
                        color=item.get("color"),
                    )
                )
            url = payload.get("@odata.nextLink", "")
        return calendars

    def list_events(self, start: str, end: str) -> list[Event]:
        token = self._access_token()
        events: list[Event] = []
        headers = "Prefer: outlook.timezone=\"UTC\""
        for calendar in self.list_calendars():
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
