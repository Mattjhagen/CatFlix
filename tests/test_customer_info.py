"""Tests for CH 99 Customer Information Network."""

from __future__ import annotations

import curses
import os
import random
import re
import socket
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import schedule
from channels import (
    CHANNELS,
    SCRIPTED_KEYS,
    SHUFFLE_INFO,
    SHUFFLE_KEYS,
    UTILITY_KEYS,
    VULNWATCH_INFO,
    channel_info,
    create_channel,
    guide_items,
    normalize_channel,
)
from channels import customer_info
from channels.customer_info import (
    ANNOUNCEMENTS,
    BUTTONS,
    ROADMAP_ITEMS,
    SEGMENTS,
    CustomerInformationChannel,
    InstructionSegment,
    beat_at,
    loop_seconds,
    promo_channels,
    segment_at,
)
from engine import (
    Frame,
    HeadlessRenderer,
    NAVY,
    NAVY_CYAN,
    NAVY_DIM,
    NAVY_GOLD,
    NAVY_RED,
    GUIDE,
    SELECT_BAR,
    ShowController,
)
from tests.test_cli import FakeScreen

FIXED_NOW = 1766580000.0
PALETTE = {NAVY, NAVY_CYAN, NAVY_DIM, NAVY_GOLD, NAVY_RED, SELECT_BAR}


def make_app(w: int = 80, h: int = 30, start: str = "mice", **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    seed = kwargs.pop("seed", 2)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=seed, **kwargs,
    )
    return app, app.controller, renderer, screen


def render_channel(
    t: float,
    w: int = 80,
    h: int = 30,
    ascii_only: bool = False,
    segments=None,
) -> Frame:
    channel = CustomerInformationChannel(
        w, h, ascii_only=ascii_only, rng=random.Random(3), segments=segments,
    )
    channel.time = float(t)
    frame = Frame(w, h, ascii_only=ascii_only)
    channel.draw(frame)
    return frame


def segment_start(seg_id: str, segments=None) -> float:
    segs = tuple(segments) if segments is not None else SEGMENTS
    cursor = 0.0
    for seg in segs:
        if seg.id == seg_id:
            return cursor
        cursor += float(seg.duration)
    raise KeyError(seg_id)


class CustomerInfoRegistryTests(unittest.TestCase):
    def test_ch99_is_reserved_registered_and_aliasable(self) -> None:
        self.assertEqual([int(item["number"]) for item in CHANNELS], list(range(1, 19)))
        self.assertEqual([int(item["number"]) for item in guide_items(False)[-2:]], [98, 99])
        info = channel_info("99")
        self.assertEqual(info["key"], "customerinfo")
        self.assertEqual(info["number"], "99")
        self.assertEqual(info["name"], "Customer Information Network")
        self.assertEqual(info["station"], "INFO")
        self.assertEqual(customer_info.KEY, "customerinfo")
        self.assertEqual(customer_info.NUMBER, 99)
        self.assertEqual(customer_info.NAME, "Customer Information Network")
        for alias in (
            "99", "ch99", "channel99", "customerinfo", "customer info",
            "customer information", "customer information network",
            "ci", "cin", "info",
        ):
            self.assertEqual(normalize_channel(alias), "customerinfo", alias)
        channel = create_channel("99", 80, 30)
        self.assertIsInstance(channel, CustomerInformationChannel)
        self.assertEqual((channel.id, channel.number, channel.name), ("customerinfo", 99, "Customer Information Network"))
        self.assertNotIn("customerinfo", SCRIPTED_KEYS)
        self.assertIn("customerinfo", UTILITY_KEYS)
        self.assertEqual(guide_items(False)[-1]["key"], "customerinfo")
        self.assertEqual(guide_items(True)[-1]["key"], "customerinfo")
        self.assertEqual(guide_items(True)[0]["key"], "vulnwatch")

    def test_ch99_is_excluded_from_default_shuffle_and_cli_can_opt_in(self) -> None:
        self.assertNotIn("customerinfo", SHUFFLE_KEYS)
        self.assertEqual(len(SHUFFLE_KEYS), 18)
        self.assertNotIn("vulnwatch", SHUFFLE_KEYS)
        self.assertNotIn("shuffle", SHUFFLE_KEYS)
        # Default shuffle (including Cat Mode style shuffle) never picks CH 99.
        for seed in range(30):
            ctrl = ShowController(80, 30, rng=random.Random(seed), mode="shuffle")
            self.assertNotEqual(ctrl.channel_key, "customerinfo")
            for _ in range(40):
                key = ctrl._next_shuffle_key()
                self.assertNotIn(key, ("customerinfo", "vulnwatch", "shuffle"))
                self.assertIn(key, SHUFFLE_KEYS)
        # Explicit opt-in makes CH 99 eligible without changing the default.
        seen_ci = False
        for seed in range(12):
            ctrl = ShowController(
                80, 30, rng=random.Random(seed), mode="shuffle", ci_in_shuffle=True,
            )
            for _ in range(30):
                key = ctrl._next_shuffle_key()
                self.assertNotIn(key, ("vulnwatch", "shuffle"))
                if key == "customerinfo":
                    seen_ci = True
        self.assertTrue(seen_ci, "CH 99 should be eligible only when ci_in_shuffle is on")
        default_args = catflix.parse_args([])
        self.assertFalse(default_args.ci_in_shuffle)
        self.assertTrue(catflix.parse_args(["--ci-in-shuffle"]).ci_in_shuffle)
        self.assertFalse(catflix.parse_args(["--no-ci-in-shuffle"]).ci_in_shuffle)
        with mock.patch.dict(os.environ, {"CATFLIX_CI_IN_SHUFFLE": "1"}, clear=False):
            self.assertTrue(catflix.parse_args([]).ci_in_shuffle)
        with mock.patch.dict(os.environ, {"CATFLIX_CI_IN_SHUFFLE": "0"}, clear=False):
            self.assertFalse(catflix.parse_args(["--ci-in-shuffle"]).ci_in_shuffle)

    def test_cli_guide_schedule_and_listing_include_ch99(self) -> None:
        args = catflix.parse_args(["--channel", "99"])
        self.assertEqual(args.channel_key, "customerinfo")
        self.assertEqual(catflix.parse_args(["--channel", "info"]).channel_key, "customerinfo")
        self.assertEqual(catflix.resolve_session(args), ("single", "customerinfo", None))
        self.assertEqual(schedule.station_id(channel_info("99")), "INFO")
        listing = catflix.list_channels_text()
        self.assertIn("99  Customer Information Network", listing)
        self.assertIn("CH 99 is Customer Information Network", listing)
        self.assertIn("--ci-in-shuffle", listing)
        # CH 99 schedule entries are clearly placeholder, with instructional titles.
        slots = schedule.half_hour_slots(FIXED_NOW, 10)
        titles = [schedule.placeholder_program(channel_info("99"), slot, FIXED_NOW, i).title for i, slot in enumerate(slots)]
        self.assertTrue(any("Customer Information" in title or "Spotlight" in title or "Guide" in title for title in titles))
        for slot_index, slot in enumerate(slots[:4]):
            program = schedule.placeholder_program(channel_info("99"), slot, FIXED_NOW, slot_index)
            self.assertFalse(program.actual)
            self.assertEqual(program.marker, "~")
            self.assertEqual(program.kind_label, "PLACEHOLDER PROGRAMMING")
            self.assertIn("Placeholder", program.description)


class CustomerInfoLoopContentTests(unittest.TestCase):
    def test_ten_chapters_cover_required_topics_in_about_five_minutes(self) -> None:
        self.assertEqual(len(SEGMENTS), 10)
        self.assertAlmostEqual(loop_seconds(), 300.0, places=3)
        self.assertAlmostEqual(sum(seg.duration for seg in SEGMENTS), 300.0, places=3)
        required = (
            ("welcome", "WELCOME"),
            ("spotlight", "SPOTLIGHT"),
            ("guide", "GUIDE"),
            ("channels", "CHANGING CHANNELS"),
            ("modes", "PAUSE"),
            ("battery", "BLUETOOTH"),
            ("quicklaunch", "QUICKLAUNCH"),
            ("troubleshooting", "TROUBLESHOOTING"),
            ("promos", "CHANNEL PREVIEWS"),
            ("upcoming", "UPCOMING"),
        )
        self.assertEqual([seg.id for seg in SEGMENTS], [item[0] for item in required])
        for seg, (_id, token) in zip(SEGMENTS, required):
            self.assertIn(token, seg.title.upper())
            self.assertGreater(seg.duration, 0.0)
            self.assertTrue(seg.captions)
            self.assertTrue(seg.hint)
            for caption in seg.captions:
                self.assertTrue(caption.strip())
                self.assertNotIn("\x1b", caption)
            self.assertTrue(seg.focus is None or seg.focus in BUTTONS)
            for beat in seg.beats:
                self.assertTrue(beat is None or beat in BUTTONS)
            self.assertEqual(len(seg.beats) in (0, len(seg.captions)), True)
        self.assertGreaterEqual(len(ANNOUNCEMENTS), 8)
        self.assertTrue(any("OFFLINE" in item for item in ANNOUNCEMENTS))

    def test_instructions_match_implemented_features_and_label_roadmap(self) -> None:
        by_id = {seg.id: seg for seg in SEGMENTS}
        spotlight = " ".join(by_id["spotlight"].captions).lower()
        for token in (
            "top single click", "double-click", "middle", "bottom",
            "previous channel", "next channel", "moves the channel selection up",
            "moves the channel selection down", "long-press is not supported",
        ):
            self.assertIn(token, spotlight)
        modes = " ".join(by_id["modes"].captions).lower()
        for token in ("space", "shuffle", "eco 12 fps", "balanced 20 fps", "smooth 30 fps", "30 to 90"):
            self.assertIn(token, modes)
        battery = " ".join(by_id["battery"].captions).lower()
        for token in ("bluetooth settings", "never changes pairing", "read-only over bluez", "five seconds", "20%", "10%", "charging", "unknown", "--diagnostics"):
            self.assertIn(token, battery)
        self.assertNotIn("catflix pairs", battery)
        quicklaunch = " ".join(by_id["quicklaunch"].captions).lower()
        for token in ("disabled by default", "scripts/catflix-quicklaunch enable", "tty4", "1000 ms", "eco", "does not edit your shell startup"):
            self.assertIn(token, quicklaunch)
        troubleshooting = " ".join(by_id["troubleshooting"].captions).lower()
        for token in ("term=xterm-256color", "--ascii", "interactive terminal", "--diagnostics", "--no-spotlight", "--news-offline"):
            self.assertIn(token, troubleshooting)
        # CH 99 and CH 00 rules are stated accurately.
        all_text = " ".join(c for seg in SEGMENTS for c in seg.captions).lower()
        self.assertIn("ch 99 is customer information", all_text)
        self.assertIn("ch 00 vulnwatch is a read-only broadcast", all_text)
        self.assertIn("vulnwatch never joins shuffle", all_text)
        self.assertIn("00 to 999", all_text)
        self.assertIn("press enter to confirm", all_text)
        self.assertIn("z toggles the last channel", all_text)
        self.assertIn("excluded from automatic shuffle by default", all_text)
        # Planned features are never advertised as currently available.
        upcoming = by_id["upcoming"]
        self.assertIn("PLANNED", upcoming.title.upper() + " " + upcoming.subtitle.upper() + " " + " ".join(upcoming.captions).upper())
        for caption in upcoming.captions:
            self.assertIn("NOT AVAILABLE", caption.upper())
        for title, detail in ROADMAP_ITEMS:
            self.assertIn("PLANNED", detail.upper())
            self.assertIn("NOT", detail.upper())
            self.assertTrue(title)
        self.assertIn("STUDIO AI", " ".join(upcoming.captions).upper())
        self.assertIn("PROVIDER API IS READY", " ".join(upcoming.captions).upper())
        # Promo content points at actual implemented channels.
        promos = " ".join(by_id["promos"].captions).upper()
        implemented = {item["name"].upper() for item in CHANNELS}
        normal = {item.upper() for item in (
            "Mouse Hunt", "Fish Tank", "Bird Watch", "Bug Invasion", "Space Cats",
            "Cozy Fireplace", "Laser Chase", "Winter Wonderland", "Cat City",
            "Rainforest", "Deep Sea", "Farm Life", "Mouse Maze", "Haunted House",
            "Dinosaur World", "Duck Pond", "MattFlix Arcade", "MattFlix News Network",
        )}
        self.assertTrue(normal.issubset(implemented), implemented - normal)
        for name in normal:
            self.assertIn(name, promos)

    def test_segment_timing_boundaries_and_remote_button_beats(self) -> None:
        self.assertEqual(segment_at(0.0)[0], 0)
        self.assertAlmostEqual(segment_at(0.0)[2], 0.0)
        self.assertEqual(segment_at(-5.0)[0], 0)
        self.assertEqual(segment_at(11.999)[0], 0)
        self.assertEqual(segment_at(12.0)[0:2:1], (1, SEGMENTS[1]))
        self.assertAlmostEqual(segment_at(12.0)[2], 0.0)
        self.assertAlmostEqual(segment_at(59.5)[2], 47.5)
        self.assertEqual(segment_at(60.0)[0], 2)
        self.assertEqual(segment_at(299.999)[0], 9)
        self.assertEqual(segment_at(300.0)[0], 0)
        self.assertAlmostEqual(segment_at(300.0)[2], 0.0)
        # Total loop wraps and each segment has one start.
        for index, seg in enumerate(SEGMENTS):
            start = segment_start(seg.id)
            found = segment_at(start + 0.5)
            self.assertEqual(found[0], index)
            self.assertAlmostEqual(found[2], 0.5, places=3)
            self.assertAlmostEqual(segment_at(start + seg.duration - 0.01)[0], index)
        remote = SEGMENTS[1]
        expected = (
            (0.0, "Top", "TOP single click"),
            (8.0, "Middle", "MIDDLE button (KEY_RIGHT) tunes the previous channel"),
            (16.0, "Bottom", "BOTTOM button (KEY_LEFT) tunes the next channel"),
            (24.0, "Top", "TOP double-click"),
            (35.0, "Top", "Use MIDDLE to move up and BOTTOM to move down"),
            (47.9, None, "The Spotlight uses Bluetooth"),
        )
        for local, button, prefix in expected:
            caption, active = beat_at(remote, local)
            self.assertEqual(active, button, local)
            self.assertTrue(caption.startswith(prefix), caption)
        self.assertEqual(promo_channels()[-1]["key"], "news")
        self.assertNotIn("customerinfo", [item["key"] for item in promo_channels()])
        self.assertEqual(len(promo_channels()), 18)

    def test_instructional_content_is_extensible(self) -> None:
        custom = (
            InstructionSegment(
                id="one", title="FIRST TEST CHAPTER", subtitle="CUSTOM ONE",
                captions=("First caption.",), hint="HINT ONE", duration=5.0, focus="Bottom",
            ),
            InstructionSegment(
                id="two", title="SECOND TEST CHAPTER", subtitle="CUSTOM TWO",
                captions=("Second caption.",), hint="HINT TWO", duration=7.0,
            ),
        )
        self.assertAlmostEqual(loop_seconds(custom), 12.0)
        self.assertEqual(segment_at(6.0, custom)[0], 1)
        self.assertEqual(segment_at(12.5, custom)[0], 0)
        channel = CustomerInformationChannel(80, 30, segments=custom)
        self.assertAlmostEqual(channel.loop_total, 12.0)
        channel.time = 1.0
        frame = Frame(80, 30)
        channel.draw(frame)
        self.assertIn("FIRST TEST CHAPTER", frame.to_text())
        self.assertIn("FIRST CAPTION", " ".join(frame.to_text().split()).upper())
        channel.time = 8.0
        frame.clear()
        channel.draw(frame)
        text = frame.to_text()
        self.assertIn("SECOND TEST CHAPTER", text)
        self.assertIn("SECOND CAPTION", " ".join(text.split()).upper())
        self.assertIn("LOOP 00:08/00:12", text)
        channel.resize(120, 40)
        self.assertAlmostEqual(channel.loop_total, 12.0)


class CustomerInfoRenderingTests(unittest.TestCase):
    def test_80x30_classic_layout_palette_and_hud_safe_rows(self) -> None:
        frame = render_channel(3.0, 80, 30)
        text = frame.to_text()
        lines = text.split("\n")
        self.assertEqual(len(lines), 30)
        self.assertEqual(len(frame.chars), 80 * 30)
        self.assertEqual(lines[0].strip(), "", "HUD top row must stay clear for the app overlay")
        self.assertEqual(lines[-1].strip(), "", "HUD bottom row must stay clear for the app overlay")
        for expected in (
            "CH 99", "MATTFLIX CUSTOMER INFORMATION NETWORK", "WELCOME TO MATTFLIX",
            "MR. WHISKERS", "CUSTOMER SERVICE HOST", "SPOTLIGHT", "TOP", "MIDDLE", "BOTTOM",
            "ANNOUNCEMENTS", "OFFLINE INSTRUCTIONAL LOOP", "LOOP 00:03/05:00",
            "NEXT: SPOTLIGHT REMOTE CONTROLS",
        ):
            self.assertIn(expected, text)
        # Deep blue, gold and white-on-blue guide palette only (no black holes).
        self.assertTrue(set(frame.styles).issubset(PALETTE), set(frame.styles) - PALETTE)
        self.assertIn(NAVY_GOLD, frame.styles)
        self.assertIn(NAVY, frame.styles)
        # Mr. Whiskers, headset, tie and Spotlight remote ASCII are present.
        self.assertIn("/\\_/\\", text)
        self.assertIn("( o.o )", text)
        self.assertIn("+---------------------+", text)
        self.assertIn("|      SPOTLIGHT      |", text)
        for name in ("TOP", "MIDDLE", "BOTTOM"):
            self.assertRegex(text, rf"\|\s+{name}\s+\|")
        # Classic title card at the start of the chapter.
        title_frame = render_channel(0.4, 80, 30)
        title_text = title_frame.to_text()
        self.assertIn("SEGMENT 01 OF 10", title_text)
        self.assertIn("OFFLINE INSTRUCTIONAL TELEVISION", title_text)
        self.assertIn("WELCOME TO MATTFLIX", title_text)

    def test_remote_buttons_highlight_individually_while_explaining(self) -> None:
        remote_start = segment_start("spotlight")
        top = render_channel(remote_start + 3.0, 80, 30)
        next_frame = render_channel(remote_start + 11.0, 80, 30)
        back = render_channel(remote_start + 19.0, 80, 30)
        double_top = render_channel(remote_start + 27.0, 80, 30)
        idle = render_channel(remote_start + 43.0, 80, 30)
        for frame, label in ((top, "BUTTON: TOP"), (next_frame, "BUTTON: MIDDLE"), (back, "BUTTON: BOTTOM"), (double_top, "BUTTON: TOP")):
            text = frame.to_text()
            self.assertIn(label, text)
            # Highlighted button block uses the gold SELECT_BAR style.
            stage_rows = range(4, 18)
            highlights = sum(
                1 for y in stage_rows for x in range(40, 79)
                if frame.styles[y * 80 + x] == SELECT_BAR
            )
            self.assertGreater(highlights, 40, label)
        self.assertIn("long-press is not supported", double_top.to_text().lower())
        self.assertNotIn("BUTTON:", idle.to_text())
        stage_idle = sum(
            1 for y in range(4, 18) for x in range(40, 79)
            if idle.styles[y * 80 + x] == SELECT_BAR
        )
        self.assertEqual(stage_idle, 0)
        # All three button labels remain visible in every highlight state.
        for frame in (top, next_frame, back, double_top, idle):
            for name in ("TOP", "MIDDLE", "BOTTOM"):
                self.assertRegex(frame.to_text(), rf"\|\s+{name}\s+\|")

    def test_mr_whiskers_ticker_captions_and_transitions_animate(self) -> None:
        a = render_channel(3.0, 80, 30)
        b = render_channel(4.8, 80, 30)
        self.assertNotEqual(a.chars, b.chars, "Mr. Whiskers, captions and ticker must animate")
        self.assertNotEqual(a.to_text(), b.to_text())
        # Ticker scrolls over time within the same chapter.
        t1 = render_channel(3.0, 80, 30).to_text()
        t2 = render_channel(4.0, 80, 30).to_text()
        self.assertNotEqual(t1, t2)
        # Captions cycle within a segment, and lower-third text wraps inside 80 cells.
        welcome_start = segment_start("welcome")
        first = render_channel(welcome_start + 2.0, 80, 30).to_text()
        second = render_channel(welcome_start + 8.0, 80, 30).to_text()
        self.assertIn("Welcome to MattFlix. CH 01-18", first)
        self.assertIn("Eco 12 FPS is the default", second)
        for line in first.splitlines():
            self.assertLessEqual(len(line), 80)
        # End-of-chapter television wipe changes the stage before the next title card.
        spotlight_end = segment_start("spotlight") + SEGMENTS[1].duration
        before_wipe = render_channel(spotlight_end - 1.0, 80, 30)
        during_wipe = render_channel(spotlight_end - 0.25, 80, 30)
        self.assertNotEqual(before_wipe.chars, during_wipe.chars)
        # Chapter change resets to the new title card and later content.
        next_card = render_channel(spotlight_end + 0.4, 80, 30).to_text()
        self.assertIn("SEGMENT 03 OF 10", next_card)
        self.assertIn("NAVIGATING THE CLASSIC GUIDE", next_card)

    def test_all_chapters_show_their_content_and_promos_roadmap_are_honest(self) -> None:
        checks = {
            "welcome": ("WELCOME TO MATTFLIX", "CH 01-18", "VulnWatch", "Eco 12 FPS"),
            "spotlight": (
                "SPOTLIGHT REMOTE CONTROLS", "TOP single click", "MIDDLE", "BOTTOM",
                "KEY_RIGHT", "KEY_LEFT", "previous channel", "next channel",
                "Long-press is not supported",
            ),
            "guide": ("NAVIGATING THE CLASSIC GUIDE", "HALF-HOUR", "PAGEUP, PAGEDOWN", "press Enter or wait 1.2 seconds", "ESC returns"),
            "channels": ("CHANGING CHANNELS & PROGRAMS", "00 to 999", "classic gold channel banner", "excluded from automatic shuffle"),
            "modes": ("PAUSE, SHUFFLE & PERFORMANCE MODES", "SPACE pauses", "30 to 90 seconds", "Eco 12 FPS", "Balanced 20 FPS", "Smooth 30 FPS"),
            "battery": ("BLUETOOTH & REMOTE BATTERY", "Bluetooth settings", "BlueZ D-Bus", "charging", "--diagnostics"),
            "quicklaunch": ("QUICKLAUNCH TRIPLE-CLICK", "disabled by default", "1000 ms", "tty4", "Eco mode"),
            "troubleshooting": ("TROUBLESHOOTING COMMON PROBLEMS", "TERM=xterm-256color", "--diagnostics", "--news-offline", "--ascii"),
            "promos": ("MATTFLIX CHANNEL PREVIEWS", "PROMO PREVIEW", "MOUSE HUNT", "CH 01"),
            "upcoming": ("UPCOMING MATTFLIX FEATURES", "PLANNED - NOT AVAILABLE YET", "STUDIO AI", "ROADMAP ONLY"),
        }
        for seg in SEGMENTS:
            start = segment_start(seg.id)
            beat = seg.duration / len(seg.captions)
            # Render each caption beat after the 1.8 s title card.
            samples = []
            for i in range(len(seg.captions)):
                local = i * beat + min(3.0, max(0.2, beat * 0.5))
                samples.append(render_channel(start + local, 80, 30).to_text())
            text = " ".join(" ".join(sample.split()) for sample in samples)
            for token in checks[seg.id]:
                self.assertIn(token.lower(), text.lower(), (seg.id, token))
        # Promo card rotates through real implemented channels.
        promo_start = segment_start("promos")
        promo_texts = [render_channel(promo_start + 3.0 + i * 5.0, 80, 30).to_text() for i in range(6)]
        seen_promos = set()
        for promo_text in promo_texts:
            self.assertIn("PROMO PREVIEW", promo_text)
            for item in CHANNELS:
                if item["key"] == "customerinfo":
                    continue
                if item["name"].upper() in promo_text:
                    seen_promos.add(item["key"])
        self.assertGreaterEqual(len(seen_promos), 4)
        # Roadmap rotates and always says planned/not available.
        roadmap_start = segment_start("upcoming")
        for i in range(3):
            roadmap_text = render_channel(roadmap_start + 3.0 + i * 10.0, 80, 30).to_text()
            self.assertIn("PLANNED - NOT AVAILABLE YET", roadmap_text)
            self.assertIn("ROADMAP ONLY - NOT IN THIS BUILD", roadmap_text)
            self.assertIn("UPCOMING MATTFLIX FEATURES", roadmap_text)

    def test_responsive_sizes_ascii_animation_and_preview_clipping(self) -> None:
        sizes = (
            (40, 12), (80, 24), (70, 26), (80, 30), (120, 40),
            (128, 48), (160, 50), (240, 67), (24, 10), (6, 4),
        )
        for w, h in sizes:
            for ascii_only in (False, True):
                with self.subTest(size=(w, h), ascii=ascii_only):
                    a = render_channel(15.0, w, h, ascii_only)
                    b = render_channel(17.0, w, h, ascii_only)
                    self.assertEqual(len(a.chars), w * h)
                    self.assertGreater(a.nonblank(), 0)
                    self.assertTrue(set(a.styles).issubset(PALETTE))
                    if ascii_only:
                        self.assertTrue(all(ord(ch) < 128 for ch in a.chars))
                        self.assertTrue(all(ord(ch) < 128 for ch in b.chars))
                    if (w, h) != (6, 4):
                        self.assertNotEqual(a.chars, b.chars, (w, h))
                    if w >= 80 and h >= 24:
                        text = a.to_text()
                        self.assertIn("CH 99", text)
                        self.assertIn("SPOTLIGHT", text)
                        self.assertIn("MR. WHISKERS", text)
                    if (w, h) == (40, 12):
                        text = a.to_text()
                        self.assertIn("CH 99", text)
                        self.assertIn("SPOTLIGHT REMOTE CONTROLS", text)
                        self.assertIn("[TOP]", text)
                        self.assertIn("[MIDDLE]", text)
                        self.assertIn("[BOTTOM]", text)
                    if (w, h) == (70, 26):
                        text = a.to_text()
                        self.assertIn("MATTFLIX CUSTOMER INFORMATION NETWORK", text)
                        self.assertIn("TOP", text)
        # Guide previews are animated and strictly clipped to the inner viewport.
        for pw, ph in ((16, 4), (24, 6), (40, 9)):
            with self.subTest(preview=(pw, ph)):
                frame = Frame(60, 20)
                frame.clear(GUIDE)
                x, y = 5, 3
                catflix._draw_guide_preview(frame, "customerinfo", x, y, pw, ph, 1.3, False)
                inner = {
                    yy * frame.w + xx
                    for yy in range(y + 1, y + ph - 1)
                    for xx in range(x + 1, x + pw - 1)
                }
                changed = [i for i, (ch, st) in enumerate(zip(frame.chars, frame.styles)) if ch != " " or st != GUIDE]
                self.assertTrue(changed)
                self.assertTrue(all(i in inner for i in changed), "CH 99 preview leaked outside its viewport")
                self.assertGreater(frame.nonblank(), 0)
                other = Frame(60, 20)
                catflix._draw_guide_preview(other, "customerinfo", x, y, pw, ph, 2.5, False)
                self.assertNotEqual(frame.chars, other.chars, "CH 99 preview must animate")
        # Tiny preview boxes stay safe and non-blank, and very narrow boxes use a blink.
        for w, h in ((8, 4), (10, 4), (20, 5)):
            frame = Frame(w, h)
            catflix._draw_guide_preview(frame, "customerinfo", 0, 0, w, h, 1.0, True)
            self.assertGreater(frame.nonblank(), 0)
            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
        for w, h in ((6, 2), (7, 2)):
            frame = Frame(w, h, True)
            frame.clear(NAVY)
            customer_info.draw_info_preview(frame, 0, 0, w, h, 1.0, True)
            self.assertGreater(frame.nonblank(), 0)
            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_channel_works_offline_and_news_does_not_activate(self) -> None:
        with open(customer_info.__file__, "r", encoding="utf-8") as handle:
            source = handle.read()
        for token in ("urllib", "http.client", "requests", "socket.socket", "openai"):
            self.assertNotIn(token, source)
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network used")):
            frame = render_channel(15.0, 80, 30)
            self.assertIn("SPOTLIGHT REMOTE CONTROLS", frame.to_text())

        calls = {"activate": 0, "deactivate": 0}

        class FakeNews:
            def activate(self):
                calls["activate"] += 1

            def deactivate(self):
                calls["deactivate"] += 1

            def stop(self, timeout=2.5):
                pass

            def snapshot(self):
                return {"items": [], "status": "offline", "stale": False, "status_text": "NEWS OFFLINE"}

        app, ctrl, _renderer, _screen = make_app(80, 30, start="99", news_service=FakeNews())
        self.assertEqual(ctrl.channel_key, "customerinfo")
        self.assertFalse(app._news_active())
        app.open_guide()
        app.guide_selected = len(app.guide_items()) - 1
        self.assertEqual(app.guide_items()[app.guide_selected]["key"], "customerinfo")
        self.assertFalse(app._news_active())
        app.guide_selected = next(
            i for i, item in enumerate(app.guide_items()) if item["key"] == "news"
        )
        self.assertTrue(app._news_active())
        app.guide_open = False
        app._tune("customerinfo")
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "customerinfo")
        self.assertFalse(app._news_active())


class CustomerInfoAppTests(unittest.TestCase):
    def test_direct_two_digit_99_in_playback_and_guide(self) -> None:
        app, ctrl, renderer, _screen = make_app(80, 30, start="mice")
        app.handle_key(ord("9"))
        self.assertEqual(app._digit_buffer, "9")
        self.assertEqual(ctrl.channel_key, "mice")
        app.handle_key(ord("9"))
        self.assertEqual(app._digit_buffer, "99")
        app.handle_key(10)
        self.assertIsNone(app._digit_buffer)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "customerinfo")
        self.assertEqual(app.toast_text, "Tuned to Customer Information Network")
        self.assertEqual(app.channel_banner_key, "customerinfo")
        self.assertGreater(app.channel_banner_timer, 0.0)
        self.assertEqual(app.profile, "eco")
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("CH 99", text)
        self.assertIn("CUSTOMER INFORMATION", text.upper())
        self.assertIn("Tuned to Customer Information Network", text)
        # A single 9 waits briefly for CH 97-99, then resolves to CH 09.
        app2, ctrl2, _r2, _s2 = make_app(80, 30, start="mice")
        app2.handle_key(ord("9"))
        ctrl2.update(0.7)
        self.assertEqual(ctrl2.channel_key, "mice")
        self.assertEqual(app2.resolve_pending_digit(force=True), "9")
        ctrl2.update(0.7)
        self.assertEqual(ctrl2.channel_key, "city")
        # In the guide, 9 then 9 jumps to CH 99; Enter watches it and shows banner.
        app2.open_guide()
        app2.handle_key(ord("9"))
        app2.handle_key(ord("9"))
        app2.handle_key(10)
        self.assertTrue(app2.guide_open)
        self.assertEqual(app2.guide_items()[app2.guide_selected]["key"], "customerinfo")
        app2.handle_key(10)
        self.assertFalse(app2.guide_open)
        ctrl2.update(0.7)
        self.assertEqual(ctrl2.channel_key, "customerinfo")
        self.assertEqual(app2.channel_banner_key, "customerinfo")

    def test_hud_guide_and_channel_banner_render_ch99_at_80x30(self) -> None:
        app, ctrl, renderer, _screen = make_app(80, 30, start="99")
        ctrl.update(4.0)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("CH 99 · Customer Information Network", frame.row_text(0))
        self.assertIn("MR. WHISKERS", text)
        self.assertIn("SPOTLIGHT REMOTE", text)
        self.assertIn("ANNOUNCEMENTS", text)
        self.assertIn("CH 99", text)
        # Classic channel banner content for CH 99 after tuning to it.
        app._tune("99")
        self.assertEqual(app.channel_banner_key, "customerinfo")
        self.assertIsNotNone(app.channel_banner_program)
        banner = Frame(80, 30)
        catflix.draw_channel_banner(
            banner, "customerinfo", program=app.channel_banner_program,
            now_ts=FIXED_NOW, ascii_only=False,
        )
        banner_text = banner.to_text()
        self.assertIn("CH 99", banner_text)
        self.assertIn("INFO", banner_text)
        self.assertIn("CUSTOMER INFORMATION NETWORK", banner_text)
        self.assertIn("PLACEHOLDER PROGRAMMING", banner_text)
        # Classic guide row, selected info panel and animated preview.
        app.open_guide()
        app.handle_key(curses.KEY_END)
        self.assertEqual(app.guide_items()[app.guide_selected]["key"], "customerinfo")
        frame.clear()
        app.render(frame)
        guide_text = frame.to_text()
        self.assertIn("CHANNEL GUIDE", guide_text)
        words = " ".join(guide_text.split())
        for word in ("CH 99", "CUSTOMER", "INFORMATION", "NETWORK", "INFO", "OFFLINE INSTRUCTIONAL LOOP"):
            self.assertIn(word, words)
        for word in ("CH", "TIME", "ENTER WATCH", "ESC BACK", "DIGITS JUMP", "Q QUIT"):
            self.assertIn(word, frame.row_text(29))
        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars)) if frame.ascii_only else None
        # Guide preview is animated on the real app frame, clipped inside the guide box.
        frames = []
        for t in (1.0, 2.5):
            f = Frame(80, 30)
            catflix.draw_guide(
                f, len(guide_items(False)) - 1, "mice", t, now=FIXED_NOW,
            )
            frames.append(f)
        self.assertNotEqual(frames[0].chars, frames[1].chars)
        for f in frames:
            self.assertIn("CH 99 CUSTOMER INFO", f.to_text())
            self.assertIn("MR. WHISKERS", f.to_text())

    def test_app_defaults_exclude_ch99_from_shuffle_and_opt_in_works(self) -> None:
        for seed in range(10):
            app, _ctrl, _r, _s = make_app(80, 30, start="99", seed=seed)
            self.assertFalse(app.ci_in_shuffle)
            self.assertFalse(app.controller.ci_in_shuffle)
            keys = [app.controller._next_shuffle_key() for _ in range(30)]
            self.assertNotIn("customerinfo", keys)
            self.assertNotIn("vulnwatch", keys)
        app_opt, ctrl_opt, _r2, _s2 = make_app(80, 30, start="mice", ci_in_shuffle=True)
        self.assertTrue(app_opt.ci_in_shuffle)
        self.assertTrue(ctrl_opt.ci_in_shuffle)
        seen = set()
        for _ in range(80):
            key = ctrl_opt._next_shuffle_key()
            seen.add(key)
            if "customerinfo" in seen:
                break
        self.assertIn("customerinfo", seen)
        # Cat Mode respects the default shuffle exclusion too.
        screen = FakeScreen(80, 30)
        renderer = HeadlessRenderer(80, 30)
        cat_app = catflix.MattFlixApp(
            renderer, screen, cat_mode=True, mode="shuffle", start_channel=None,
            duration_seconds=60.0, fps=12, seed=5,
        )
        for _ in range(40):
            self.assertNotEqual(cat_app.controller._next_shuffle_key(), "customerinfo")


if __name__ == "__main__":
    unittest.main()
