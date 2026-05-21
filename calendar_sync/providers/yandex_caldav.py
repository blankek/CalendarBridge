from __future__ import annotations

import re
import uuid
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from ..http import basic_auth, request
from ..models import Calendar, Event


DAV = "DAV:"
CALDAV = "urn:ietf:params:xml:ns:caldav"
APPLE = "http://apple.com/ns/ical/"
ET.register_namespace("d", DAV)
ET.register_namespace("c", CALDAV)


@dataclass(frozen=True)
class YandexCredentials:
    username: str
    app_password: str
    base_url: str = "https://caldav.yandex.ru"

    @property
    def configured(self) -> bool:
        return bool(self.username and self.app_password)


class YandexCalDAVProvider:
    def __init__(self, credentials: YandexCredentials):
        self.credentials = credentials

    @property
    def configured(self) -> bool:
        return self.credentials.configured

    def _headers(self, depth: str = "0") -> dict[str, str]:
        return {
            "Authorization": basic_auth(self.credentials.username, self.credentials.app_password),
            "Depth": depth,
            "Content-Type": "application/xml; charset=utf-8",
        }

    def _put_headers(self) -> dict[str, str]:
        return {
            "Authorization": basic_auth(self.credentials.username, self.credentials.app_password),
            "Content-Type": "text/calendar; charset=utf-8",
        }

    def _url(self, href: str) -> str:
        if href.startswith("http"):
            return href
        return self.credentials.base_url + "/" + href.lstrip("/")

    def _propfind(self, href: str, body: str, depth: str = "0") -> ET.Element:
        response = request(self._url(href), method="PROPFIND", headers=self._headers(depth), data=body.encode("utf-8"))
        return ET.fromstring(response.body)

    def _report(self, href: str, body: str, depth: str = "1") -> ET.Element:
        response = request(self._url(href), method="REPORT", headers=self._headers(depth), data=body.encode("utf-8"))
        return ET.fromstring(response.body)

    def _principal_path(self) -> str:
        return f"/principals/users/{urllib.parse.quote(self.credentials.username, safe='@')}/"

    def _calendar_home_set(self) -> str:
        body = """<?xml version="1.0" encoding="utf-8" ?>
<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
  <d:prop>
    <c:calendar-home-set />
  </d:prop>
</d:propfind>"""
        root = self._propfind(self._principal_path(), body)
        href = root.find(".//{urn:ietf:params:xml:ns:caldav}calendar-home-set/{DAV:}href")
        if href is not None and href.text:
            return href.text
        return f"/calendars/{urllib.parse.quote(self.credentials.username, safe='@')}/"

    def list_calendars(self) -> list[Calendar]:
        body = """<?xml version="1.0" encoding="utf-8" ?>
<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/">
  <d:prop>
    <d:displayname />
    <d:resourcetype />
    <a:calendar-color />
  </d:prop>
</d:propfind>"""
        root = self._propfind(self._calendar_home_set(), body, depth="1")
        calendars: list[Calendar] = []
        for response in root.findall("{DAV:}response"):
            href = response.findtext("{DAV:}href") or ""
            resource_type = response.find(".//{DAV:}resourcetype")
            if resource_type is None or resource_type.find("{urn:ietf:params:xml:ns:caldav}calendar") is None:
                continue
            display_name = response.findtext(".//{DAV:}displayname") or href.rstrip("/").split("/")[-1]
            color = response.findtext(".//{http://apple.com/ns/ical/}calendar-color")
            calendars.append(Calendar(provider="yandex", id=href, name=display_name, color=color))
        return calendars

    def list_events(self, start: str, end: str) -> list[Event]:
        events: list[Event] = []
        start_utc = to_caldav_utc(start)
        end_utc = to_caldav_utc(end)
        for calendar in self.list_calendars():
            body = f"""<?xml version="1.0" encoding="utf-8" ?>
<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
  <d:prop>
    <d:getetag />
    <c:calendar-data />
  </d:prop>
  <c:filter>
    <c:comp-filter name="VCALENDAR">
      <c:comp-filter name="VEVENT">
        <c:time-range start="{start_utc}" end="{end_utc}" />
      </c:comp-filter>
    </c:comp-filter>
  </c:filter>
</c:calendar-query>"""
            root = self._report(calendar.id, body)
            for response in root.findall("{DAV:}response"):
                href = response.findtext("{DAV:}href") or ""
                ics = response.findtext(".//{urn:ietf:params:xml:ns:caldav}calendar-data") or ""
                for parsed in parse_ics_events(ics):
                    events.append(
                        Event(
                            provider="yandex",
                            calendar_id=calendar.id,
                            calendar_name=calendar.name,
                            id=parsed.get("UID") or href,
                            title=parsed.get("SUMMARY") or "(без названия)",
                            start=parsed.get("DTSTART") or "",
                            end=parsed.get("DTEND") or "",
                            location=parsed.get("LOCATION") or "",
                            url=yandex_event_url(parsed),
                            raw=parsed,
                        )
                    )
        return events

    def upsert_event(
        self,
        calendar_id: str,
        payload: dict[str, str],
        event_id: str | None = None,
        profile_id: int | None = None,
    ) -> Event:
        href = event_id or yandex_event_href(calendar_id)
        uid = href.rstrip("/").split("/")[-1].removesuffix(".ics")
        ics = build_ics_event(uid, payload)
        request(self._url(href), method="PUT", headers=self._put_headers(), data=ics.encode("utf-8"))
        return Event(
            provider="yandex",
            calendar_id=calendar_id,
            calendar_name=calendar_id,
            id=href,
            title=payload["title"],
            start=payload["start"],
            end=payload["end"],
            location=payload.get("location", ""),
            url=yandex_event_url({"DTSTART": payload["start"]}),
            raw={"href": href, "ics": ics},
        )


def unfold_ics_lines(ics: str) -> Iterable[str]:
    current = ""
    for line in ics.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not line:
            continue
        if line.startswith((" ", "\t")):
            current += line[1:]
            continue
        if current:
            yield current
        current = line
    if current:
        yield current


def unescape_ics(value: str) -> str:
    return (
        value.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
    )


def escape_ics(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def parse_ics_events(ics: str) -> list[dict[str, str]]:
    events: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in unfold_ics_lines(ics):
        if line == "BEGIN:VEVENT":
            current = {}
            continue
        if line == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
            continue
        if current is None or ":" not in line:
            continue
        key_part, value = line.split(":", 1)
        key = key_part.split(";", 1)[0].upper()
        if key in {"UID", "SUMMARY", "DTSTART", "DTEND", "LOCATION", "DESCRIPTION", "URL"}:
            current[key] = normalize_ics_datetime(unescape_ics(value)) if key.startswith("DT") else unescape_ics(value)
    return events


def yandex_event_url(event: dict[str, str]) -> str:
    if event.get("URL"):
        return event["URL"]
    start = event.get("DTSTART", "")
    date = start[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", start) else ""
    if date:
        return f"https://calendar.yandex.ru/?show_date={date}"
    return "https://calendar.yandex.ru/"


def normalize_ics_datetime(value: str) -> str:
    if re.fullmatch(r"\d{8}T\d{6}Z", value):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    if re.fullmatch(r"\d{8}T\d{6}", value):
        return datetime.strptime(value, "%Y%m%dT%H%M%S").isoformat()
    if re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d").date().isoformat()
    return value


def to_caldav_utc(value: str) -> str:
    cleaned = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def yandex_event_href(calendar_id: str) -> str:
    return f"{calendar_id.rstrip('/')}/{uuid.uuid4().hex}.ics"


def build_ics_event(uid: str, payload: dict[str, str]) -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    start = to_ics_datetime(payload["start"])
    end = to_ics_datetime(payload["end"])
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CalendarBridge//CalendarBridge Sync//EN",
        "BEGIN:VEVENT",
        f"UID:{escape_ics(uid)}",
        f"DTSTAMP:{now}",
        f"DTSTART:{start}",
        f"DTEND:{end}",
        f"SUMMARY:{escape_ics(payload['title'])}",
    ]
    if payload.get("description"):
        lines.append(f"DESCRIPTION:{escape_ics(payload['description'])}")
    if payload.get("location"):
        lines.append(f"LOCATION:{escape_ics(payload['location'])}")
    lines.extend(["END:VEVENT", "END:VCALENDAR", ""])
    return "\r\n".join(lines)


def to_ics_datetime(value: str) -> str:
    if "T" not in value and len(value) == 10:
        return value.replace("-", "")
    return to_caldav_utc(value)
