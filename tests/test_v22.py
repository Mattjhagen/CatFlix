"""CatFlix v2.2 tests: retro TV guide, CH18 news broadcast, RSS/Atom service."""

from __future__ import annotations

import curses
import json
import os
import random
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import news
from channels import CHANNELS, SCRIPTED_KEYS, create_channel, guide_items, normalize_channel
from channels.news import (
    ANCHORS,
    NewsChannel,
    dialogue_turns,
    wrap_bubble_text,
)
from engine import (
    Frame,
    HeadlessRenderer,
    NAVY,
    NAVY_CYAN,
    NAVY_DIM,
    NAVY_GOLD,
    NAVY_RED,
    SELECT_BAR,
    ShowController,
    display_width,
)
from news import NewsService, dedupe_items, format_published, parse_feed, sanitize_text
from tests.test_cli import FakeScreen, _can_pty, _restored, _run_pty

GUIDE_GUIDE_STYLES = {NAVY, NAVY_CYAN, NAVY_DIM, NAVY_GOLD, NAVY_RED, SELECT_BAR}
GUIDE_SIZES = (
    (40, 12), (80, 24), (80, 30), (120, 40),
    (128, 48), (160, 50), (240, 67),
)
NEWS_SIZES = GUIDE_SIZES
FIXED_NOW = 1766580000.0  # deterministic local date/time for layout text

SAMPLE_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Test Wire</title>
<item>
  <title>Comet spotted over the plains</title>
  <link>https://example.invalid/comet</link>
  <description>&lt;p&gt;Scientists observed a &lt;b&gt;bright comet&lt;/b&gt;.</description>
  <pubDate>Wed, 24 Dec 2025 12:00:00 GMT</pubDate>
</item>
<item>
  <title>Comet spotted over the plains</title>
  <description>Duplicate story.</description>
</item>
</channel></rss>"""

SAMPLE_ATOM = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<entry>
  <title>Local library adds a reading room</title>
  <link rel="alternate" href="https://example.invalid/library"/>
  <summary>The library says the room opens next month.</summary>
  <published>2025-12-24T10:30:00Z</published>
</entry>
</feed>"""

MALICIOUS_RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
<item>
  <title>\x1b[31mALERT\x1b[0m &lt;script&gt;alert(1)&lt;/script&gt;Cat\nNews&#8203;</title>
  <description>&lt;img src=x onerror=alert(1)&gt;\x07 &amp;lt;b&amp;gt;bold&amp;lt;/b&amp;gt; \x1b]0;title\x07</description>
  <pubDate>not a date</pubDate>
</item>
</channel></rss>"""


def make_items() -> list:
    return [
        {
            "title": "Comet spotted over the plains",
            "summary": "Scientists observed a bright comet in the night sky.",
            "link": "https://example.invalid/comet",
            "source": "Test Wire",
            "category": "science",
            "published": "2025-12-24T12:00:00+00:00",
            "published_ts": 1766577600.0,
        },
        {
            "title": "City council approves a new park",
            "summary": "The park will include a fenced dog run and a small pond.",
            "link": "https://example.invalid/park",
            "source": "Local Daily",
            "category": "local",
            "published": "2025-12-24T11:00:00+00:00",
            "published_ts": 1766574000.0,
        },
    ]


def make_cached_service(tmp: str, items: list, fetched_at: float, now: float, **kwargs) -> NewsService:
    os.makedirs(tmp, exist_ok=True)
    path = os.path.join(tmp, "news_cache.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"version": 1, "fetched_at": fetched_at, "items": items, "sources": []}, handle)
    return NewsService(
        cache_path=path, network_enabled=False, now_fn=lambda: now, **kwargs
    )


def make_app(w: int = 120, h: int = 40, start: str = "mice", **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.CatFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, **kwargs,
    )
    return app, app.controller, renderer, screen


class GuideLayoutV22Tests(unittest.TestCase):
    def test_full_screen_guide_layout_all_sizes_colors_and_clipping(self) -> None:
        for w, h in GUIDE_SIZES:
            for ascii_only in (False, True):
                for vulnwatch in (False, True):
                    items = guide_items(vulnwatch)
                    for selected in (0, len(items) - 1):
                        with self.subTest(size=(w, h), ascii=ascii_only, vuln=vulnwatch, sel=selected):
                            frame = Frame(w, h, ascii_only)
                            catflix.draw_guide(
                                frame, selected, "mice", 1.0,
                                ascii_only=ascii_only, vulnwatch=vulnwatch,
                                vulnwatch_status="ONLINE - 2 OPEN",
                                profile_label="ECO 12FPS", now=FIXED_NOW,
                            )
                            text = frame.to_text()
                            self.assertGreater(frame.nonblank(), 0)
                            self.assertIn("CATFLIX", text)
                            for word in items[selected]["name"].upper().split():
                                self.assertIn(word, text)
                            # Full-screen dark blue background: every cell
                            # outside the preview box uses a navy/selection style.
                            metrics = catflix._guide_metrics(w, h)
                            px, py, pw, ph = metrics["preview"] if not metrics["tiny"] else (0, 0, 0, 0)
                            for idx, style in enumerate(frame.styles):
                                if style in GUIDE_GUIDE_STYLES:
                                    continue
                                yy, xx = divmod(idx, w)
                                self.assertTrue(
                                    px <= xx < px + pw and py <= yy < py + ph,
                                    f"non-guide style {style} outside preview at {(xx, yy)} ({w}x{h})",
                                )
                            self.assertEqual(len(frame.styles), w * h)
                            # Current local date and time.
                            if w >= 40:
                                self.assertRegex(text, r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
                            # Playback profile/status indicators.
                            if w >= 60:
                                self.assertIn("ECO 12FPS", text)
                                self.assertIn("PLAYING", text)
                            # The selected channel cell and selected program cell
                            # use the high-contrast golden selection style.
                            grid = catflix._guide_grid_layout(w)
                            selected_cell_w = int(grid["columns"][0]["width"])
                            best_bar = 0
                            for row_y in range(h):
                                base = row_y * w
                                sel_cells = sum(1 for s in frame.styles[base:base + w] if s == SELECT_BAR)
                                best_bar = max(best_bar, sel_cells)
                            self.assertGreaterEqual(best_bar, selected_cell_w, (w, h))
                            if ascii_only:
                                self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
                            if w >= 50:
                                self.assertIn("CHANNEL GUIDE", text)
                            if vulnwatch and selected == 0:
                                self.assertIn("VULNWATCH", text)
                                self.assertIn("CH 00", text)
                                self.assertIn("SAFE PREVIEW", text)
                                if w >= 80:
                                    self.assertIn("ONLINE - 2 OPEN", text)
                                else:
                                    self.assertIn("ONLINE - 2", text)
                            if not vulnwatch:
                                self.assertNotIn("VULNWATCH", text)
                                self.assertNotIn("CH 00", text)

    def test_physical_80x30_guide_is_prioritized(self) -> None:
        items = guide_items(True)
        index = [i["key"] for i in items].index("news")
        frame = Frame(80, 30)
        catflix.draw_guide(
            frame, index, "mice", 1.2, vulnwatch=True,
            vulnwatch_status="ONLINE", profile_label="ECO 12FPS", now=FIXED_NOW,
        )
        metrics = catflix._guide_metrics(80, 30)
        self.assertFalse(metrics["tiny"])
        self.assertEqual(metrics["list_top"], 14)
        self.assertGreaterEqual(metrics["visible"], 12)
        self.assertGreater(metrics["preview"][2], 20)
        self.assertGreater(metrics["info"][2], 30)
        text = frame.to_text()
        self.assertIn("CH 18 · CATFLIX NEWS NETWORK", text)
        self.assertIn("REAL NEWS FEED", text)
        self.assertIn("CHANNEL GUIDE", text)
        self.assertIn("PLAYING", text)
        self.assertIn("ECO 12FPS", text)

    def test_preview_is_clipped_to_its_own_viewport(self) -> None:
        for key in ("mice", "arcade", "news", "vulnwatch"):
            for pw, ph in ((16, 4), (24, 6), (40, 9)):
                with self.subTest(key=key, size=(pw, ph)):
                    frame = Frame(60, 20)
                    frame.clear(NAVY)
                    x, y = 5, 3
                    catflix._draw_guide_preview(
                        frame, key, x, y, pw, ph, 1.3, False,
                        vulnwatch_status="ONLINE", news_snapshot={"items": make_items(), "status": "live", "stale": False, "status_text": "LIVE NEWS"},
                    )
                    # Nothing outside the inner preview rectangle may change.
                    inner = set()
                    for yy in range(y + 1, y + ph - 1):
                        for xx in range(x + 1, x + pw - 1):
                            inner.add(yy * frame.w + xx)
                    changed = [i for i, (ch, st) in enumerate(zip(frame.chars, frame.styles)) if ch != " " or st != NAVY]
                    self.assertTrue(changed, "preview must draw inside its viewport")
                    self.assertTrue(all(i in inner for i in changed), "preview leaked outside its viewport")
                    self.assertGreater(frame.nonblank(), 0)

    def test_preview_updates_on_selection_and_animates(self) -> None:
        items = guide_items(False)
        a_key = items[0]["key"]
        b_key = items[8]["key"]
        frame_a = Frame(120, 40)
        frame_b = Frame(120, 40)
        frame_c = Frame(120, 40)
        catflix.draw_guide(frame_a, 0, "mice", 1.0, now=FIXED_NOW)
        catflix.draw_guide(frame_b, 8, "mice", 1.0, now=FIXED_NOW)
        catflix.draw_guide(frame_c, 0, "mice", 2.4, now=FIXED_NOW)
        self.assertNotEqual(frame_a.chars, frame_b.chars, "selection must change the preview/info")
        self.assertNotEqual(frame_a.chars, frame_c.chars, "preview must animate with time")
        self.assertIn(items[0]["name"].upper(), frame_a.to_text())
        self.assertIn(items[8]["name"].upper(), frame_b.to_text())
        self.assertNotEqual(a_key, b_key)

    def test_ch00_preview_is_safe_informational_only(self) -> None:
        frame = Frame(120, 40)
        catflix.draw_guide(
            frame, 0, "mice", 2.0, vulnwatch=True,
            vulnwatch_status="ONLINE - 2 OPEN", now=FIXED_NOW,
        )
        text = frame.to_text()
        self.assertIn("CH 00 · VULNWATCH", text)
        self.assertIn("SAFE PREVIEW", text)
        self.assertIn("INFORMATIONAL PREVIEW ONLY", text)
        self.assertIn("SAFE PREVIEW - NO SESSION", text)
        self.assertNotIn("Traceback", text)

    def test_guide_scrolling_window_and_smooth_scroll_app(self) -> None:
        total, visible = 99, 11
        for selected in (0, 5, 50, 98):
            start = catflix._guide_scroll_window(total, visible, selected, None)
            self.assertLessEqual(selected - start, visible - 1)
            self.assertLessEqual(start, selected)
            self.assertGreaterEqual(start, 0)
            self.assertLessEqual(start + visible, total)
        # Scrolling offset is clamped during an ease and keeps selection visible.
        start = catflix._guide_scroll_window(total, visible, 98, 0.0)
        self.assertEqual(start, 88)
        app, ctrl, renderer, _screen = make_app(80, 30, start="mice")
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        target = float(catflix.guide_scroll_target(80, 30, len(app.guide_items()), app.guide_selected))
        self.assertEqual(app._guide_scroll, target)
        app.guide_selected = len(app.guide_items()) - 1
        new_target = float(catflix.guide_scroll_target(80, 30, len(app.guide_items()), app.guide_selected))
        self.assertGreater(new_target, target)
        before = app._guide_scroll
        app._update_guide_scroll(0.02)
        self.assertGreater(app._guide_scroll, before)
        self.assertLess(app._guide_scroll, new_target)
        for _ in range(80):
            app._update_guide_scroll(0.05)
        self.assertAlmostEqual(app._guide_scroll, new_target, places=2)

    def test_guide_cancel_preserves_previous_channel_and_spotlight_navigation(self) -> None:
        app, ctrl, renderer, _screen = make_app(120, 40, start="fireplace")
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(27)
        self.assertFalse(app.guide_open)
        self.assertEqual(ctrl.channel_key, "fireplace")
        self.assertEqual(app.guide_from_key, "fireplace")

        # Spotlight navigation in the guide: next/back move, Top selects.
        app.handle_key(curses.KEY_LEFT)
        start = app.guide_selected
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        self.assertEqual(app.guide_selected, start + 1)
        app._handle_spotlight_action(SimpleNamespace(kind="back"))
        self.assertEqual(app.guide_selected, start)
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        chosen = app.guide_items()[app.guide_selected]["key"]
        app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
        self.assertFalse(app.guide_open)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, chosen)
        # Double-click Top also selects the highlighted channel in the guide.
        app.handle_key(curses.KEY_LEFT)
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        chosen2 = app.guide_items()[app.guide_selected]["key"]
        app._handle_spotlight_action(SimpleNamespace(kind="pointer_double"))
        self.assertFalse(app.guide_open)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, chosen2)


class NewsFeedTests(unittest.TestCase):
    def test_rss_and_atom_parsing_attribution_and_dedup(self) -> None:
        rss_items = parse_feed(SAMPLE_RSS, source_name="Test Wire", category="science")
        self.assertEqual(len(rss_items), 2)
        first = rss_items[0]
        self.assertEqual(first["title"], "Comet spotted over the plains")
        self.assertEqual(first["summary"], "Scientists observed a bright comet.")
        self.assertEqual(first["source"], "Test Wire")
        self.assertEqual(first["category"], "science")
        self.assertEqual(first["published"], "2025-12-24T12:00:00+00:00")
        self.assertEqual(format_published(first["published"]), "2025-12-24 12:00 UTC")
        deduped = dedupe_items(rss_items)
        self.assertEqual(len(deduped), 1)
        self.assertEqual(dedupe_items([
            {"title": "Comet  Sighted!"}, {"title": "comet sighted"}, {"title": "Other"},
        ])[1]["title"], "Other")

        atom_items = parse_feed(SAMPLE_ATOM, source_name="Local Feed", category="local")
        self.assertEqual(len(atom_items), 1)
        self.assertEqual(atom_items[0]["title"], "Local library adds a reading room")
        self.assertEqual(atom_items[0]["summary"], "The library says the room opens next month.")
        self.assertEqual(atom_items[0]["link"], "https://example.invalid/library")
        self.assertEqual(atom_items[0]["published"], "2025-12-24T10:30:00+00:00")

    def test_malformed_and_malicious_feed_content_is_sanitized_or_rejected(self) -> None:
        self.assertEqual(parse_feed(b"<rss><channel><item><title>broken"), [])
        self.assertEqual(parse_feed(b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><rss><item><title>x</title></item></rss>'), [])
        self.assertEqual(parse_feed(b""), [])
        items = parse_feed(MALICIOUS_RSS, source_name="\x1b[31mEvil Feed\x1b[0m", category="world")
        self.assertEqual(len(items), 1)
        item = items[0]
        joined = item["title"] + " " + item["summary"] + " " + item["source"]
        self.assertNotIn("\x1b", joined)
        self.assertNotIn("\x07", joined)
        self.assertNotIn("<script", joined.lower())
        self.assertNotIn("onerror", joined.lower())
        self.assertNotIn("<b>", joined.lower())
        self.assertIn("ALERT", item["title"])
        self.assertIn("Cat News", item["title"])
        self.assertIn("bold", item["summary"])
        self.assertEqual(item["source"], "Evil Feed")
        self.assertEqual(item["published"], "")
        # Public sanitizer drops control/ANSI/HTML and enforces the limit.
        clean = sanitize_text("\x1b[31mHello\x07 <b>world</b>", 80)
        self.assertEqual(clean, "Hello world")
        self.assertLessEqual(len(sanitize_text("x" * 500, 40)), 40)

    def test_cache_atomic_write_offline_fallback_and_stale_label(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "news_cache.json")
            clock = [1000.0]
            calls = []

            def ok_fetcher(url, timeout, max_bytes):
                calls.append((url, timeout, max_bytes))
                return SAMPLE_RSS

            feeds = [{"category": "science", "name": "Test Wire", "url": "https://example.invalid/rss"}]
            svc = NewsService(
                cache_path=path, feeds=feeds, fetcher=ok_fetcher,
                timeout=1.5, max_bytes=2048, refresh_interval=900.0,
                now_fn=lambda: clock[0],
            )
            snap = svc.refresh_once()
            self.assertEqual(snap["status"], "live")
            self.assertFalse(snap["stale"])
            self.assertEqual(len(snap["items"]), 1)
            self.assertEqual(snap["items"][0]["source"], "Test Wire")
            self.assertEqual(snap["sources"][0]["status"], "ok")
            self.assertEqual(calls[0][1:], (1.5, 2048))
            self.assertTrue(os.path.exists(path))
            with open(path, "r", encoding="utf-8") as handle:
                cached = json.load(handle)
            self.assertEqual(cached["fetched_at"], 1000.0)
            self.assertEqual(len(cached["items"]), 1)
            self.assertFalse([name for name in os.listdir(tmp) if ".tmp." in name])

            # Failed refresh keeps the old cache; after the interval it is stale.
            def bad_fetcher(url, timeout, max_bytes):
                raise TimeoutError("timed out")

            svc.fetcher = bad_fetcher
            clock[0] = 1000.0 + 901.0
            snap2 = svc.refresh_once()
            self.assertEqual(len(snap2["items"]), 1, "offline refresh must keep cached stories")
            self.assertTrue(snap2["stale"])
            self.assertEqual(snap2["status"], "stale")
            self.assertIn("STALE", snap2["status_text"])

            # A fresh process loads the cache and labels old news stale.
            reloaded = NewsService(cache_path=path, network_enabled=False, now_fn=lambda: 3000.0)
            snap3 = reloaded.snapshot()
            self.assertEqual(len(snap3["items"]), 1)
            self.assertTrue(snap3["stale"])
            self.assertEqual(snap3["status_text"], "STALE CACHED NEWS")

            # A fresh cache inside the 15-minute window suppresses a new fetch.
            fresh_calls = []
            fresh = NewsService(
                cache_path=path, feeds=feeds,
                fetcher=lambda *a: (fresh_calls.append(1), SAMPLE_RSS)[1],
                refresh_interval=900.0, now_fn=lambda: 1000.0 + 60.0,
            )
            # The file on disk now holds fetched_at=1000.0 from the first run.
            fresh.activate()
            time.sleep(0.15)
            self.assertEqual(fresh_calls, [])
            fresh.stop()

    def test_partial_feed_failure_and_no_cache_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            feeds = [
                {"category": "science", "name": "Good Feed", "url": "https://good.invalid/rss"},
                {"category": "world", "name": "Bad Feed", "url": "https://bad.invalid/rss"},
            ]

            def fetcher(url, timeout, max_bytes):
                if "bad" in url:
                    raise OSError("offline")
                return SAMPLE_ATOM

            svc = NewsService(
                cache_path=os.path.join(tmp, "cache.json"), feeds=feeds, fetcher=fetcher,
                now_fn=lambda: 2000.0,
            )
            snap = svc.refresh_once()
            self.assertEqual(snap["status"], "live")
            self.assertEqual(len(snap["items"]), 1)
            statuses = {s["name"]: s["status"] for s in snap["sources"]}
            self.assertEqual(statuses, {"Good Feed": "ok", "Bad Feed": "error"})

            empty = NewsService(
                cache_path=os.path.join(tmp, "missing.json"), feeds=feeds,
                fetcher=lambda *a: (_ for _ in ()).throw(TimeoutError("down")),
                now_fn=lambda: 2000.0,
            )
            snap_empty = empty.refresh_once()
            self.assertEqual(snap_empty["items"], [])
            self.assertEqual(snap_empty["status"], "offline")
            self.assertIn("OFFLINE", snap_empty["status_text"])

    def test_network_timeout_and_response_size_are_bounded(self) -> None:
        class SlowHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(0.8)
                body = b"<rss></rss>"
                try:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        class BigHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b"x" * 5000
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        def serve(handler):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            return server

        slow = serve(SlowHandler)
        try:
            started = time.monotonic()
            with self.assertRaises(Exception):
                news._default_fetch(f"http://127.0.0.1:{slow.server_port}/slow", 0.15, 4096)
            self.assertLess(time.monotonic() - started, 1.0, "timeout must be bounded")
        finally:
            slow.shutdown()
            slow.server_close()

        big = serve(BigHandler)
        try:
            with self.assertRaises(ValueError):
                news._default_fetch(f"http://127.0.0.1:{big.server_port}/big", 2.0, 512)
        finally:
            big.shutdown()
            big.server_close()

    def test_background_worker_activation_refresh_interval_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cache.json")
            clock = [1000.0]
            calls = []

            def fetcher(url, timeout, max_bytes):
                calls.append(clock[0])
                return SAMPLE_ATOM

            feeds = [{"category": "local", "name": "Local Feed", "url": "https://local.invalid/rss"}]
            svc = NewsService(
                cache_path=path, feeds=feeds, fetcher=fetcher, refresh_interval=900.0,
                now_fn=lambda: clock[0],
            )
            # Polling does not happen when the channel is not active/previewed.
            svc.start()
            time.sleep(0.2)
            self.assertEqual(calls, [], "inactive news must not fetch")
            svc.stop()
            self.assertIsNone(svc._thread)

            # Activation wakes the worker and fetches once.
            svc.activate()
            deadline = time.monotonic() + 2.0
            while not calls and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(len(calls), 1)
            deadline = time.monotonic() + 2.0
            while svc.snapshot()["status"] != "live" and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(svc.snapshot()["status"], "live")
            svc.stop()
            self.assertIsNone(svc._thread)

            # Before 15 minutes no new fetch happens; after 15 minutes it does.
            clock[0] = 1100.0
            svc.activate()
            time.sleep(0.15)
            self.assertEqual(len(calls), 1)
            svc.stop()
            clock[0] = 1000.0 + 901.0
            svc.activate()
            deadline = time.monotonic() + 2.0
            while len(calls) < 2 and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(len(calls), 2)
            svc.stop()
            self.assertIsNone(svc._thread)
            self.assertFalse(any(t.name == "catflix-news" and t.is_alive() for t in threading.enumerate()))

            # Network-disabled services never start a fetching thread.
            offline = NewsService(cache_path=os.path.join(tmp, "none.json"), network_enabled=False)
            offline.activate()
            self.assertIsNone(offline._thread)
            self.assertEqual(offline.snapshot()["status"], "offline")
            offline.stop()

    def test_anchor_dialogue_is_deterministic_and_uses_only_verified_text(self) -> None:
        items = make_items()
        snap = {"items": items, "status": "live", "stale": False, "status_text": "LIVE NEWS"}
        turns_a = dialogue_turns(snap)
        turns_b = dialogue_turns(snap)
        self.assertEqual(turns_a, turns_b)
        text = " ".join(t[1] for t in turns_a)
        self.assertIn(items[0]["title"], text)
        self.assertIn(items[0]["summary"], text)
        self.assertIn("Test Wire", text)
        self.assertIn("2025-12-24 12:00 UTC", text)
        self.assertIn(items[1]["title"], text)
        self.assertTrue(all(t[0] in ANCHORS for t in turns_a))
        self.assertTrue(any(t[2] for t in turns_a))
        self.assertTrue(any((not t[2]) and "joke, not the news" in t[1] for t in turns_a))
        offline = dialogue_turns({"items": [], "status": "offline", "status_text": "NEWS OFFLINE"})
        offline_text = " ".join(t[1] for t in offline).lower()
        self.assertIn("offline", offline_text)
        self.assertIn("will not invent", offline_text)


class NewsChannelV22Tests(unittest.TestCase):
    def test_ch18_rendering_all_sizes_ascii_and_labeling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            svc = make_cached_service(tmp, make_items(), FIXED_NOW, FIXED_NOW)
            for w, h in NEWS_SIZES:
                for ascii_only in (False, True):
                    with self.subTest(size=(w, h), ascii=ascii_only):
                        channel = create_channel("news", w, h, ascii_only=ascii_only, rng=random.Random(3), news_service=svc)
                        assert isinstance(channel, NewsChannel)
                        frame = Frame(w, h, ascii_only)
                        for i in range(24):
                            channel.update(0.1)
                            frame.clear()
                            channel.draw(frame)
                        self.assertGreater(frame.nonblank(), 0)
                        if ascii_only:
                            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
                        self.assertIn(18, [int(c["number"]) for c in CHANNELS])
                        self.assertEqual([int(c["number"]) for c in CHANNELS][-1], 99)
                        self.assertEqual(normalize_channel("18"), "news")
                        self.assertEqual(normalize_channel("99"), "customerinfo")
                        if w >= 80 and h >= 24:
                            text = frame.to_text()
                            self.assertIn("ON AIR", text)
                            self.assertIn("CATFLIX NEWS NETWORK", text)
                            self.assertIn("REAL NEWS", text)
                            self.assertIn("TEST WIRE", text)
                            self.assertIn("FICTIONAL CAT ANCHORS", text)

    def test_speech_bubble_wrapping_and_no_overlap_with_anchors_ticker_hud(self) -> None:
        long_text = "\x1b[31mBreaking\x07 news " + "with a very long description " * 12
        for width in (6, 10, 20, 40):
            lines = wrap_bubble_text(long_text, width)
            self.assertTrue(lines)
            for line in lines:
                self.assertLessEqual(display_width(line), width)
                self.assertNotIn("\x1b", line)
                self.assertNotIn("\x07", line)
        with tempfile.TemporaryDirectory() as tmp:
            svc = make_cached_service(tmp, make_items(), FIXED_NOW, FIXED_NOW)
            for w, h in NEWS_SIZES:
                with self.subTest(size=(w, h)):
                    channel = NewsChannel(w, h, rng=random.Random(1), ui_visible=True, service=svc)
                    frame = Frame(w, h)
                    for _ in range(60):
                        channel.update(0.17)
                        frame.clear()
                        channel.draw(frame)
                        rect = channel.bubble_rect
                        anchor_top = min((a[1] for a in channel.anchor_rects), default=h)
                        self.assertIsNotNone(rect)
                        bx, by, bw, bh = rect
                        self.assertGreaterEqual(bx, 0)
                        self.assertGreaterEqual(by, 0)
                        self.assertLessEqual(bx + bw, w)
                        self.assertLessEqual(by + bh, h)
                        # Bubble stays above anchors, below HUD row 0, and
                        # never touches the lower third, ticker or HUD rows.
                        self.assertLess(by + bh, anchor_top + 1)
                        self.assertNotIn(0, range(by, by + bh))
                        self.assertNotIn(h - 1, range(by, by + bh))
                        self.assertLess(by + bh, channel.lower_rect[1])
                        self.assertNotIn(channel.ticker_y, range(by, by + bh))
                        for ax, ay, aw, ah in channel.anchor_rects:
                            overlap = not (bx + bw <= ax or ax + aw <= bx or by + bh <= ay or ay + ah <= by)
                            self.assertFalse(overlap, "bubble overlaps an anchor")
                        self.assertIn(0, channel.hud_rows)
                        self.assertIn(h - 1, channel.hud_rows)
                        self.assertNotIn(channel.ticker_y, channel.hud_rows)
                        self.assertLessEqual(channel.lower_rect[1] + channel.lower_rect[3], channel.ticker_y)
                        for ax, ay, aw, ah in channel.anchor_rects:
                            self.assertGreaterEqual(ax, 0)
                            self.assertGreaterEqual(ay, 0)
                            self.assertLessEqual(ax + aw, w)
                            self.assertLessEqual(ay + ah, h)
                            self.assertLessEqual(ay + ah, channel.ticker_y)
                            self.assertLess(ay, channel.hud_rows[-1])

    def test_news_channel_animates_and_labels_stale_and_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            live = make_cached_service(tmp, make_items(), FIXED_NOW, FIXED_NOW)
            channel = NewsChannel(120, 40, rng=random.Random(2), service=live)
            frame_a = Frame(120, 40)
            frame_b = Frame(120, 40)
            channel.update(0.1)
            channel.draw(frame_a)
            channel.update(3.1)
            frame_b.clear()
            channel.draw(frame_b)
            self.assertNotEqual(frame_a.chars, frame_b.chars, "CH18 must animate")

            stale = make_cached_service(tmp + "/stale", make_items(), 100.0, 5000.0)
            stale_channel = NewsChannel(120, 40, rng=random.Random(2), service=stale)
            stale_channel.update(0.1)
            f = Frame(120, 40)
            stale_channel.draw(f)
            text = f.to_text()
            self.assertIn("STALE CACHED NEWS", text)

            empty = NewsService(cache_path=os.path.join(tmp, "empty.json"), network_enabled=False)
            offline = NewsChannel(120, 40, rng=random.Random(2), service=empty)
            offline.update(0.1)
            f2 = Frame(120, 40)
            offline.draw(f2)
            text2 = f2.to_text()
            self.assertIn("NEWS OFFLINE", text2)
            self.assertIn("NO VERIFIED HEADLINES", text2)

    def test_app_news_activation_only_when_ch18_active_or_previewed(self) -> None:
        calls = {"activate": 0, "deactivate": 0, "stop": 0}

        class FakeNews:
            def activate(self):
                calls["activate"] += 1

            def deactivate(self):
                calls["deactivate"] += 1

            def stop(self, timeout=2.5):
                calls["stop"] += 1

            def snapshot(self):
                return {
                    "items": make_items(), "status": "live", "stale": False,
                    "status_text": "LIVE NEWS", "fetched_at": FIXED_NOW,
                }

        fake = FakeNews()
        app, ctrl, renderer, _screen = make_app(120, 40, start="mice", news_service=fake)
        self.assertFalse(app._news_active())
        app.open_guide()
        items = app.guide_items()
        app.guide_selected = next(i for i, item in enumerate(items) if item["key"] == "news")
        self.assertTrue(app._news_active())
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("CATFLIX NEWS NETWORK", frame.to_text())
        app.guide_selected = 0
        self.assertFalse(app._news_active())
        app.close_guide()
        app._tune("news")
        ctrl.update(0.7)
        self.assertTrue(app._news_active())
        app.handle_key(ord("q"))
        self.assertFalse(app.running)

    def test_shuffle_can_include_or_exclude_ch18_but_never_ch00(self) -> None:
        for seed in range(12):
            ctrl = ShowController(
                80, 30, rng=random.Random(seed), mode="shuffle", news_in_shuffle=False,
            )
            keys = [ctrl._next_shuffle_key() for _ in range(120)]
            self.assertNotIn("news", keys)
            self.assertNotIn("vulnwatch", keys)
        seen_news = False
        for seed in range(20):
            ctrl = ShowController(
                80, 30, rng=random.Random(seed), mode="shuffle", news_in_shuffle=True,
            )
            for _ in range(30):
                key = ctrl._next_shuffle_key()
                self.assertNotIn(key, ("shuffle", "vulnwatch"))
                if key == "news":
                    seen_news = True
                ctrl.switch_to(key)
                ctrl.update(0.7)
        self.assertTrue(seen_news, "CH18 should be eligible when news-in-shuffle is enabled")
        args = catflix.parse_args([])
        self.assertTrue(args.news_in_shuffle)
        self.assertFalse(args.news_offline)
        self.assertFalse(catflix.parse_args(["--no-news-in-shuffle"]).news_in_shuffle)
        self.assertTrue(catflix.parse_args(["--news-in-shuffle"]).news_in_shuffle)
        self.assertTrue(catflix.parse_args(["--news-offline"]).news_offline)
        with mock.patch.dict(os.environ, {"CATFLIX_NEWS_IN_SHUFFLE": "0", "CATFLIX_NEWS_OFFLINE": "1"}, clear=False):
            env_args = catflix.parse_args([])
            self.assertFalse(env_args.news_in_shuffle)
            self.assertTrue(env_args.news_offline)


@unittest.skipUnless(_can_pty(), "needs a POSIX pseudo-terminal")
class NativeConsoleV22Tests(unittest.TestCase):
    def test_native_term_linux_80x30_guide_and_news(self) -> None:
        env = {"CATFLIX_STATE_FILE": os.path.join(tempfile.mkdtemp(), "state.json")}
        with mock.patch.dict(os.environ, env, clear=False):
            rc, out, timed_out = _run_pty(
                ["--vulnwatch", "--open-guide", "--channel", "mice", "--no-logo", "--mode", "eco", "--news-offline"],
                [(0.9, b"\x1bOD"), (1.3, b"\x1b"), (1.7, b"q")],
                timeout=12.0, rows=30, cols=80, term="linux",
            )
            self.assertFalse(timed_out)
            self.assertEqual(rc, 0, out[-800:])
            self.assertNotIn(b"Traceback", out)
            self.assertTrue(_restored(out), "terminal was not restored on TERM=linux")
            clean = re.sub(rb"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\([A-Z0-9]|\x1b[=>]", b"", out)
            self.assertIn(b"CATFLIX", clean)

            rc, out, timed_out = _run_pty(
                ["--channel", "news", "--no-logo", "--mode", "eco", "--news-offline"],
                [(0.9, b"q")],
                timeout=12.0, rows=30, cols=80, term="linux",
            )
            self.assertFalse(timed_out)
            self.assertEqual(rc, 0, out[-800:])
            self.assertNotIn(b"Traceback", out)
            self.assertTrue(_restored(out))
            clean = re.sub(rb"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\([A-Z0-9]|\x1b[=>]", b"", out)
            self.assertIn(b"CATFLIX", clean)


if __name__ == "__main__":
    unittest.main()
