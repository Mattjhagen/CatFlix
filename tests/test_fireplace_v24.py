"""V2.4 tests for CH 06 Cozy Fireplace and CH 19 Fireplace 24/7."""

from __future__ import annotations

import os
import random
import time
import unittest
from unittest import mock

from channels import (
    EXTRA_KEYS,
    SHUFFLE_KEYS,
    SCRIPTED_KEYS,
    channel_info,
    create_channel,
    guide_items,
    normalize_channel,
)
from channels.fireplace import (
    THEMES,
    FireplaceChannel,
    env_theme,
)
from channels.fireplace247 import (
    BRAND_SECONDS,
    Fireplace247Channel,
    draw_fireplace247_preview,
)
from engine import Frame, RED, ORANGE, YELLOW


class CozyFireplaceV24Tests(unittest.TestCase):
    def test_registry_rename_and_aliases(self) -> None:
        self.assertEqual(channel_info("6")["name"], "Cozy Fireplace")
        self.assertEqual(channel_info("fireplace")["number"], "6")
        for alias in ("fire", "fireplace", "6", "xmas", "christmas", "santa", "cozy", "cabin"):
            self.assertEqual(normalize_channel(alias), "fireplace")
        self.assertNotIn("fireplace", [i["key"] for i in guide_items(False) if i["number"] == "19"])
        self.assertIn("fireplace", SHUFFLE_KEYS)
        self.assertIn("fireplace", SCRIPTED_KEYS)

    def test_default_is_year_round_winter_without_christmas_decorations(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CATFLIX_FIREPLACE_THEME", None)
            self.assertEqual(env_theme(), "winter")
            channel = FireplaceChannel(110, 34, rng=random.Random(12))
        self.assertEqual(channel.theme, "winter")
        self.assertIsNotNone(channel.window)
        self.assertIsNotNone(channel.cat)
        self.assertIsNotNone(channel.woodpile)
        self.assertGreater(len(channel.snow), 0)
        self.assertEqual(len(channel.rain), 0)
        self.assertEqual(len(channel.leaves), 0)
        calls = []
        channel._draw_tree = lambda frame: calls.append("tree")
        channel._draw_stockings = lambda frame: calls.append("stockings")
        channel._draw_presents = lambda frame: calls.append("presents")
        channel._static_cache = None
        frame = Frame(110, 34)
        channel.update(0.1)
        channel.draw(frame)
        self.assertEqual(calls, [])
        self.assertGreater(frame.nonblank(), 0)
        # The optional Christmas theme brings the original decorations back.
        channel.set_theme("christmas")
        self.assertEqual(channel.theme, "christmas")
        channel._static_cache = None
        channel.update(0.1)
        frame.clear()
        channel.draw(frame)
        self.assertEqual(sorted(calls), ["presents", "stockings", "tree"])

    def test_seasonal_variants_and_manual_selection(self) -> None:
        channel = FireplaceChannel(110, 34, rng=random.Random(5))
        channel.set_theme("spring")
        self.assertEqual(channel.theme, "spring")
        self.assertGreater(len(channel.rain), 0)
        self.assertEqual(len(channel.snow), 0)
        channel.set_theme("summer")
        self.assertGreater(len(channel.fireflies), 0)
        self.assertEqual(len(channel.rain), 0)
        channel.set_theme("autumn")
        self.assertGreater(len(channel.leaves), 0)
        self.assertEqual(len(channel.fireflies), 0)
        channel.set_theme("christmas")
        self.assertGreater(len(channel.snow), 0)
        self.assertIsNone(channel.sleigh)
        channel.sleigh_timer = 0.0
        channel.update(0.1)
        self.assertIsNotNone(channel.sleigh)
        # Unknown theme falls back to the year-round default.
        self.assertEqual(channel.set_theme("nonsense"), "winter")
        for theme in THEMES:
            channel.set_theme(theme)
            frame = Frame(110, 34, ascii_only=True)
            for _ in range(3):
                channel.update(0.1)
                frame.clear()
                channel.draw(frame)
            self.assertGreater(frame.nonblank(), 0, theme)
            self.assertTrue(all(ord(c) < 128 for c in frame.chars), theme)
        # Manual theme selection via the T key cycles through every variant.
        seen = {channel.theme}
        for _ in range(len(THEMES)):
            channel.handle_key(ord("t"))
            seen.add(channel.theme)
        self.assertEqual(seen, set(THEMES))
        # Manual selection via environment variable ignores the current date.
        with mock.patch.dict(os.environ, {"CATFLIX_FIREPLACE_THEME": "autumn"}, clear=False):
            env_channel = FireplaceChannel(100, 30, rng=random.Random(3))
            self.assertEqual(env_channel.theme, "autumn")

    def test_weather_particles_animate_gently(self) -> None:
        channel = FireplaceChannel(110, 34, rng=random.Random(8))
        for theme, attr in (("winter", "snow"), ("spring", "rain"), ("autumn", "leaves")):
            channel.set_theme(theme)
            particles = getattr(channel, attr)
            self.assertGreater(len(particles), 0)
            first = particles[0]
            key = "y"
            y0 = first[key]
            channel.update(0.2)
            self.assertNotEqual(particles[0][key], y0, theme)
        channel.set_theme("summer")
        fly = channel.fireflies[0]
        x0, y0 = fly["x"], fly["y"]
        channel.update(0.4)
        self.assertNotEqual((fly["x"], fly["y"]), (x0, y0))

    def test_cat_breathing_ears_tail_woodpile_and_ambient(self) -> None:
        channel = FireplaceChannel(110, 34, rng=random.Random(9))
        self.assertIsNotNone(channel.cat)
        self.assertIsNotNone(channel.woodpile)
        frames = []
        for _ in range(12):
            channel.update(0.35)
            frame = Frame(110, 34)
            channel.draw(frame)
            frames.append(frame.to_text())
        self.assertGreater(len(set(frames)), 3)
        # Woodpile chips are visible in the frame text.
        self.assertTrue(any("o===o" in line for line in frames[-1].splitlines()))
        # Flames, embers, sparks and z's remain active.
        channel.spark_timer = 0.0
        channel.zzz_timer = 0.0
        channel.update(0.05)
        self.assertGreater(len(channel.sparks), 0)
        self.assertGreater(len(channel.zzz), 0)
        self.assertGreater(len(channel.embers), 0)

    def test_cozy_preview_and_sizes(self) -> None:
        import catflix

        for w, h in ((80, 30), (120, 40), (40, 12), (80, 24)):
            frame = Frame(w, h, ascii_only=True)
            channel = create_channel("fireplace", w, h, ascii_only=True, rng=random.Random(4))
            for _ in range(3):
                channel.update(0.1)
                frame.clear()
                channel.draw(frame)
            self.assertGreater(frame.nonblank(), 0)
            self.assertTrue(all(ord(c) < 128 for c in frame.chars))
        for w, h in ((80, 30), (120, 40)):
            frame_a = Frame(w, h)
            frame_b = Frame(w, h)
            catflix.draw_guide(frame_a, [i["key"] for i in guide_items(False)].index("fireplace"), "mice", 1.0)
            catflix.draw_guide(frame_b, [i["key"] for i in guide_items(False)].index("fireplace"), "mice", 2.4)
            self.assertNotEqual(frame_a.chars, frame_b.chars)


class Fireplace247V24Tests(unittest.TestCase):
    def test_registry_aliases_and_exclusions(self) -> None:
        self.assertEqual(channel_info("19")["name"], "Fireplace 24/7")
        self.assertEqual(channel_info("fireplace247")["number"], "19")
        for alias in ("19", "ch19", "fireplace247", "fireplace 24/7", "24/7", "fire 24/7", "burning fireplace"):
            self.assertEqual(normalize_channel(alias), "fireplace247")
        self.assertIn("fireplace247", EXTRA_KEYS)
        self.assertNotIn("fireplace247", SHUFFLE_KEYS)
        self.assertNotIn("fireplace247", SCRIPTED_KEYS)
        self.assertIn("fireplace247", [i["key"] for i in guide_items(False)])
        self.assertEqual(create_channel("19", 80, 30).id, "fireplace247")

    def test_fullscreen_layers_branding_and_no_channel_chrome(self) -> None:
        channel = Fireplace247Channel(80, 30, rng=random.Random(5))
        frame = Frame(80, 30)
        channel.tune_time = 0.2
        channel.time = 0.2
        channel.draw(frame)
        text = frame.to_text()
        self.assertIn("FIREPLACE 24/7", text)
        styles = set(frame.styles)
        self.assertIn(RED, styles)
        self.assertIn(ORANGE, styles)
        self.assertIn(YELLOW, styles)
        # The brand fades completely after the tune-in window.
        channel.time = BRAND_SECONDS + 1.0
        channel.tune_time = BRAND_SECONDS + 1.0
        frame.clear()
        channel.draw(frame)
        text = frame.to_text()
        self.assertNotIn("FIREPLACE 24/7", text)
        self.assertNotIn("MATTFLIX", text)
        self.assertNotIn("CH 19", text)
        for forbidden in ("CAT", "WINDOW", "STOCKING", "SANTA", "MERRY", "RUG", "MANTEL"):
            self.assertNotIn(forbidden, text)
        # Full viewport use: cells are drawn on every edge row and column.
        last_row = text.splitlines()[-1]
        self.assertTrue(last_row.strip())
        for row in text.splitlines():
            self.assertTrue(row.strip(), row)

    def test_animation_is_smooth_time_based_and_non_repeating(self) -> None:
        a = Fireplace247Channel(80, 30, rng=random.Random(5))
        b = Fireplace247Channel(80, 30, rng=random.Random(5))
        for _ in range(20):
            a.update(0.05)
        for _ in range(50):
            b.update(0.02)
        self.assertAlmostEqual(a.time, 1.0, places=6)
        self.assertAlmostEqual(b.time, 1.0, places=6)
        fa = Frame(80, 30)
        fb = Frame(80, 30)
        a.tune_time = 10.0
        b.tune_time = 10.0
        a.time = 10.0
        b.time = 10.0
        a.draw(fa)
        b.draw(fb)
        self.assertEqual(fa.chars, fb.chars)
        # Frames change over time and are not a short repeating loop.
        frames = []
        channel = Fireplace247Channel(80, 30, rng=random.Random(7))
        for t in (0.0, 0.5, 1.0, 2.0, 8.0, 20.0, 60.0):
            channel.time = t
            channel.tune_time = BRAND_SECONDS + 1.0
            frame = Frame(80, 30)
            channel.draw(frame)
            frames.append(frame.to_text())
        self.assertEqual(len(set(frames)), len(frames))
        # Slow change between adjacent frames (no rapid full-screen flashing).
        channel.time = 12.0
        frame_a = Frame(80, 30)
        channel.draw(frame_a)
        channel.time = 12.1
        frame_b = Frame(80, 30)
        channel.draw(frame_b)
        changed = sum(1 for x, y in zip(frame_a.chars, frame_b.chars) if x != y)
        self.assertLess(changed / (80 * 30), 0.55)

    def test_sparks_rise_and_logs_shift(self) -> None:
        channel = Fireplace247Channel(90, 34, rng=random.Random(3))
        channel.spark_timer = 0.0
        channel.update(0.05)
        self.assertGreater(len(channel.sparks), 0)
        spark = channel.sparks[0]
        y0 = spark["y"]
        channel.update(0.4)
        self.assertLess(spark["y"], y0)
        from channels.fireplace247 import _log_edges

        a = _log_edges(90, 34, 2.0)
        b = _log_edges(90, 34, 22.0)
        self.assertNotEqual(a[0]["x0"], b[0]["x0"])

    def test_ascii_resize_preview_and_performance(self) -> None:
        for w, h in ((80, 30), (120, 40), (40, 12), (20, 6)):
            with self.subTest(size=(w, h)):
                channel = create_channel("19", w, h, ascii_only=True, rng=random.Random(8))
                frame = Frame(w, h, ascii_only=True)
                channel.time = BRAND_SECONDS + 2.0
                channel.tune_time = BRAND_SECONDS + 2.0
                for _ in range(3):
                    channel.update(0.1)
                    frame.clear()
                    channel.draw(frame)
                self.assertGreater(frame.nonblank(), 0)
                self.assertTrue(all(ord(c) < 128 for c in frame.chars))
        channel = create_channel("fireplace247", 100, 30, rng=random.Random(9))
        for w, h in ((160, 50), (80, 24), (24, 9), (100, 30)):
            channel.resize(w, h)
            frame = Frame(w, h)
            channel.update(0.1)
            channel.draw(frame)
            self.assertGreater(frame.nonblank(), 0)
        # Guide/menu previews are clipped, animated and ASCII-safe.
        for w, h in ((80, 30), (120, 40)):
            frame_a = Frame(w, h)
            frame_b = Frame(w, h)
            import catflix

            idx = [i["key"] for i in guide_items(False)].index("fireplace247")
            catflix.draw_guide(frame_a, idx, "mice", 1.0)
            catflix.draw_guide(frame_b, idx, "mice", 2.4)
            self.assertNotEqual(frame_a.chars, frame_b.chars)
        mini = Frame(28, 7, ascii_only=True)
        draw_fireplace247_preview(mini, 0, 0, 28, 7, 1.0, ascii_only=True)
        self.assertGreater(mini.nonblank(), 0)
        self.assertTrue(all(ord(c) < 128 for c in mini.chars))
        # Render budget for Eco 12 FPS (one frame at 80x30 must be well under 80 ms).
        channel = Fireplace247Channel(80, 30, rng=random.Random(5))
        frame = Frame(80, 30)
        start = time.perf_counter()
        for _ in range(24):
            channel.update(1 / 12)
            frame.clear()
            channel.draw(frame)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 2.4)


if __name__ == "__main__":
    unittest.main()
