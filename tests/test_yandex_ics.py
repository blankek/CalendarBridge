import unittest

from calendar_sync.providers.yandex_caldav import normalize_ics_datetime, parse_ics_events, to_caldav_utc


class YandexIcsTests(unittest.TestCase):
    def test_parse_folded_event(self):
        ics = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:abc
SUMMARY:Very long
 title
DTSTART:20260518T070000Z
DTEND:20260518T073000Z
LOCATION:Office\\, room 1
END:VEVENT
END:VCALENDAR
"""
        events = parse_ics_events(ics)
        self.assertEqual(events[0]["SUMMARY"], "Very longtitle")
        self.assertEqual(events[0]["LOCATION"], "Office, room 1")
        self.assertEqual(events[0]["DTSTART"], "2026-05-18T07:00:00Z")

    def test_normalize_dates(self):
        self.assertEqual(normalize_ics_datetime("20260518"), "2026-05-18")
        self.assertEqual(to_caldav_utc("2026-05-18T12:00:00+05:00"), "20260518T070000Z")


if __name__ == "__main__":
    unittest.main()
