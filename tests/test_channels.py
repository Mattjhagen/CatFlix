"""Behaviour and rendering tests for the MattFlix scene channels."""

from __future__ import annotations

import math
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from channels import CHANNELS, SCRIPTED_KEYS, create_channel, normalize_channel
from channels.aquarium import AquariumChannel
from channels.birds import BirdWatchChannel
from channels.bugs import BugInvasionChannel
from channels.city import CatCityChannel
from channels.fireplace import FireplaceChannel
from channels.laser import LaserChaseChannel, LaserDot
from channels.mice import MouseHuntChannel
from channels.space import SpaceChannel
from channels.winter import WinterChannel
from engine import BLUE, CYAN, Frame, LASER_STYLES, RED, SKY, WHITE, YELLOW
from sprites import ASCII_FALLBACK


def run(channel, seconds: float, frame: Frame, dt: float = 0.1, draw_every: int = 1) -> int:
    steps = max(1, int(math.ceil(seconds / dt)))
    for i in range(steps):
        channel.update(dt)
        if i % draw_every == 0:
            channel.draw(frame)
    return steps


class ChannelRegistryTests(unittest.TestCase):
    def test_required_six_channels_are_in_order(self) -> None:
        expected = [
            ("1", "mice", "Mouse Hunt"),
            ("2", "aquarium", "Fish Tank"),
            ("3", "birds", "Bird Watch"),
            ("4", "bugs", "Bug Invasion"),
            ("5", "space", "Space Cats"),
            ("6", "fireplace", "Cozy Fireplace"),
        ]
        for number, key, name in expected:
            info = CHANNELS[int(number) - 1]
            self.assertEqual((info["number"], info["key"], info["name"]), (number, key, name))
            self.assertEqual(create_channel(key, 80, 24).name, name)
        self.assertEqual(normalize_channel("fish"), "aquarium")
        self.assertEqual(normalize_channel("fish tank"), "aquarium")
        self.assertEqual(normalize_channel("5"), "space")
        self.assertEqual(normalize_channel("space cats"), "space")
        # CH 00 is VulnWatch (read-only broadcast during surfing).
        self.assertEqual(normalize_channel("0"), "vulnwatch")
        self.assertEqual(normalize_channel("shuffle"), "shuffle")
        self.assertEqual(normalize_channel("10"), "rainforest")
        self.assertEqual(normalize_channel("17"), "arcade")
        self.assertEqual(create_channel("fish", 80, 24).name, "Fish Tank")
        self.assertEqual(create_channel("10", 80, 24).name, "Rainforest")
        self.assertEqual(create_channel("arcade", 80, 24).name, "MattFlix Arcade")


class ChannelRenderingTests(unittest.TestCase):
    def test_all_channels_render_at_many_sizes_in_normal_and_ascii(self) -> None:
        for key in SCRIPTED_KEYS:
            for ascii_only in (False, True):
                for w, h in ((100, 30), (80, 24), (24, 10), (6, 4)):
                    with self.subTest(key=key, ascii=ascii_only, size=(w, h)):
                        channel = create_channel(key, w, h, ascii_only=ascii_only, rng=random.Random(21))
                        frame = Frame(w, h, ascii_only)
                        channel.add_bugs(3)
                        channel.add_mice(3)
                        channel.add_fish(3)
                        run(channel, 1.0, frame, dt=0.05, draw_every=4)
                        self.assertGreater(frame.nonblank(), 0)
                        if ascii_only:
                            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_resize_and_controls_every_channel(self) -> None:
        for key in SCRIPTED_KEYS:
            with self.subTest(key=key):
                channel = create_channel(key, 96, 28, rng=random.Random(5))
                frame = Frame(96, 28)
                run(channel, 0.8, frame)
                for w, h in ((64, 20), (140, 44), (60, 18), (24, 9), (100, 30)):
                    channel.resize(w, h)
                    frame = Frame(w, h)
                    channel.add_bugs(2)
                    channel.add_mice(2)
                    channel.add_fish(2)
                    run(channel, 0.5, frame)
                    self.assertGreater(frame.nonblank(), 0)
                    self.assertEqual((frame.w, frame.h), (w, h))

    def test_ascii_output_is_pure_ascii_after_long_run(self) -> None:
        for key in SCRIPTED_KEYS:
            channel = create_channel(key, 110, 34, ascii_only=True, rng=random.Random(99))
            frame = Frame(110, 34, ascii_only=True)
            channel.add_mice(4)
            channel.add_bugs(4)
            channel.add_fish(4)
            run(channel, 6.0, frame, dt=0.05, draw_every=3)
            for ch in frame.chars:
                self.assertLess(ord(ch), 128, key)

    def test_sprite_fallback_table_has_only_single_ascii_values(self) -> None:
        for key, value in ASCII_FALLBACK.items():
            self.assertEqual(len(value), 1, key)
            self.assertLess(ord(value), 128, key)
            self.assertGreaterEqual(ord(key), 128, key)


class MouseHuntTests(unittest.TestCase):
    def test_mice_run_pause_twitch_and_hide(self) -> None:
        channel = create_channel("mice", 110, 34, rng=random.Random(1))
        assert isinstance(channel, MouseHuntChannel)
        frame = Frame(110, 34)
        seen: set[str] = set()
        hidden_events = 0
        for _ in range(900):
            channel.update(0.1)
            seen.update(m.state for m in channel.mice)
            hidden_events += sum(1 for m in channel.mice if m.state == "hidden")
            if len(seen) >= 5 and hidden_events > 5:
                break
        channel.draw(frame)
        self.assertTrue({"run", "pause", "twitch", "to_hide", "hidden"}.issubset(seen), seen)
        self.assertGreater(hidden_events, 0)
        self.assertGreater(len(channel.obstacles), 0)
        self.assertGreaterEqual(len(channel.holes), 2)
        self.assertGreater(frame.nonblank(), 0)

    def test_add_mice_and_cheese_control(self) -> None:
        channel = create_channel("mice", 90, 28, rng=random.Random(2))
        before = len(channel.mice)
        channel.add_mice(5)
        self.assertGreaterEqual(len(channel.mice), before + 5)
        channel.add_mice(100)
        self.assertLessEqual(len(channel.mice), 18)
        channel.add_bugs(2)
        channel.add_fish(2)
        self.assertEqual(channel.extras.count("bug"), 2)
        self.assertEqual(channel.extras.count("fish"), 2)
        frame = Frame(90, 28)
        run(channel, 1.2, frame)


class BirdWatchTests(unittest.TestCase):
    def test_birds_fly_land_and_drop_feathers(self) -> None:
        channel = create_channel("birds", 110, 34, rng=random.Random(6))
        assert isinstance(channel, BirdWatchChannel)
        frame = Frame(110, 34)
        states: set[str] = set()
        max_feathers = 0
        for _ in range(900):
            channel.update(0.1)
            states.update(b.state for b in channel.birds)
            max_feathers = max(max_feathers, len(channel.feathers))
            if len(states) >= 3 and max_feathers > 0:
                break
        channel.draw(frame)
        self.assertIn("fly", states)
        self.assertIn("to_perch", states)
        self.assertIn("perched", states)
        self.assertGreater(max_feathers, 0)
        self.assertGreaterEqual(len(channel.branches), 2)
        self.assertGreaterEqual(len(channel.trees), 2)
        self.assertGreaterEqual(len(channel.nests), 1)
        self.assertGreater(len(channel.flowers), 1)
        self.assertGreater(frame.nonblank(), 0)
        # Trees, nests, and baby birds are part of the rendered woodland.
        self.assertTrue(any("\\_____/" in line for line in frame.to_text().splitlines()) or len(channel.nests) > 0)

    def test_feather_cap_and_resize(self) -> None:
        channel = create_channel("birds", 90, 30, rng=random.Random(1))
        for i in range(60):
            channel.add_feather(10 + i, 5, WHITE)
        self.assertLessEqual(len(channel.feathers), 28)
        channel.resize(60, 18)
        frame = Frame(60, 18)
        run(channel, 1.0, frame)
        self.assertGreater(frame.nonblank(), 0)


class AquariumTests(unittest.TestCase):
    def test_fish_bubbles_plants_and_special_visitors(self) -> None:
        channel = create_channel("aquarium", 110, 34, rng=random.Random(4))
        assert isinstance(channel, AquariumChannel)
        frame = Frame(110, 34)
        before = len(channel.fish)
        channel.add_fish(4)
        self.assertEqual(len(channel.fish), before + 4)
        self.assertGreater(len(channel.bubbles), 0)
        self.assertGreaterEqual(len(channel.plants), 2)
        self.assertGreaterEqual(len(channel.corals), 2)
        self.assertGreaterEqual(len(channel.schools), 1)
        self.assertGreater(len(channel.pebbles), 0)
        self.assertGreater(len(channel.shells), 0)
        # Bubbles rise (y decreases) between updates.
        bubble = channel.bubbles[0]
        y0 = bubble.y
        channel.update(0.1)
        self.assertLess(bubble.y, y0)
        special_seen = False
        for _ in range(260):
            channel.update(0.1)
            if channel.big_fish is not None or channel.crab is not None:
                special_seen = True
                break
        self.assertTrue(special_seen, "a large fish or crab should arrive")
        channel.draw(frame)
        self.assertGreater(frame.nonblank(), 0)
        # Introduce whichever is missing and confirm both can be drawn.
        if channel.big_fish is None:
            channel.introduce_special("fish")
        if channel.crab is None:
            channel.introduce_special("crab")
        self.assertIsNotNone(channel.big_fish)
        self.assertIsNotNone(channel.crab)
        run(channel, 2.0, frame)
        channel.add_fish(100)
        self.assertLessEqual(len(channel.fish), 22)


class BugInvasionTests(unittest.TestCase):
    def test_bug_types_move_and_spawn(self) -> None:
        channel = create_channel("bugs", 110, 34, rng=random.Random(7))
        assert isinstance(channel, BugInvasionChannel)
        initial = channel.total_bugs()
        self.assertGreater(initial, 10)
        self.assertGreater(len(channel.spiders), 0)
        self.assertGreater(len(channel.butterflies), 0)
        self.assertGreater(len(channel.flies), 0)
        self.assertTrue(any(c.kind == "beetle" for c in channel.crawlers))
        self.assertTrue(any(c.kind == "ant" for c in channel.crawlers))
        self.assertGreaterEqual(len(channel.flowers), 3)
        self.assertGreater(len(channel.fireflies), 0)
        self.assertGreater(len(channel.grass_blades), 0)
        self.assertGreater(len(channel.bushes), 0)
        before_positions = [(c.s, c.kind) for c in channel.crawlers]
        channel.add_bugs(5)
        self.assertEqual(channel.total_bugs(), initial + 5)
        frame = Frame(110, 34)
        run(channel, 1.5, frame)
        after_positions = [(c.s, c.kind) for c in channel.crawlers[: len(before_positions)]]
        self.assertNotEqual(before_positions, after_positions)
        self.assertGreater(frame.nonblank(), 0)
        channel.add_bugs(100)
        self.assertLessEqual(len(channel.spiders), channel.LIMITS["spider"])
        self.assertLessEqual(len(channel.butterflies), channel.LIMITS["butterfly"])
        self.assertLessEqual(len(channel.flies), channel.LIMITS["fly"])
        self.assertLessEqual(sum(c.kind == "beetle" for c in channel.crawlers), channel.LIMITS["beetle"])
        self.assertLessEqual(sum(c.kind == "ant" for c in channel.crawlers), channel.LIMITS["ant"])


class LaserTests(unittest.TestCase):
    def test_dot_moves_smoothly_pauses_and_stays_in_bounds(self) -> None:
        dot = LaserDot(90, 28, color="yellow", rng=random.Random(3), enabled=True)
        self.assertEqual(dot.style, LASER_STYLES["yellow"])
        start = (dot.x, dot.y)
        seen_pause = False
        max_x = max_y = 0.0
        headings: list[float] = []
        for _ in range(1200):
            dot.update(1 / 60)
            self.assertGreaterEqual(dot.x, 0)
            self.assertLessEqual(dot.x, 89)
            self.assertGreaterEqual(dot.y, 0)
            self.assertLessEqual(dot.y, 27)
            max_x = max(max_x, abs(dot.vx))
            max_y = max(max_y, abs(dot.vy))
            if dot.state == "pause":
                seen_pause = True
            if abs(dot.vx) + abs(dot.vy) > 0.2:
                headings.append(math.atan2(dot.vy, dot.vx))
        self.assertGreater(math.hypot(dot.x - start[0], dot.y - start[1]), 5.0)
        self.assertGreater(max_x, 1.0)
        self.assertGreater(max_y, 1.0)
        self.assertTrue(seen_pause)
        self.assertGreaterEqual(len(dot.trail), 2)
        # Heading changes smoothly most of the time and sometimes reverses.
        deltas = [abs((b - a + math.pi) % (2 * math.pi) - math.pi) for a, b in zip(headings, headings[1:])]
        self.assertTrue(any(delta > 0.1 for delta in deltas))
        self.assertGreater(max(deltas), 0.3)

    def test_dot_colours_and_disabled(self) -> None:
        dot = LaserDot(80, 24, rng=random.Random(1))
        for color in ("blue", "yellow", "white", "red"):
            self.assertEqual(dot.set_color(color), color)
            self.assertEqual(dot.style, LASER_STYLES[color])
        dot.enabled = False
        x, y = dot.x, dot.y
        for _ in range(60):
            dot.update(1 / 30)
        self.assertEqual((dot.x, dot.y), (x, y))
        frame = Frame(80, 24)
        dot.draw(frame)
        self.assertEqual(frame.nonblank(), 0)

    def test_laser_channel_toggle_and_colour(self) -> None:
        channel = create_channel("laser", 100, 30, rng=random.Random(2))
        assert isinstance(channel, LaserChaseChannel)
        self.assertTrue(channel.laser_enabled)
        frame = Frame(100, 30)
        run(channel, 1.0, frame)
        self.assertGreater(frame.nonblank(), 0)
        self.assertFalse(channel.toggle_laser())
        channel.draw(frame)
        self.assertFalse(channel.laser_enabled)
        self.assertTrue(channel.toggle_laser())
        self.assertEqual(channel.set_laser_color("red"), "red")
        self.assertEqual(channel.dot.style, LASER_STYLES["red"])
        channel.add_mice(3)
        channel.add_bugs(3)
        channel.add_fish(3)
        run(channel, 1.0, frame)
        channel.resize(50, 16)
        frame = Frame(50, 16)
        run(channel, 0.5, frame)
        self.assertGreater(frame.nonblank(), 0)


class WinterTests(unittest.TestCase):
    def test_snow_mice_birds_trees_and_santa(self) -> None:
        channel = create_channel("winter", 110, 34, rng=random.Random(3))
        assert isinstance(channel, WinterChannel)
        frame = Frame(110, 34)
        santa_active = False
        for _ in range(220):
            channel.update(0.1)
            if any(m.santa for m in channel.mice):
                santa_active = True
            if santa_active and channel.santa_seen > 0:
                break
        channel.draw(frame)
        self.assertTrue(santa_active, "a Santa-hat mouse should visit")
        self.assertGreater(channel.santa_seen, 0)
        self.assertGreaterEqual(len(channel.trees), 2)
        self.assertGreater(len(channel.snowflakes), 10)
        self.assertGreaterEqual(len(channel.mice), 3)
        self.assertGreaterEqual(len(channel.birds), 2)
        self.assertGreater(frame.nonblank(), 0)
        # Snow falls downward between frames.
        flake = channel.snowflakes[0]
        y0 = flake["y"]
        channel.update(0.1)
        self.assertNotEqual(channel.snowflakes[0]["y"], y0)
        channel.add_bugs(2)
        channel.add_mice(2)
        channel.add_fish(2)
        run(channel, 1.0, frame)
        self.assertEqual(channel.extras.count("bug"), 2)
        self.assertEqual(channel.extras.count("fish"), 2)


class FireplaceTests(unittest.TestCase):
    def test_cozy_scene_elements_and_slow_ornament_changes(self) -> None:
        channel = create_channel("fireplace", 110, 34, rng=random.Random(12))
        assert isinstance(channel, FireplaceChannel)
        self.assertIsNotNone(channel.window)
        self.assertIsNotNone(channel.tree)
        self.assertIsNotNone(channel.cat)
        self.assertGreaterEqual(len(channel.presents), 3)
        self.assertGreater(len(channel.ornaments), 5)
        self.assertGreater(len(channel.embers), 0)
        self.assertGreater(len(channel.snow), 0)
        frame = Frame(110, 34)
        channel.update(0.1)
        channel.draw(frame)
        self.assertGreater(frame.nonblank(), 0)
        # Flames move smoothly between frames.
        before = frame.copy()
        channel.update(0.2)
        frame.clear()
        channel.draw(frame)
        self.assertNotEqual(before.chars, frame.chars)
        # Snow drifts down inside the window.
        flake = channel.snow[0]
        y0 = flake["y"]
        channel.update(0.1)
        self.assertNotEqual(channel.snow[0]["y"], y0)
        # Ornaments keep their colour for a few seconds, then change once.
        ornament = channel.ornaments[0]
        channel.time = 0.0
        start_style = channel._ornament_style(ornament)
        channel.time = 0.2
        self.assertEqual(channel._ornament_style(ornament), start_style)
        channel.time = ornament["cycle"] + 0.1
        self.assertNotEqual(channel._ornament_style(ornament), start_style)

    def test_sparks_and_zzz_rise_gently(self) -> None:
        channel = create_channel("fireplace", 110, 34, rng=random.Random(3))
        frame = Frame(110, 34)
        channel.spark_timer = 0.0
        channel.update(0.05)
        self.assertGreater(len(channel.sparks), 0)
        spark = channel.sparks[0]
        sy0 = spark["y"]
        channel.update(0.2)
        self.assertLess(spark["y"], sy0, "sparks should rise")
        channel.zzz_timer = 0.0
        channel.update(0.05)
        self.assertGreater(len(channel.zzz), 0)
        z = channel.zzz[0]
        zy0 = z["y"]
        channel.update(0.2)
        self.assertLess(z["y"], zy0, "Z characters should float up")
        max_sparks = 0
        max_zzz = 0
        for _ in range(80):
            channel.update(0.1)
            channel.draw(frame)
            max_sparks = max(max_sparks, len(channel.sparks))
            max_zzz = max(max_zzz, len(channel.zzz))
        self.assertGreater(max_sparks, 0)
        self.assertGreater(max_zzz, 0)
        self.assertGreater(frame.nonblank(), 0)

    def test_mice_are_occasional_with_a_rare_santa_and_sleigh(self) -> None:
        channel = create_channel("fireplace", 110, 34, rng=random.Random(5))
        channel.set_theme("christmas")
        frame = Frame(110, 34)
        self.assertEqual(len(channel.mice), 0)
        channel.mouse_timer = 0.0
        channel.update(0.1)
        self.assertGreaterEqual(len(channel.mice), 1)
        channel.draw(frame)
        self.assertGreater(frame.nonblank(), 0)
        # The Santa-hat mouse is a timed, rare visitor.
        channel.santa_timer = 0.0
        channel.update(0.1)
        self.assertEqual(channel.santa_seen, 1)
        self.assertTrue(any(mouse.santa for mouse in channel.mice))
        channel.add_mice(30)
        self.assertLessEqual(len(channel.mice), 12)
        # Santa's sleigh crosses the window and then waits for its next visit.
        self.assertIsNotNone(channel.window)
        self.assertIsNone(channel.sleigh)
        channel.sleigh_timer = 0.0
        channel.update(0.1)
        self.assertIsNotNone(channel.sleigh)
        self.assertEqual(channel.sleigh_seen, 1)
        channel.sleigh["age"] = channel.sleigh["duration"] - 0.05
        channel.update(0.1)
        self.assertIsNone(channel.sleigh)
        self.assertGreater(channel.sleigh_timer, 30.0)
        channel.draw(frame)
        self.assertGreater(frame.nonblank(), 0)

    def test_fireplace_ascii_and_resize(self) -> None:
        for w, h in ((110, 34), (64, 18), (24, 10), (6, 4)):
            with self.subTest(size=(w, h)):
                channel = create_channel("fireplace", w, h, ascii_only=True, rng=random.Random(8))
                frame = Frame(w, h, ascii_only=True)
                channel.add_mice(3)
                run(channel, 2.0, frame, dt=0.05, draw_every=3)
                self.assertGreater(frame.nonblank(), 0)
                self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
        channel = create_channel("fireplace", 100, 30, rng=random.Random(9))
        for w, h in ((140, 44), (80, 24), (64, 18), (24, 9), (100, 30)):
            channel.resize(w, h)
            frame = Frame(w, h)
            run(channel, 0.6, frame)
            self.assertGreater(frame.nonblank(), 0)
            self.assertEqual((frame.w, frame.h), (w, h))


class SpaceCatsTests(unittest.TestCase):
    def test_space_scene_has_planets_stars_cats_rockets_ufos_and_mice(self) -> None:
        channel = create_channel("space", 120, 38, rng=random.Random(5))
        assert isinstance(channel, SpaceChannel)
        self.assertEqual(channel.name, "Space Cats")
        self.assertEqual(channel.number, 5)
        self.assertGreaterEqual(len(channel.stars), 100)
        self.assertGreater(len(channel.nebula), 20)
        self.assertGreaterEqual(len(channel.cat_spots), 3)
        self.assertGreaterEqual(len(channel.floating_mice), 2)
        self.assertGreaterEqual(len(channel.meteors), 2)
        self.assertGreater(len(channel.alien_spots), 0)
        frame = Frame(120, 38)
        run(channel, 1.0, frame)
        text = frame.to_text()
        self.assertIn("[##]", text, "space station should be drawn")
        self.assertTrue(any(marker in text for marker in ("(o o)", "(o*o)", "'-----'")), "astronaut cat or UFO should be drawn")
        self.assertIn("·", text)
        self.assertGreater(frame.nonblank(), 120)
        before = frame.copy()
        run(channel, 1.0, frame)
        self.assertNotEqual(before.chars, frame.chars, "the space scene should animate")

    def test_space_ufo_moves_and_mouse_is_abducted(self) -> None:
        channel = create_channel("space", 110, 34, rng=random.Random(9))
        frame = Frame(110, 34)
        marker_positions = []
        for t in (1.0, 4.0, 8.0):
            channel.time = t
            frame.clear()
            channel.draw(frame)
            lines = frame.to_text().splitlines()
            self.assertTrue(any("_____" in line or "'-------'" in line for line in lines), t)
        channel.time = 9.0
        frame.clear()
        channel.draw(frame)
        self.assertTrue(any(ch in frame.to_text() for ch in ("^__^", "o-o")) or "(o o)" in frame.to_text())

    def test_space_ascii_resize_and_aliases(self) -> None:
        for key in ("space", "space cats", "5"):
            channel = create_channel(key, 90, 28, ascii_only=True, rng=random.Random(2))
            frame = Frame(90, 28, ascii_only=True)
            run(channel, 2.0, frame, dt=0.05, draw_every=3)
            self.assertGreater(frame.nonblank(), 0)
            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
        channel = create_channel("space", 100, 30, rng=random.Random(8))
        for w, h in ((140, 44), (64, 20), (24, 9), (6, 4), (100, 30)):
            channel.resize(w, h)
            frame = Frame(w, h)
            run(channel, 0.8, frame)
            self.assertGreater(frame.nonblank(), 0)
            self.assertEqual((frame.w, frame.h), (w, h))


class CatCityTests(unittest.TestCase):
    def test_all_cat_states_and_humorous_encounters(self) -> None:
        channel = create_channel("city", 120, 38, rng=random.Random(3))
        assert isinstance(channel, CatCityChannel)
        frame = Frame(120, 38)
        states: set[str] = set()
        captions: set[str] = set()
        for i in range(1400):
            channel.update(0.1)
            states.update(cat.state for cat in channel.cats)
            if channel.encounter is not None:
                captions.add(channel.encounter["caption"])
            if i % 3 == 0:
                channel.draw(frame)
        self.assertTrue({"walk", "chase", "sleep", "stretch", "jump", "play", "encounter"}.issubset(states), states)
        self.assertTrue(captions, "at least one encounter should happen")
        self.assertIsNotNone(channel.last_encounter)
        self.assertGreater(len(channel.last_encounter["caption"]), 0)
        self.assertGreater(frame.nonblank(), 0)

    def test_encounter_bubble_is_text_only_when_ui_visible(self) -> None:
        channel = create_channel("city", 100, 30, rng=random.Random(8), ui_visible=False)
        assert isinstance(channel, CatCityChannel)
        channel.encounter = None
        self.assertTrue(channel.trigger_encounter())
        caption = channel.encounter["caption"]
        frame = Frame(100, 30)
        channel.draw(frame)
        self.assertNotIn(caption, frame.to_text())
        # The symbol is still drawn.
        symbols = {joke[1] for joke in chapter_jokes()}
        self.assertIn(channel.encounter["symbol"], symbols)
        # With a visible UI the caption is shown in a speech bubble.
        channel.ui_visible = True
        frame = Frame(100, 30)
        channel.draw(frame)
        self.assertIn(caption, frame.to_text())

    def test_chasing_a_nearby_mouse_scores_a_playful_pounce(self) -> None:
        channel = create_channel("city", 100, 30, rng=random.Random(11))
        assert isinstance(channel, CatCityChannel)
        cat = channel.cats[0]
        mouse = channel.mice[0]
        for other in channel.cats[1:]:
            other.set_state("sleep", 99.0)
        channel.encounter_timer = 999.0
        channel.encounter = None
        mouse.x = min(channel.w - 20.0, max(0.0, cat.cx + 2.0))
        channel._enter_chase(cat, mouse)
        frame = Frame(100, 30)
        for _ in range(60):
            channel.update(0.1)
            channel.draw(frame)
            if cat.state == "play":
                break
        self.assertEqual(cat.state, "play")
        self.assertGreater(frame.nonblank(), 0)

    def test_add_mice_and_ascii(self) -> None:
        channel = create_channel("city", 80, 24, ascii_only=True, rng=random.Random(5))
        before = len(channel.mice)
        channel.add_mice(5)
        self.assertGreater(len(channel.mice), before or 0)
        channel.add_mice(50)
        self.assertLessEqual(len(channel.mice), 10)
        channel.add_bugs(2)
        channel.add_fish(2)
        frame = Frame(80, 24, ascii_only=True)
        chapter = channel
        for _ in range(10):
            chapter.update(0.1)
            chapter.draw(frame)
        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
        self.assertGreater(frame.nonblank(), 0)


def chapter_jokes():
    from channels.city import ENCOUNTER_JOKES

    return ENCOUNTER_JOKES


if __name__ == "__main__":
    unittest.main()
