"""Tests for the local, read-only private insights reader (synthetic data only)."""

from __future__ import annotations

import copy
import json
import os
import stat
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import insights
from channels import create_channel
from engine import Frame

NOW = datetime(2027, 1, 5, 14, 0, tzinfo=timezone.utc)
TODAY = NOW.date()


def preferences(**overrides):
    base = {
        "schema_version": 1,
        "enabled": True,
        "personalization": {
            "approved_only": True,
            "require_expiration": True,
            "max_personalized_fraction": 0.5,
            "allowed_sources": ["chatgpt", "muse"],
            "excluded_topics": [],
        },
        "privacy": {
            "excluded_categories": list(insights.REQUIRED_EXCLUSIONS),
            "allow_raw_conversations": False,
            "allow_sensitive_inference": False,
            "allow_external_profile_export": False,
            "allow_public_repo_export": False,
            "allow_household_private_details": False,
        },
        "news": {
            "max_age_hours": 72,
            "require_source_url": True,
            "require_published_at": True,
            "separate_fact_and_analysis": True,
            "deduplicate": True,
            "fallback": "unpersonalized",
        },
        "weather": {
            "enabled": True,
            "location_source": "existing-local-config",
            "require_observed_or_forecast_at": True,
        },
    }
    for key, value in overrides.items():
        base[key] = value
    return base


def approval(status="approved", approved_by="owner", approved_on="2027-01-01", expires_on="2027-02-01"):
    return {
        "status": status,
        "approved_by": approved_by,
        "approved_on": approved_on,
        "expires_on": expires_on,
    }


def entry(identifier="chatgpt-weather", topic="weather", label="Weather and forecasts",
          keywords=None, approval_obj=None, **overrides):
    obj = {
        "id": identifier,
        "topic": topic,
        "label": label,
        "keywords": ["weather", "forecast"] if keywords is None else keywords,
        "approval": approval() if approval_obj is None else approval_obj,
    }
    obj.update(overrides)
    return obj


def source_doc(source="chatgpt", entries=None, updated_on="2027-01-05"):
    return {
        "schema_version": 1,
        "source": source,
        "updated_on": updated_on,
        "insights": [entry()] if entries is None else entries,
    }


def story(identifier, headline, detail="", source="Example Wire", url=None, published=None,
          priority="normal", **overrides):
    obj = {
        "id": identifier,
        "headline": headline,
        "detail": detail,
        "source": source,
        "url": f"https://example.invalid/news/{identifier}" if url is None else url,
        "published_at": (NOW - timedelta(hours=1)).isoformat() if published is None else published,
        "ts": (NOW - timedelta(hours=1)).isoformat() if published is None else published,
        "priority": priority,
        "expires": "",
    }
    obj.update(overrides)
    return obj


class InsightsFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "insights"
        (self.root / "editorial").mkdir(parents=True)
        (self.root / "sources").mkdir(parents=True)
        self.write_preferences(preferences())
        self.write_source("chatgpt", source_doc("chatgpt", [entry()]))
        self.write_source("muse", source_doc("muse", []))
        env = {
            "CATFLIX_INSIGHTS_DIR": str(self.root),
            "CATFLIX_INSIGHTS_DISABLED": "0",
        }
        patcher = mock.patch.dict(os.environ, env, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_json(self, path: Path, data) -> None:
        path.write_text(json.dumps(data), encoding="utf-8")

    def write_preferences(self, data) -> None:
        self.write_json(self.root / "editorial" / "preferences.json", data)

    def write_source(self, source: str, data) -> None:
        self.write_json(self.root / "sources" / f"{source}.json", data)

    def snapshot(self, **kwargs):
        return insights.load_insights(now=NOW, today=TODAY, **kwargs)


class ValidationTests(InsightsFixture):
    def test_valid_snapshot_and_preferences_validation(self) -> None:
        snap = self.snapshot()
        self.assertTrue(snap.valid)
        self.assertTrue(snap.enabled)
        self.assertEqual(snap.status, "ok")
        self.assertTrue(snap.preferences_valid)
        self.assertEqual([t["topic"] for t in insights.eligible_topics(snap, today=TODAY)], ["weather"])
        bad_docs = []
        d = preferences(); d["schema_version"] = 2; bad_docs.append(d)
        d = preferences(); d["extra"] = 1; bad_docs.append(d)
        d = preferences(); d["personalization"]["max_personalized_fraction"] = 0.51; bad_docs.append(d)
        d = preferences(); d["personalization"]["approved_only"] = False; bad_docs.append(d)
        d = preferences(); d["privacy"]["excluded_categories"].pop(); bad_docs.append(d)
        d = preferences(); d["privacy"]["allow_sensitive_inference"] = True; bad_docs.append(d)
        d = preferences(); d["news"]["max_age_hours"] = 0; bad_docs.append(d)
        d = preferences(); d["news"]["fallback"] = "personalized"; bad_docs.append(d)
        d = preferences(); d["weather"]["location_source"] = "browser"; bad_docs.append(d)
        for doc in bad_docs:
            with self.assertRaises(insights.InsightsValidationError):
                insights.validate_preferences(doc)

    def test_source_schema_and_semantic_validation(self) -> None:
        for doc, name in (
            (source_doc(updated_on="2027-02-30"), "chatgpt"),
            (source_doc(source="muse"), "chatgpt"),
            (source_doc(entries=[entry(id="Bad_ID")]), "chatgpt"),
            (source_doc(entries=[entry(), entry()]), "chatgpt"),  # duplicate ID
            (source_doc(entries=[entry(keywords=["a", "a"])]), "chatgpt"),
            (source_doc(entries=[entry(keywords=["x"] * 9)]), "chatgpt"),
            (source_doc(entries=[entry(label="bad\nlabel")]), "chatgpt"),
            (source_doc(entries=[entry(approval_obj=approval(approved_by=None))]), "chatgpt"),
            (source_doc(entries=[entry(approval_obj=approval(approved_on="2027-02-01", expires_on="2027-02-01"))]), "chatgpt"),
            (source_doc(entries=[entry(approval_obj=approval(status="pending", approved_by="owner", approved_on=None, expires_on=None))]), "chatgpt"),
            (source_doc(entries=[entry(approval_obj=approval(status="revoked", approved_on="2027-01-01", expires_on=None))]), "chatgpt"),
            (source_doc(entries=[entry(extra="x")]), "chatgpt"),
        ):
            with self.assertRaises(insights.InsightsValidationError):
                insights.validate_source_document(doc, name)

    def test_missing_and_malformed_files_fail_closed(self) -> None:
        self.write_preferences(preferences())
        (self.root / "sources" / "muse.json").unlink()
        snap = self.snapshot()
        self.assertFalse(snap.valid)
        self.assertFalse(snap.enabled)
        self.assertEqual(snap.status, "missing")
        self.assertEqual(insights.eligible_topics(snap, today=TODAY), [])
        # Malformed preferences must not keep personalization usable.
        self.write_source("muse", source_doc("muse", []))
        (self.root / "editorial" / "preferences.json").write_text("{broken", encoding="utf-8")
        snap = self.snapshot()
        self.assertFalse(snap.valid)
        self.assertFalse(snap.enabled)
        self.assertIsNone(snap.preferences)
        self.assertEqual(snap.status, "malformed")
        # Default directory missing is fail-closed too.
        snap2 = insights.load_insights(insights_dir=os.path.join(self.tmp.name, "absent"), now=NOW)
        self.assertFalse(snap2.enabled)
        self.assertEqual(snap2.status, "missing")

    def test_disabled_by_env_and_preferences(self) -> None:
        self.write_preferences(preferences(enabled=False))
        snap = self.snapshot()
        self.assertTrue(snap.valid)
        self.assertFalse(snap.enabled)
        self.assertEqual(snap.status, "disabled")
        self.assertTrue(snap.preferences_valid)
        self.assertEqual(insights.eligible_topics(snap, today=TODAY), [])
        with mock.patch.dict(os.environ, {"CATFLIX_INSIGHTS_DISABLED": "1"}):
            snap2 = self.snapshot()
            self.assertFalse(snap2.valid)
            self.assertFalse(snap2.enabled)
            self.assertEqual(snap2.reason, "disabled_by_env")

    def test_approval_expiry_revocation_and_exclusions(self) -> None:
        entries = [
            entry(id="chatgpt-ok", topic="weather", keywords=["weather"]),
            entry(id="chatgpt-expired", topic="expired-topic", keywords=["stale"],
                  approval_obj=approval(approved_on="2026-01-01", expires_on="2027-01-05")),  # expires_on exclusive
            entry(id="chatgpt-pending", topic="pending-topic", keywords=["pending"],
                  approval_obj=approval(status="pending", approved_by=None, approved_on=None, expires_on=None)),
            entry(id="chatgpt-revoked", topic="revoked-topic", keywords=["revoked"],
                  approval_obj=approval(status="revoked")),
            entry(id="chatgpt-other", topic="other-topic", keywords=["other"]),
        ]
        self.write_source("chatgpt", source_doc("chatgpt", entries))
        self.write_source("muse", source_doc("muse", [
            entry(id="muse-current", topic="current-events", keywords=["news", "public"]),
            # A revocation in one source overrides an approval in the other.
            entry(id="muse-revoke-weather", topic="weather", keywords=["weather"],
                  approval_obj=approval(status="revoked")),
            entry(id="muse-health", topic="health-topic", label="My medication schedule",
                  keywords=["diagnosis"]),
        ]))
        self.write_preferences(preferences(
            personalization=dict(preferences()["personalization"], excluded_topics=["other-topic"]),
        ))
        snap = self.snapshot()
        eligible = insights.eligible_topics(snap, today=TODAY)
        self.assertEqual([t["topic"] for t in eligible], ["current-events"])
        # Selection-time expiry recheck: advance beyond expires_on even if snapshot is old.
        self.write_preferences(preferences())
        self.write_source("chatgpt", source_doc("chatgpt", [
            entry(id="chatgpt-ok", topic="weather", keywords=["weather"]),
        ]))
        self.write_source("muse", source_doc("muse", []))
        snap = self.snapshot()
        self.assertEqual([t["topic"] for t in insights.eligible_topics(snap, today=TODAY)], ["weather"])
        self.assertEqual(insights.eligible_topics(snap, today=date(2027, 2, 1)), [])

    def test_topic_dedup_across_sources_and_keyword_union(self) -> None:
        self.write_source("chatgpt", source_doc("chatgpt", [
            entry(id="chatgpt-weather", topic="weather", keywords=["weather", "forecast"]),
        ]))
        self.write_source("muse", source_doc("muse", [
            entry(id="muse-weather", topic="weather", keywords=["storm", "forecast"]),
        ]))
        snap = self.snapshot()
        topics = insights.eligible_topics(snap, today=TODAY)
        self.assertEqual(len(topics), 1)
        self.assertEqual(topics[0]["keywords"], ["weather", "forecast", "storm"])
        stories = [
            story("s1", "Weather forecast improves", source="A", priority="normal"),
            story("s2", "Storm watch issued", source="B", priority="normal"),
            story("s3", "Unrelated city council update", source="C", priority="normal"),
        ]
        picked = insights.select_news(stories, snapshot=snap, now=NOW, today=TODAY)
        self.assertEqual(len(picked), 3)
        # Matching both sources must not multiply weight: ceiling is floor(3*0.5)=1,
        # not two personalized slots.
        self.assertEqual(sum(1 for s in picked if s["personalized"]), 1)


class NewsSelectionTests(InsightsFixture):
    def test_public_story_validation_freshness_url_and_provenance(self) -> None:
        snap = self.snapshot()
        now = NOW
        stories = [
            story("good", "Weather forecast improves", source="Wire"),
            story("stale", "Weather old", published=(now - timedelta(hours=73)).isoformat()),
            story("badurl", "Weather bad url", url="javascript:alert(1)"),
            story("nourl", "Weather no url", url=""),
            story("nopub", "Weather no published", published_at="", ts=""),
            story("badsource", "Weather no source", source=""),
            story("future", "Weather future", published=(now + timedelta(hours=2)).isoformat()),
        ]
        picked = insights.select_news(stories, snapshot=snap, now=now, today=TODAY)
        self.assertEqual([s["id"] for s in picked], ["good"])
        self.assertFalse(picked[0]["personalized"])  # one story => floor(1 * 0.5) = 0
        self.assertEqual(picked[0]["url"], "https://example.invalid/news/good")
        self.assertIn("published_at", picked[0])

    def test_dedup_prefers_primary_and_marks_corroboration(self) -> None:
        self.write_preferences(preferences(enabled=False))
        snap = self.snapshot()
        stories = [
            story("dup1", "Weather forecast improves", source="Wire A", priority="normal"),
            story("dup2", "Weather forecast improves!", source="Wire B", priority="normal"),
            story("primary", "Weather forecast improves", source="Official", priority="normal", primary=True,
                  url="https://example.invalid/news/primary"),
            story("other", "Other story", source="Wire A", priority="normal"),
        ]
        picked = insights.select_news(stories, snapshot=snap, now=NOW, today=TODAY)
        self.assertEqual(picked[0]["id"], "primary")
        self.assertTrue(picked[0]["corroborated"])
        self.assertEqual(len(picked), 2)
        self.assertTrue(all(not item["personalized"] for item in picked))

    def test_personalized_ceiling_half_for_all_sizes(self) -> None:
        self.write_source("chatgpt", source_doc("chatgpt", [
            entry(id="chatgpt-weather", topic="weather", keywords=["weather"]),
        ]))
        snap = self.snapshot()
        for total in range(1, 9):
            stories = [
                story(f"p{i}", f"Weather forecast update {i}", source=f"Wire {i}")
                for i in range(total)
            ]
            # Add one matching story and one nonmatching; count ceiling.
            picked = insights.select_news(stories, snapshot=snap, now=NOW, today=TODAY)
            personal = sum(1 for s in picked if s.get("personalized"))
            ceiling = int(total * 0.5)
            self.assertLessEqual(personal, ceiling, total)
            self.assertGreaterEqual(len(picked) - personal, total - ceiling, total)
            self.assertEqual(len(picked), total)

    def test_personalization_ranks_matching_stories_without_exposing_reason(self) -> None:
        snap = self.snapshot()
        stories = [
            story("plain", "City council meets tonight", source="Wire A", priority="normal"),
            story("match", "Weather forecast: rain expected", source="Wire B", priority="normal"),
            story("match2", "Another weather forecast update", source="Wire C", priority="normal"),
            story("plain2", "Library book sale", source="Wire D", priority="normal"),
        ]
        picked = insights.select_news(stories, snapshot=snap, now=NOW, today=TODAY)
        personal = [s["id"] for s in picked if s["personalized"]]
        self.assertEqual(personal, ["match", "match2"])  # floor(4 * 0.5) = 2
        self.assertEqual(len(picked), 4)
        self.assertNotIn("reason", picked[0])
        self.assertNotIn("topic", picked[0])
        self.assertNotIn("profile", picked[0])

    def test_disabled_or_invalid_snapshot_returns_unpersonalized_fallback(self) -> None:
        snap = self.snapshot()
        legacy = [
            story("a", "Weather forecast one", url="", published_at="", ts="2027-01-05T07:00:00-06:00"),
            story("b", "Weather forecast two", url="", published_at="", ts="2027-01-05T07:00:00-06:00"),
        ]
        # Disabled preferences still validate public controls, so items without
        # required URL are removed rather than fabricated.
        self.write_preferences(preferences(enabled=False))
        disabled_snap = self.snapshot()
        picked = insights.select_news(legacy, snapshot=disabled_snap, now=NOW, today=TODAY)
        self.assertEqual(picked, [])
        # Missing controls fail closed to the legacy unpersonalized order.
        missing_snap = insights.load_insights(insights_dir=os.path.join(self.tmp.name, "absent"), now=NOW)
        picked_missing = insights.select_news(legacy, snapshot=missing_snap, now=NOW, today=TODAY)
        self.assertEqual([s["id"] for s in picked_missing], ["a", "b"])
        self.assertEqual(picked_missing[0], legacy[0])

    def test_channels_use_reader_and_fail_closed_on_malformed_insights(self) -> None:
        tasks_path = Path(self.tmp.name) / "tasks.json"
        weather_path = Path(self.tmp.name) / "weather.json"
        data = {
            "date": "Tuesday, January 5, 2027",
            "generated_at": "2027-01-05T07:48:00-06:00",
            "tasks": [{"id": "t1", "title": "Fictional task", "done": False}],
            "news": [
                story("n1", "Weather forecast improves", detail="Sample detail", source="Example Wire",
                      priority="high"),
                story("n2", "City council meets tonight", source="Example Wire", priority="normal"),
                story("n3", "Weather forecast later", source="Example Wire", priority="normal"),
            ],
            "appointments": [],
        }
        tasks_path.write_text(json.dumps(data), encoding="utf-8")
        weather_path.write_text(json.dumps({"generated_at": "2027-01-05T07:48:00-06:00",
                                            "source": "fictional"}), encoding="utf-8")
        env = {
            "CATFLIX_TASKS_FILE": str(tasks_path),
            "CATFLIX_TASKS_NO_GIT": "1",
            "CATFLIX_WEATHER_FILE": str(weather_path),
        }
        with mock.patch.dict(os.environ, env, clear=False):
            ch97 = create_channel("97", 80, 30)
            ch97.now_override = NOW
            ch97._reload()
            self.assertTrue(ch97.insights.enabled)
            self.assertEqual(sum(1 for n in ch97.news if n.get("personalized")), 1)
            ch97.time = 37.0
            frame = Frame(80, 30)
            ch97.draw(frame)
            text = frame.to_text()
            self.assertIn("Weather forecast improves", text)
            self.assertIn("Example Wire", text)
            self.assertIn("published", text)
            self.assertNotIn("personalized", text.lower())

            ch98 = create_channel("tasks", 80, 30)
            ch98.now_override = NOW
            ch98._reload()
            self.assertTrue(ch98.insights.enabled)
            self.assertEqual(sum(1 for n in ch98.news if n.get("personalized")), 1)
            ch98.time = 1.0
            frame2 = Frame(80, 30)
            ch98.draw(frame2)
            text2 = frame2.to_text()
            self.assertIn("Weather forecast improves", text2)
            self.assertNotIn("personalized", text2.lower())

            # Corrupt preferences: personalization fails closed, but legacy
            # unpersonalized stories still render (no crash).
            (self.root / "editorial" / "preferences.json").write_text("{broken", encoding="utf-8")
            ch97._reload()
            self.assertFalse(ch97.insights.enabled)
            self.assertEqual(len(ch97.news), 3)
            self.assertFalse(any(n.get("personalized") for n in ch97.news))
            ch97.time = 37.0
            frame3 = Frame(80, 30)
            ch97.draw(frame3)
            self.assertIn("Weather forecast improves", frame3.to_text())


if __name__ == "__main__":
    unittest.main()
