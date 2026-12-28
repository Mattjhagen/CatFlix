"""V2.4 regression tests for the MattFlix Ambient Collection."""

from __future__ import annotations

import curses
import random
import unittest

import ambient
import catflix
from channels import (
    AMBIENT_CHANNELS,
    guide_items,
    manual_channel_keys,
    normalize_channel,
)
from engine import Frame, HeadlessRenderer
from tests.test_cli import FakeScreen

NEW_AMBIENT_KEYS = [item["key"] for item in AMBIENT_CHANNELS]
ALL_AMBIENT_KEYS = ["fireplace", "fireplace247"] + NEW_AMBIENT_KEYS


def make_app(start: str = "rainy_night", w: int = 120, h: int = 40, **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, **kwargs,
    )
    return app, app.controller, renderer, screen


class AmbientRegistryTests(unittest.TestCase):
    def test_numbers_aliases_and_guide_category(self) -> None:
        numbers = {item["key"]: int(item["number"]) for item in AMBIENT_CHANNELS}
        self.assertEqual(list(numbers.values()), [20, 21, 22, 23, 24, 27, 28, 29, 30, 31, 32, 33])
        all_items = guide_items(False)
        all_numbers = [int(i["number"]) for i in all_items if str(i["number"]).isdigit()]
        self.assertEqual(len(all_numbers), len(set(all_numbers)))
        ambient_items = guide_items(False, category="ambient")
        self.assertEqual([i["key"] for i in ambient_items], ALL_AMBIENT_KEYS)
        self.assertTrue(all(i.get("category") == "ambient" for i in ambient_items))
        for item in AMBIENT_CHANNELS:
            key = item["key"]
            number = item["number"]
            self.assertEqual(normalize_channel(number), key)
            self.assertEqual(normalize_channel("ch" + number), key)
            self.assertEqual(normalize_channel(item["name"]), key)
            self.assertNotIn(key, manual_channel_keys()[:18])
        self.assertEqual(normalize_channel("lighthouse"), "lighthouse")
        self.assertEqual(normalize_channel("back to 2002"), "back_to_2002")
        self.assertEqual(normalize_channel("ocean sunset"), "ocean_sunset")
        self.assertEqual(normalize_channel("33"), "ocean_sunset")
        self.assertNotIn("shuffle", manual_channel_keys())
        # CH 00 participates as the first read-only broadcast channel.
        self.assertEqual(manual_channel_keys()[0], "vulnwatch")


class AmbientSceneTests(unittest.TestCase):
    def test_all_new_scenes_render_ascii_safe_and_deterministic(self) -> None:
        for key in NEW_AMBIENT_KEYS:
            for w, h in ((80, 30), (40, 15), (132, 40)):
                frames = []
                for t in (0.0, 0.75, 3.5):
                    f = Frame(w, h, True)
                    ambient.draw_ambient_scene(f, key, t, key, ascii_only=True)
                    text = f.to_text()
                    self.assertTrue(text.strip(), (key, w, h))
                    self.assertTrue(all(ord(ch) < 128 for ch in f.chars), (key, w, h))
                    frames.append(text)
                self.assertNotEqual(frames[0], frames[1], key)
                self.assertNotEqual(frames[1], frames[2], key)
            a = Frame(80, 30, True)
            b = Frame(80, 30, True)
            ambient.draw_ambient_scene(a, key, 2.0, key, ascii_only=True)
            ambient.draw_ambient_scene(b, key, 2.0, key, ascii_only=True)
            self.assertEqual(a.chars, b.chars, key)
            self.assertEqual(a.styles, b.styles, key)

    def test_motion_is_slow_not_flashing(self) -> None:
        for key in NEW_AMBIENT_KEYS:
            a = Frame(80, 30, True)
            b = Frame(80, 30, True)
            ambient.draw_ambient_scene(a, key, 1.0, key, ascii_only=True)
            ambient.draw_ambient_scene(b, key, 1.05, key, ascii_only=True)
            changed = sum(1 for x, y in zip(a.chars, b.chars) if x != y)
            self.assertLess(changed / float(len(a.chars)), 0.25, key)

    def test_previews_are_animated_and_clipped(self) -> None:
        for key in NEW_AMBIENT_KEYS:
            a = Frame(40, 12, True)
            b = Frame(40, 12, True)
            ambient.draw_ambient_preview(a, key, 2, 2, 24, 6, 0.0, ascii_only=True)
            ambient.draw_ambient_preview(b, key, 2, 2, 24, 6, 2.0, ascii_only=True)
            self.assertTrue(a.to_text().strip(), key)
            self.assertNotEqual(a.chars, b.chars, key)
            self.assertTrue(all(ord(ch) < 128 for ch in a.chars), key)

    def test_channel_objects_use_shared_engine(self) -> None:
        from channels import create_channel
        for key in NEW_AMBIENT_KEYS:
            ch = create_channel(key, 80, 30, ascii_only=True, rng=random.Random(1))
            self.assertEqual(ch.id, key)
            self.assertEqual(ch.scene_key, key)
            self.assertTrue(getattr(ch, "ambient", False))
            f = Frame(80, 30, True)
            ch.update(0.5)
            ch.draw(f)
            self.assertTrue(f.to_text().strip(), key)

    def test_ambient_previews_in_guide_and_menu(self) -> None:
        for key in ("rainy_night", "old_library"):
            app, _ctrl, renderer, _screen = make_app(start=key)
            app.open_guide()
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("CHANNEL GUIDE", text)
            self.assertTrue(text.strip())
            app.handle_key(ord("q"))


class AmbientModeTests(unittest.TestCase):
    def test_toggle_and_branding_auto_hide(self) -> None:
        app, ctrl, renderer, _screen = make_app(start="rainy_night")
        self.assertFalse(app.ambient_mode)
        app.handle_key(ord("a"))
        self.assertTrue(app.ambient_mode)
        self.assertIn(ctrl.channel_key, ALL_AMBIENT_KEYS)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("CH 20", frame.to_text())
        app.ambient_brand_timer = 0.0
        frame.clear()
        app.render(frame)
        self.assertNotIn("CH 20", frame.to_text())
        app.handle_key(ord("a"))
        self.assertFalse(app.ambient_mode)
        frame.clear()
        app.render(frame)
        self.assertIn("CH 20", frame.to_text())
        app.handle_key(ord("q"))

    def test_live_a_enters_ambient_channel_when_needed(self) -> None:
        app, ctrl, _renderer, _screen = make_app(start="mice")
        app.handle_key(ord("a"))
        self.assertTrue(app.ambient_mode)
        ctrl.update(0.7)
        self.assertIn(ctrl.channel_key, ALL_AMBIENT_KEYS)
        app.handle_key(ord("q"))

    def test_rotation_intervals_and_circular_wrap(self) -> None:
        app, ctrl, _renderer, _screen = make_app(start="rainy_night", ambient_mode=True, ambient_rotate_minutes=15)
        self.assertTrue(app.ambient_mode)
        app._rotate_ambient_if_due(15 * 60 - 1)
        self.assertEqual(ctrl.channel_key, "rainy_night")
        app._rotate_ambient_if_due(1)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "old_library")
        self.assertEqual(app.ambient_elapsed, 0.0)
        self.assertEqual(app.ambient_brand_timer, 4.0)
        app.handle_key(ord("q"))

        app2, ctrl2, _r2, _s2 = make_app(start="ocean_sunset", ambient_mode=True, ambient_rotate_minutes=30)
        app2._rotate_ambient_if_due(30 * 60)
        ctrl2.update(0.7)
        self.assertEqual(ctrl2.channel_key, "fireplace")
        app2.handle_key(ord("q"))

        app3, ctrl3, _r3, _s3 = make_app(start="lighthouse", ambient_mode=True, ambient_rotate_minutes=0)
        app3._rotate_ambient_if_due(10 ** 6)
        ctrl3.update(0.7)
        self.assertEqual(ctrl3.channel_key, "lighthouse")
        app3.handle_key(ord("q"))

    def test_rotation_paused_while_guide_open_or_paused(self) -> None:
        app, ctrl, _renderer, _screen = make_app(start="rainy_night", ambient_mode=True, ambient_rotate_minutes=15)
        app.open_guide()
        app._rotate_ambient_if_due(15 * 60)
        self.assertEqual(ctrl.channel_key, "rainy_night")
        app.close_guide()
        app.paused = True
        app._rotate_ambient_if_due(15 * 60)
        self.assertEqual(ctrl.channel_key, "rainy_night")
        app.handle_key(ord("q"))

    def test_live_i_cycles_rotation_and_cli_options(self) -> None:
        app, _ctrl, _renderer, _screen = make_app(start="rainy_night", ambient_mode=True)
        seen = [app.ambient_rotate_minutes]
        for _ in range(4):
            app.handle_key(ord("i"))
            seen.append(app.ambient_rotate_minutes)
        self.assertEqual(seen, [30, 60, 0, 15, 30])
        self.assertIn("Never", app.toast_text or "") if seen[-1] == 0 else None
        app.handle_key(ord("q"))
        args = catflix.parse_args(["--ambient-mode", "--ambient-rotate", "never"])
        self.assertTrue(args.ambient_mode)
        self.assertEqual(args.ambient_rotate_minutes, 0)
        args2 = catflix.parse_args(["--ambient-rotate", "15"])
        self.assertEqual(args2.ambient_rotate_minutes, 15)

    def test_guide_ambient_category_and_mode_toggle(self) -> None:
        app, ctrl, renderer, _screen = make_app(start="rainy_night")
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        self.assertEqual(len(app.guide_items()), 43)
        app.handle_key(ord("A"))
        self.assertEqual(app.guide_category, "ambient")
        self.assertEqual([i["key"] for i in app.guide_items()], ALL_AMBIENT_KEYS)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("AMBIENT GUIDE", text)
        self.assertNotIn("DAILY BRIEFING", text)
        keys = [i["key"] for i in app.guide_items()]
        app.guide_selected = keys.index("lighthouse")
        app.handle_key(ord("M"))
        self.assertFalse(app.guide_open)
        self.assertTrue(app.ambient_mode)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "lighthouse")
        app.handle_key(ord("q"))

        app2, _ctrl2, _r2, _s2 = make_app(start="rainy_night")
        app2.handle_key(curses.KEY_LEFT)
        app2.handle_key(curses.KEY_END)
        self.assertEqual(app2.guide_items()[app2.guide_selected]["key"], "customerinfo")
        app2.handle_key(ord("A"))
        self.assertEqual(app2.guide_category, "ambient")
        app2.handle_key(ord("A"))
        self.assertIsNone(app2.guide_category)
        self.assertEqual(len(app2.guide_items()), 43)
        app2.handle_key(ord("q"))

    def test_ambient_hidden_hud_still_renders_scene_and_quick_guide(self) -> None:
        app, ctrl, renderer, _screen = make_app(start="northern_lights", ambient_mode=True)
        app.ambient_brand_timer = 0.0
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertTrue(frame.to_text().strip())
        self.assertNotIn("CH 29", frame.to_text())
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        self.assertEqual(ctrl.channel_key, "northern_lights")
        app.handle_key(ord("q"))


if __name__ == "__main__":
    unittest.main()
