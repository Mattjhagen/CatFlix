"""Tests for the shared Daily Briefing reader (fictional data only)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import briefing
import catflix
from channels import channel_info, create_channel, normalize_channel
from channels.dailybrief import DailyBriefingChannel, SEGMENT_SECONDS
from engine import Frame

BASE = datetime(2027, 1, 5, 14, 0, tzinfo=timezone.utc)
ROUTE_AT = "2027-01-05T07:48:00-06:00"
DEPART_AT = "2027-01-05T09:37:00-06:00"


def appointment(**overrides):
    base = {
        "id": "2027-01-05-example-dentist",
        "source": "muse",
        "title": "Example dentist appointment",
        "start": "2027-01-05T10:00:00-06:00",
        "end": "2027-01-05T11:00:00-06:00",
        "location_name": "Example Dental Clinic",
        "address": "123 Example Ave, Example City, NE 00000",
        "address_verified": True,
        "kind": "in_person",
        "arrival_buffer_min": 10,
        "travel": {
            "from_label": "Home",
            "distance_mi": 4.2,
            "duration_min": 13,
            "depart_by": DEPART_AT,
            "arrival_buffer_min": 10,
            "estimate_kind": "basic",
            "traffic": None,
            "routing_source": "OSRM (router.project-osrm.org)",
            "routed_at": ROUTE_AT,
        },
        "reminders": [
            {"minutes_before_departure": 30},
            {"minutes_before_departure": 15},
            {"minutes_before_departure": 5},
        ],
    }
    base.update(overrides)
    return base


def weather(**overrides):
    base = {
        "generated_at": "2027-01-05T07:48:00-06:00",
        "source": "National Weather Service (api.weather.gov) - fictional",
        "zone_label": "Example City, NE",
        "current": {
            "temp_f": 28, "conditions": "Light snow", "wind": "NW 15 mph",
            "observed_at": "2027-01-05T07:35:00-06:00", "station": "KXYZ",
        },
        "today": {"high_f": 34, "low_f": 19, "precip_chance_pct": 60, "summary": "Snow showers likely"},
        "tomorrow": {"high_f": 38, "low_f": 22, "precip_chance_pct": 20, "summary": "Partly sunny"},
        "forecast": [
            {"date": "2027-01-05", "high_f": 34, "low_f": 19, "precip_chance_pct": 60, "summary": "Snow showers likely"},
            {"date": "2027-01-06", "high_f": 38, "low_f": 22, "precip_chance_pct": 20, "summary": "Partly sunny"},
            {"date": "2027-01-07", "high_f": 31, "low_f": 17, "precip_chance_pct": 10, "summary": "Mostly clear"},
            {"date": "2027-01-08", "high_f": 36, "low_f": 24, "precip_chance_pct": 30, "summary": "Light rain or snow"},
            {"date": "2027-01-09", "high_f": 40, "low_f": 27, "precip_chance_pct": 15, "summary": "Partly cloudy"},
        ],
        "alerts": [
            {"id": "example-winter", "event": "Winter Weather Advisory",
             "headline": "Winter Weather Advisory (fictional)", "severity": "moderate",
             "expires": "2027-01-05T18:00:00-06:00"},
            {"id": "expired", "event": "Expired Alert", "headline": "Expired alert never shows",
             "severity": "moderate", "expires": "2027-01-05T00:00:00-06:00"},
        ],
    }
    base.update(overrides)
    return base


class BriefingFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tasks_path = os.path.join(self.tmp.name, "tasks.json")
        self.weather_path = os.path.join(self.tmp.name, "weather.json")
        self.state_path = os.path.join(self.tmp.name, "tasks-state.json")
        env = {
            "CATFLIX_TASKS_FILE": self.tasks_path,
            "CATFLIX_TASKS_NO_GIT": "1",
            "CATFLIX_WEATHER_FILE": self.weather_path,
        }
        patcher = mock.patch.dict(os.environ, env, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in ("CATFLIX_PRIVACY", "CATFLIX_REMINDER_BELL"):
            os.environ.pop(key, None)
        self.write_all()

    def write_all(self, tasks=None, weather_data=None):
        data = {
            "date": "Tuesday, January 5, 2027",
            "generated_at": "2027-01-05T07:48:00-06:00",
            "tasks": [
                {"id": "t1", "title": "First fictional task", "detail": "with detail", "due": "9 AM",
                 "priority": "high", "done": False},
                {"id": "t2", "title": "Second fictional task", "done": True},
                {"id": "t3", "title": "Third fictional task", "done": False},
            ],
            "tomorrow": [{"title": "Tomorrow thing"}],
            "news": [
                {"id": "n1", "headline": "Example headline about weather", "detail": "Factual sample detail",
                 "source": "Example Wire", "priority": "high", "ts": "2027-01-05T07:00:00-06:00",
                 "url": "https://example.invalid/news/1", "published_at": "2027-01-05T07:00:00-06:00"},
                {"id": "n2", "headline": "Second sample headline", "source": "Example Wire",
                 "priority": "normal", "ts": "2027-01-05T07:10:00-06:00",
                 "url": "https://example.invalid/news/2", "published_at": "2027-01-05T07:10:00-06:00"},
            ],
            "appointments": [appointment()],
        }
        if tasks is not None:
            data = tasks
        with open(self.tasks_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        if weather_data is False:
            if os.path.exists(self.weather_path):
                os.unlink(self.weather_path)
        else:
            with open(self.weather_path, "w", encoding="utf-8") as handle:
                json.dump(weather() if weather_data is None else weather_data, handle)


class AppointmentParsingTests(BriefingFixture):
    def test_valid_missing_malformed_and_past(self) -> None:
        self.assertEqual(briefing.load_appointments("/nonexistent/tasks.json", now=BASE), [])
        self.assertEqual(briefing.normalise_appointments("junk", now=BASE), [])
        raw = [
            appointment(),
            {"id": "bad", "title": "No start"},
            {"id": "bad2", "title": "Bad start", "start": "not-a-date"},
            {"id": "bad3", "title": "No offset", "start": "2027-01-05T10:00:00"},
            {"id": "", "title": "No id", "start": "2027-01-05T10:00:00-06:00"},
            appointment(id="past", title="Past appointment", start="2027-01-04T10:00:00-06:00",
                        end="2027-01-04T11:00:00-06:00", travel=None),
            "not-an-object",
        ]
        items = briefing.normalise_appointments(raw, now=BASE)
        self.assertEqual([i["id"] for i in items], ["2027-01-05-example-dentist"])

    def test_travel_rules_never_fabricate(self) -> None:
        unverified = appointment(id="u", address_verified=False)
        virtual = appointment(id="v", kind="virtual", travel=None)
        no_travel = appointment(id="n", travel=None)
        basic_with_traffic = appointment(id="b")
        basic_with_traffic["travel"] = dict(basic_with_traffic["travel"], traffic={"delay_min": 5, "summary": "fake"})
        items = briefing.normalise_appointments(
            [unverified, virtual, no_travel, basic_with_traffic], now=BASE
        )
        by_id = {i["id"]: i for i in items}
        self.assertIsNone(by_id["u"]["travel"])
        self.assertEqual(by_id["u"]["reminders"], [])
        self.assertIsNone(by_id["v"]["travel"])
        self.assertEqual(by_id["v"]["reminders"], [])
        self.assertIsNone(by_id["n"]["travel"])
        self.assertIsNone(by_id["b"]["travel"])
        self.assertEqual(briefing.travel_status(by_id["u"]), "address unverified · no travel estimate")
        self.assertEqual(briefing.travel_status(by_id["v"]), "no travel needed")
        self.assertEqual(briefing.travel_status(by_id["n"]), "travel estimate unavailable")

    def test_travel_labels_basic_and_traffic_aware(self) -> None:
        appt = appointment()
        travel = briefing.normalise_appointments([appt], now=BASE)[0]["travel"]
        text = briefing.format_travel(travel, now=BASE)
        self.assertIn("leave 9:37 AM", text)
        self.assertIn("4.2 mi", text)
        self.assertIn("13 min", text)
        self.assertIn("OSRM basic estimate, no live traffic", text)
        self.assertIn("routed 7:48 AM", text)
        self.assertNotIn("STALE", text)
        aware = appointment(id="aware", travel=dict(
            appt["travel"], estimate_kind="traffic_aware",
            routing_source="Example Traffic", traffic={"delay_min": 7, "summary": "slow traffic"},
        ))
        travel2 = briefing.normalise_appointments([aware], now=BASE)[0]["travel"]
        text2 = briefing.format_travel(travel2, now=BASE)
        self.assertIn("live traffic (+7 min)", text2)
        self.assertIn("Example Traffic", text2)
        self.assertNotIn("basic estimate", text2)
        missing_traffic = appointment(id="no-traffic", travel=dict(
            appt["travel"], estimate_kind="traffic_aware", traffic=None,
        ))
        self.assertIsNone(briefing.normalise_appointments([missing_traffic], now=BASE)[0]["travel"])
        self.assertTrue(briefing.travel_is_stale(travel2, now=BASE + timedelta(hours=4)))

    def test_dedup_muse_wins_and_caldav_id(self) -> None:
        caldav = appointment(
            id=briefing.caldav_event_id("Example dentist appointment", "2027-01-05T10:00:00-06:00", "Example Dental Clinic"),
            source="caldav", address_verified=False, travel=None,
            start="2027-01-05T10:10:00-06:00",
        )
        different = appointment(id="caldav-other", source="caldav", title="Different appointment",
                                location_name="Other Clinic", start="2027-01-05T12:00:00-06:00")
        items = briefing.normalise_appointments([appointment(), caldav, different], now=BASE)
        ids = [i["id"] for i in items]
        self.assertIn("2027-01-05-example-dentist", ids)
        self.assertNotIn(caldav["id"], ids)
        self.assertIn("caldav-other", ids)
        first = briefing.caldav_event_id("Example dentist appointment", "2027-01-05T10:00:00-06:00", "Example Dental Clinic")
        self.assertTrue(first.startswith("caldav-"))
        self.assertEqual(len(first), 7 + 12)
        self.assertEqual(first, briefing.caldav_event_id("Example dentist appointment", "2027-01-05T10:00:00-06:00", "Example Dental Clinic"))

    def test_privacy_mode_helpers(self) -> None:
        appt = briefing.normalise_appointments([appointment()], now=BASE)[0]
        self.assertEqual(briefing.display_title(appt, False), "Example dentist appointment")
        self.assertEqual(briefing.display_title(appt, True), "Appointment 10:00 AM")
        self.assertEqual(briefing.display_location(appt, False), "Example Dental Clinic")
        self.assertEqual(briefing.display_location(appt, True), "")
        with mock.patch.dict(os.environ, {"CATFLIX_PRIVACY": "1"}):
            self.assertTrue(briefing.privacy_enabled())
        with mock.patch.dict(os.environ, {"CATFLIX_PRIVACY": "0"}):
            self.assertFalse(briefing.privacy_enabled())
        settings = os.path.join(self.tmp.name, "settings.json")
        with open(settings, "w", encoding="utf-8") as handle:
            json.dump({"privacy_mode": True}, handle)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CATFLIX_PRIVACY", None)
            self.assertTrue(briefing.privacy_enabled(settings_path=settings))

    def test_departure_reminders_30_15_5_and_expiry(self) -> None:
        appts = briefing.normalise_appointments([appointment()], now=BASE)
        at_30 = briefing.active_reminder(appts, now=datetime(2027, 1, 5, 15, 10, tzinfo=timezone.utc))
        self.assertIsNotNone(at_30)
        self.assertEqual(at_30["minutes_before"], 30)
        self.assertEqual(at_30["level"], "ticker")
        at_15 = briefing.active_reminder(appts, now=datetime(2027, 1, 5, 15, 25, tzinfo=timezone.utc))
        self.assertEqual(at_15["minutes_before"], 15)
        self.assertEqual(at_15["level"], "lower_third")
        at_5 = briefing.active_reminder(appts, now=datetime(2027, 1, 5, 15, 34, tzinfo=timezone.utc))
        self.assertEqual(at_5["minutes_before"], 5)
        self.assertEqual(at_5["level"], "banner")
        self.assertIsNone(briefing.active_reminder(appts, now=datetime(2027, 1, 5, 15, 40, tzinfo=timezone.utc)))
        self.assertIn("LEAVE IN 15 MIN", briefing.reminder_text(at_15, ascii_only=True))
        self.assertIn("Example dentist appointment", briefing.reminder_text(at_15))
        self.assertEqual(briefing.reminder_text(at_15, privacy=True), "LEAVE IN 15 MIN")
        disabled = appointment(id="no-rem", reminders=[])
        self.assertIsNone(briefing.active_reminder(briefing.normalise_appointments([disabled], now=BASE), now=datetime(2027, 1, 5, 15, 34, tzinfo=timezone.utc)))
        no_travel = appointment(id="no-travel", travel=None, reminders=[{"minutes_before_departure": 15}])
        self.assertIsNone(briefing.active_reminder(briefing.normalise_appointments([no_travel], now=BASE), now=datetime(2027, 1, 5, 15, 34, tzinfo=timezone.utc)))


class WeatherTests(BriefingFixture):
    def test_five_day_forecast_alerts_and_staleness(self) -> None:
        result = briefing.load_weather(self.weather_path, now=BASE)
        self.assertTrue(result["valid"])
        self.assertFalse(result["stale"])
        days = briefing.weather_days(result)
        self.assertEqual(len(days), 5)
        self.assertEqual([d["date"] for d in days], [f"2027-01-0{i}" for i in range(5, 10)])
        self.assertEqual([a["id"] for a in result["alerts"]], ["example-winter"])
        self.assertIn("Winter Weather Advisory", briefing.weather_ticker_text(result, now=BASE))
        stale = briefing.load_weather(self.weather_path, now=datetime(2027, 1, 5, 17, 30, tzinfo=timezone.utc))
        self.assertTrue(stale["valid"])
        self.assertTrue(stale["stale"])
        self.assertIn("weather as of 7:48 AM", briefing.weather_ticker_text(stale, now=datetime(2027, 1, 5, 17, 30, tzinfo=timezone.utc)))
        self.assertIn("weather as of", briefing.weather_summary_text(stale, now=datetime(2027, 1, 5, 17, 30, tzinfo=timezone.utc)))

    def test_today_tomorrow_fallback_without_five_day(self) -> None:
        data = weather()
        data.pop("forecast")
        with open(self.weather_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        result = briefing.load_weather(self.weather_path, now=BASE)
        self.assertTrue(result["valid"])
        self.assertEqual([d["label"] for d in briefing.weather_days(result)], ["Today", "Tomorrow"])

    def test_missing_malformed_and_empty(self) -> None:
        missing = briefing.load_weather("/nonexistent/weather.json", now=BASE)
        self.assertFalse(missing["valid"])
        self.assertEqual(missing["status"], "missing")
        self.assertIn("unavailable", briefing.weather_summary_text(missing).lower())
        self.assertEqual(briefing.weather_days(missing), [])
        bad_cases = [
            "{not json",
            json.dumps({"generated_at": "bad", "source": "x"}),
            json.dumps({"generated_at": "2027-01-05T07:48:00-06:00", "source": "x", "today": {"high_f": "hot"}}),
            json.dumps({"generated_at": "2027-01-05T07:48:00-06:00", "source": "x",
                        "forecast": [{"date": "bad-date", "high_f": 1, "low_f": 2}]}),
        ]
        for text in bad_cases:
            with open(self.weather_path, "w", encoding="utf-8") as handle:
                handle.write(text)
            result = briefing.load_weather(self.weather_path, now=BASE)
            self.assertFalse(result["valid"])
            self.assertIn(result["status"], ("malformed", "empty"))
        with open(self.weather_path, "w", encoding="utf-8") as handle:
            json.dump({"generated_at": "2027-01-05T07:48:00-06:00", "source": "x", "zone_label": "Test"}, handle)
        self.assertEqual(briefing.load_weather(self.weather_path, now=BASE)["status"], "empty")


class DashboardTests(BriefingFixture):
    def make_channel(self, width=80, height=30, ascii_only=False):
        ch = create_channel("tasks", width, height, ascii_only=ascii_only)
        ch.now_override = BASE
        ch._reload()
        ch.time = 1.0
        return ch

    def draw_text(self, ch, width=80, height=30, ascii_only=False):
        frame = Frame(width, height, ascii_only)
        ch.draw(frame)
        return frame.to_text()

    def test_dashboard_shows_tasks_appointments_travel_weather_news(self) -> None:
        ch = self.make_channel()
        text = self.draw_text(ch)
        for needle in (
            "DAILY DASHBOARD", "First fictional task", "[ ]", "[x]",
            "UP NEXT", "Example dentist appointment", "OSRM basic estimate, no live traffic",
            "WEATHER:", "28", "Light snow", "MATTFLIX NEWS", "Example headline about weather",
        ):
            self.assertIn(needle, text)
        # Persistent check-off state survives a fresh channel instance.
        self.assertTrue(ch.handle_key(10))
        ch2 = self.make_channel()
        self.assertEqual(ch2.done_count(), 2)
        text2 = self.draw_text(ch2)
        self.assertIn("[x] First fictional task", text2)

    def test_dashboard_privacy_reminder_and_staleness(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_PRIVACY": "1"}):
            ch = self.make_channel()
            text = self.draw_text(ch)
            self.assertNotIn("Example dentist appointment", text)
            self.assertNotIn("Example Dental Clinic", text)
            self.assertIn("Appointment 10:00 AM", text)
            self.assertIn("OSRM basic estimate, no live traffic", text)
        ch = self.make_channel()
        ch.now_override = datetime(2027, 1, 5, 15, 25, tzinfo=timezone.utc)
        ch._reload()
        text = self.draw_text(ch)
        self.assertIn("LEAVE IN 15 MIN", text)
        # Stale weather is labelled; missing weather is explicit.
        data = weather(generated_at="2027-01-05T03:00:00-06:00")
        self.write_all(weather_data=data)
        ch = self.make_channel()
        ch.now_override = datetime(2027, 1, 5, 15, 25, tzinfo=timezone.utc)
        ch._reload()
        self.assertIn("weather as of", self.draw_text(ch))
        self.write_all(weather_data=False)
        ch = self.make_channel()
        self.assertIn("WEATHER UNAVAILABLE", self.draw_text(ch))

    def test_dashboard_ascii_and_large_sizes(self) -> None:
        for w, h in ((80, 30), (120, 40), (160, 50), (80, 24)):
            ch = self.make_channel(w, h, ascii_only=True)
            text = self.draw_text(ch, w, h, ascii_only=True)
            self.assertIn("DAILY DASHBOARD", text)
            self.assertTrue(all(ord(c) < 128 for c in text), (w, h))


class DailyBriefingChannelTests(BriefingFixture):
    def make_channel(self, width=80, height=30, ascii_only=False):
        ch = create_channel("97", width, height, ascii_only=ascii_only)
        self.assertIsInstance(ch, DailyBriefingChannel)
        ch.now_override = BASE
        ch._reload()
        return ch

    def draw(self, ch, t, width=80, height=30, ascii_only=False):
        ch.time = t
        frame = Frame(width, height, ascii_only)
        ch.draw(frame)
        return frame.to_text()

    def test_registry_aliases_and_guide_order(self) -> None:
        self.assertEqual(channel_info("97")["key"], "dailybrief")
        self.assertEqual(normalize_channel("97"), "dailybrief")
        self.assertEqual(normalize_channel("briefing"), "dailybrief")
        self.assertEqual(catflix.parse_args(["--channel", "97"]).channel_key, "dailybrief")

    def test_all_four_broadcast_segments_and_speech_bubbles(self) -> None:
        ch = self.make_channel()
        priorities = self.draw(ch, 1)
        for needle in ("CH 97", "DAILY BRIEFING BROADCAST", "TODAY'S PRIORITIES", "MITTENS",
                       "Good morning!", "First fictional task", "[x] Second fictional task"):
            self.assertIn(needle, priorities)
        appointments = self.draw(ch, SEGMENT_SECONDS + 1)
        for needle in ("YOUR DAY", "UPCOMING APPOINTMENTS", "Example dentist appointment",
                       "Example Dental Clinic", "OSRM basic estimate, no live traffic", "leave 9:37 AM"):
            self.assertIn(needle, appointments)
        weather_text = self.draw(ch, 2 * SEGMENT_SECONDS + 1)
        for needle in ("WEATHER WATCH", "BAROMETER BEA", "5-DAY FORECAST", "Light snow",
                       "Tue", "Wed", "Thu", "Fri", "Sat", "Snow showers likely", "Winter Weather Advisory"):
            self.assertIn(needle, weather_text)
        headlines = self.draw(ch, 3 * SEGMENT_SECONDS + 1)
        for needle in ("THE HEADLINES", "HEADLINES - SOURCED REPORTING", "Example headline about weather",
                       "Example Wire", "MITTENS"):
            self.assertIn(needle, headlines)

    def test_sizes_and_ascii_fallback(self) -> None:
        for w, h in ((80, 30), (120, 40), (160, 50), (80, 24)):
            ch = self.make_channel(w, h, ascii_only=True)
            for t, needle in ((1, "TODAY'S PRIORITIES"), (13, "YOUR DAY"),
                              (25, "5-DAY FORECAST"), (37, "THE HEADLINES")):
                text = self.draw(ch, t, w, h, ascii_only=True)
                self.assertIn(needle, text, (w, h, t))
                self.assertTrue(all(ord(c) < 128 for c in text), (w, h, t))

    def test_privacy_reminder_and_missing_data_states(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_PRIVACY": "1"}):
            ch = self.make_channel()
            apt_text = self.draw(ch, 13)
            self.assertNotIn("Example dentist appointment", apt_text)
            self.assertNotIn("Example Dental Clinic", apt_text)
            self.assertIn("Appointment 10:00 AM", apt_text)
        ch = self.make_channel()
        ch.now_override = datetime(2027, 1, 5, 15, 25, tzinfo=timezone.utc)
        ch._reload()
        text = self.draw(ch, 13)
        self.assertIn("LEAVE IN 15 MIN", text)
        self.assertIn("Example dentist appointment", text)
        # Missing/malformed weather and empty news show explicit unavailable copy.
        self.write_all(tasks={
            "date": "Tuesday, January 5, 2027", "tasks": [], "news": [], "appointments": [],
        }, weather_data=False)
        ch = self.make_channel()
        self.assertIn("WEATHER UNAVAILABLE", self.draw(ch, 25))
        self.assertIn("No verified forecast data", self.draw(ch, 25))
        self.assertIn("NO FRESH HEADLINES AVAILABLE", self.draw(ch, 37))
        self.assertIn("No appointments today", self.draw(ch, 13))
        self.assertIn("No tasks on today's list", self.draw(ch, 1))
        with open(self.weather_path, "w", encoding="utf-8") as handle:
            handle.write("{broken")
        self.assertIn("WEATHER UNAVAILABLE", self.draw(ch, 25))

    def test_stale_weather_and_refresh_key_and_preview(self) -> None:
        self.write_all(weather_data=weather(generated_at="2027-01-05T03:00:00-06:00"))
        ch = self.make_channel()
        ch.now_override = datetime(2027, 1, 5, 14, 0, tzinfo=timezone.utc)
        ch._reload()
        text = self.draw(ch, 25)
        self.assertIn("weather as of 3:00 AM", text)
        self.assertIn("ALERT:", text)
        self.assertTrue(ch.handle_key(ord("r")))
        self.assertFalse(ch.handle_key(ord("x")))
        preview = Frame(30, 8)
        from channels.dailybrief import draw_briefing_preview
        draw_briefing_preview(preview, 1, 1, 27, 5, 1.0, ascii_only=False)
        self.assertIn("CH 97 DAILY BRIEFING", preview.to_text())


if __name__ == "__main__":
    unittest.main()
