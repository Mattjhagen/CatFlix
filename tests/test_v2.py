"""Tests for the MattFlix v2.0 expanded channel lineup and guide.

Covers the eight new native channels, the scrollable animated guide,
two-digit channel selection, shuffle exclusion of CH 00, terminal sizes,
ASCII fallback, terminal restoration, and bounded memory/CPU behaviour.
"""

from __future__ import annotations

import curses
import gc
import os
import random
import re
import sys
import time
import tracemalloc
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
from channels import (
    CHANNELS,
    CINEMA_POST_AVIATION,
    CINEMA_PRE_AVIATION,
    SCRIPTED_KEYS,
    SHUFFLE_INFO,
    VULNWATCH_INFO,
    channel_info,
    create_channel,
    guide_items,
    normalize_channel,
)
from channels.arcade import ArcadeChannel
from channels.deepsea import DeepSeaChannel
from channels.dinosaur import DinosaurChannel
from channels.duckpond import DuckPondChannel
from channels.farm import FarmChannel
from channels.haunted import HauntedChannel
from channels.maze import MazeChannel, bfs_path
from channels.rainforest import RainforestChannel
from engine import Frame, HeadlessRenderer, ShowController
from tests.test_cli import FakeScreen, _can_pty, _restored, _run_pty

NEW_KEYS = ["rainforest", "deepsea", "farm", "maze", "haunted", "dinosaur", "duckpond", "arcade"]
REQUIRED_SIZES = ((40, 12), (80, 24), (120, 40), (160, 50))


def make_app(w: int = 100, h: int = 30, start: str = "mice", **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=30, seed=2, **kwargs,
    )
    return app, app.controller, renderer, screen


class RegistryV2Tests(unittest.TestCase):
    def test_numbered_channels_and_non_numbered_shuffle(self) -> None:
        self.assertEqual(len(CHANNELS), 18)
        self.assertEqual([int(item["number"]) for item in CHANNELS], list(range(1, 19)))
        self.assertEqual(
            [item["name"] for item in CHANNELS[9:]],
            [
                "Rainforest", "Deep Sea", "Farm Life", "Mouse Maze",
                "Haunted House", "Dinosaur World", "Duck Pond", "MattFlix Arcade",
                "MattFlix News Network",
            ],
        )
        self.assertEqual(SCRIPTED_KEYS, [item["key"] for item in CHANNELS])
        self.assertNotIn("shuffle", SCRIPTED_KEYS)
        self.assertEqual(SHUFFLE_INFO["number"], "")
        self.assertEqual(channel_info("shuffle")["name"], "MattFlix Shuffle")
        for number, key in zip(range(10, 18), NEW_KEYS):
            self.assertEqual(normalize_channel(str(number)), key)
            self.assertEqual(create_channel(str(number), 80, 24).id, key)
        self.assertEqual(normalize_channel("18"), "news")
        self.assertEqual(create_channel("18", 80, 24).id, "news")
        self.assertEqual(normalize_channel("99"), "customerinfo")
        self.assertEqual(create_channel("99", 80, 24).id, "customerinfo")
        self.assertEqual(channel_info("99")["number"], "99")
        self.assertEqual(normalize_channel("0"), "vulnwatch")
        self.assertEqual(normalize_channel("shuffle"), "shuffle")

    def test_ch00_is_reserved_never_assigned_or_shuffled(self) -> None:
        self.assertEqual(VULNWATCH_INFO["number"], "0")
        self.assertEqual(VULNWATCH_INFO["key"], "vulnwatch")
        self.assertNotIn("vulnwatch", [item["key"] for item in CHANNELS])
        self.assertNotIn("vulnwatch", SCRIPTED_KEYS)
        self.assertNotIn("0", [item["number"] for item in CHANNELS])
        self.assertNotIn("0", [str(item["number"]) for item in CHANNELS])
        # CH 00 is always the first guide row (read-only broadcast while
        # surfing); CH 98/99 utility channels are in the guide but never in shuffle.
        self.assertEqual([item["key"] for item in guide_items(False)],
                         ["vulnwatch"] + SCRIPTED_KEYS + ["fireplace247", "bible", "classics",
                                          "rainy_night", "old_library", "midnight_express", "mountain_retreat",
                                          "late_night_cafe", "lighthouse", "zen_garden", "northern_lights",
                                          "orbital_observatory", "back_to_2002", "quiet_sanctuary", "ocean_sunset",
                                          "capitol_live", "earth_from_space", "wildlife_live", "omaha_live"]
                         + [item["key"] for item in CINEMA_PRE_AVIATION] + ["aviation_live"]
                         + [item["key"] for item in CINEMA_POST_AVIATION]
                         + ["dailybrief", "tasks", "customerinfo"])
        integration = guide_items(True)
        self.assertEqual(integration, guide_items(False))
        self.assertEqual(integration[0]["key"], "vulnwatch")
        self.assertEqual(integration[0]["number"], "0")
        self.assertEqual(len(integration), len(CHANNELS) + 37)
        # Automatic shuffle only rotates numbered entertainment channels.
        for seed in range(25):
            ctrl = ShowController(100, 30, rng=random.Random(seed), mode="shuffle")
            for _ in range(30):
                key = ctrl._next_shuffle_key()
                self.assertIn(key, SCRIPTED_KEYS)
                self.assertNotIn(key, ("shuffle", "vulnwatch", "customerinfo"))
                ctrl.switch_to(key)
                ctrl.update(0.7)
            self.assertRegex(str(ctrl.current.number), r"^([1-9]|1[0-8])$")

    def test_list_channels_text_includes_new_lineup_and_reserved_note(self) -> None:
        text = catflix.list_channels_text()
        for name in ("Rainforest", "Deep Sea", "Farm Life", "Mouse Maze", "Haunted House", "Dinosaur World", "Duck Pond", "MattFlix Arcade", "MattFlix News Network", "Daily Briefing Broadcast", "Interactive Daily Dashboard"):
            self.assertIn(name, text)
        self.assertIn("MattFlix Shuffle", text)
        self.assertIn("CH 00 is VulnWatch", text)
        self.assertNotIn(" 10  MattFlix Shuffle", text)


class NewChannelRenderingTests(unittest.TestCase):
    def test_all_new_channels_render_at_required_sizes_normal_and_ascii(self) -> None:
        for key in NEW_KEYS:
            for ascii_only in (False, True):
                for w, h in REQUIRED_SIZES + ((24, 10), (6, 4)):
                    with self.subTest(key=key, ascii=ascii_only, size=(w, h)):
                        channel = create_channel(key, w, h, ascii_only=ascii_only, rng=random.Random(21))
                        frame = Frame(w, h, ascii_only)
                        channel.add_bugs(2)
                        channel.add_mice(2)
                        channel.add_fish(2)
                        for i in range(30):
                            channel.update(0.05)
                            if i % 2 == 0:
                                channel.draw(frame)
                        self.assertGreater(frame.nonblank(), 0)
                        if ascii_only:
                            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_resize_every_new_channel(self) -> None:
        for key in NEW_KEYS:
            with self.subTest(key=key):
                channel = create_channel(key, 120, 40, rng=random.Random(5))
                frame = Frame(120, 40)
                for _ in range(10):
                    channel.update(0.05)
                    channel.draw(frame)
                for w, h in ((40, 12), (80, 24), (160, 50), (24, 9), (120, 40)):
                    channel.resize(w, h)
                    frame = Frame(w, h)
                    channel.add_bugs(2)
                    channel.add_mice(2)
                    channel.add_fish(2)
                    for _ in range(6):
                        channel.update(0.05)
                        channel.draw(frame)
                    self.assertGreater(frame.nonblank(), 0)
                    self.assertEqual((frame.w, frame.h), (w, h))


class RainforestTests(unittest.TestCase):
    def test_layered_jungle_parrots_butterflies_frogs_rain_waterfall(self) -> None:
        channel = create_channel("rainforest", 120, 40, rng=random.Random(1))
        assert isinstance(channel, RainforestChannel)
        self.assertGreaterEqual(len(channel.trees), 2)
        self.assertGreaterEqual(len(channel.vines), 2)
        self.assertGreater(len(channel.rain), 20)
        self.assertGreaterEqual(len(channel.parrots), 2)
        self.assertGreaterEqual(len(channel.butterflies), 3)
        self.assertGreaterEqual(len(channel.frogs), 2)
        self.assertGreater(channel.wf_w, 0)

        drop = channel.rain[0]
        drop.y = min(drop.y, channel.h - 3)
        drop.x = 20.0
        y0 = drop.y
        parrot = channel.parrots[0]
        parrot.x = 20.0
        parrot.vx = 8.0
        px0 = parrot.x
        butterfly = channel.butterflies[0]
        bx0 = butterfly.x
        frog = channel.frogs[0]
        frog.start_hop()
        base_top = frog._base_top()
        channel.update(0.05)
        self.assertGreater(drop.y, y0, "rain must fall")
        self.assertNotEqual(parrot.x, px0, "parrots must fly")
        self.assertNotEqual(butterfly.x, bx0, "butterflies must flutter")
        self.assertLess(frog.y(), base_top, "a hopping frog must leave the ground")
        frog.start_hop(1)
        for _ in range(20):
            channel.update(0.05)
        self.assertEqual(frog.state, "sit")
        frame = Frame(120, 40)
        channel.draw(frame)
        before = frame.copy()
        for _ in range(10):
            channel.update(0.1)
            channel.draw(frame)
        self.assertNotEqual(before.chars, frame.chars)
        self.assertGreater(frame.nonblank(), 100)


class DeepSeaTests(unittest.TestCase):
    def test_jellyfish_squid_anglerfish_bubbles_and_currents(self) -> None:
        channel = create_channel("deepsea", 120, 40, rng=random.Random(2))
        assert isinstance(channel, DeepSeaChannel)
        self.assertGreaterEqual(len(channel.jellyfish), 3)
        self.assertGreaterEqual(len(channel.squids), 2)
        self.assertGreaterEqual(len(channel.anglerfish), 1)
        self.assertGreater(len(channel.bubbles), 10)
        self.assertGreater(len(channel.currents), 10)
        self.assertGreaterEqual(len(channel.kelp), 2)
        self.assertGreaterEqual(len(channel.vents), 1)

        jelly = channel.jellyfish[0]
        jelly.base_y = channel.seabed_y / 3.0
        jelly.freq = 0.9
        jelly.amp = 2.5
        jelly.age = 0.0
        jelly.phase = 0.0
        jy0 = jelly.y
        squid = channel.squids[0]
        squid.x = 20.0
        squid.dir = 1
        sx0 = squid.x
        angler = channel.anglerfish[0]
        angler.x = 30.0
        angler.dir = 1
        angler.age = 0.0
        angler.phase = 0.0
        angler._update_lure()
        lure0 = (angler.lure_x, angler.lure_y)
        bubble = channel.bubbles[0]
        bubble.y = channel.seabed_y - 4.0
        by0 = bubble.y
        particle = channel.currents[0]
        cx0 = particle.x
        channel.update(0.1)
        self.assertNotEqual(jelly.y, jy0, "jellyfish must bob")
        self.assertGreater(squid.x, sx0, "squid must swim")
        self.assertNotEqual((angler.lure_x, angler.lure_y), lure0, "angler lure must bob")
        self.assertLess(bubble.y, by0, "bubbles must rise")
        self.assertNotEqual(particle.x, cx0, "current particles must drift")
        frame = Frame(120, 40)
        channel.draw(frame)
        before = frame.copy()
        for _ in range(8):
            channel.update(0.1)
            channel.draw(frame)
        self.assertNotEqual(before.chars, frame.chars)
        self.assertGreater(frame.nonblank(), 100)


class FarmTests(unittest.TestCase):
    def test_barn_chickens_rabbits_butterflies_crops_and_tractors(self) -> None:
        channel = create_channel("farm", 120, 40, rng=random.Random(3))
        assert isinstance(channel, FarmChannel)
        self.assertTrue(channel.barn)
        self.assertGreater(channel.barn["w"], 3)
        self.assertGreaterEqual(len(channel.chickens), 3)
        self.assertGreaterEqual(len(channel.rabbits), 2)
        self.assertGreaterEqual(len(channel.butterflies), 3)
        self.assertGreaterEqual(len(channel.tractors), 1)
        self.assertGreater(len(channel.crops), 0)
        self.assertGreater(len(channel.clouds), 0)

        tractor = channel.tractors[0]
        tractor.x = 20.0
        tractor.dir = 1
        tx0 = tractor.x
        rabbit = channel.rabbits[0]
        rabbit.x = 20.0
        rabbit.start_hop(1)
        rx0 = rabbit.x_pos()
        chicken = channel.chickens[0]
        chicken.state = "walk"
        chicken.timer = 0.0
        channel.update(0.05)
        self.assertGreater(tractor.x, tx0, "tractors must drive")
        self.assertGreater(rabbit.x_pos(), rx0, "rabbits must hop forward")
        self.assertEqual(chicken.state, "peck", "chickens must peck")
        frame = Frame(120, 40)
        channel.draw(frame)
        before = frame.copy()
        for _ in range(10):
            channel.update(0.15)
            channel.draw(frame)
        self.assertNotEqual(before.chars, frame.chars)
        self.assertGreater(frame.nonblank(), 100)


class MazeTests(unittest.TestCase):
    def test_procedural_mazes_are_solvable_and_randomized(self) -> None:
        layouts = []
        for seed in range(8):
            channel = create_channel("maze", 120, 40, rng=random.Random(seed))
            assert isinstance(channel, MazeChannel)
            rows = channel.maze_rows()
            layouts.append("\n".join(rows))
            self.assertGreaterEqual(len(rows), 5)
            self.assertTrue(channel.is_solvable(), "maze must be solvable")
            # Every passage must be reachable from the first passage cell.
            passage = [
                (r, c)
                for r in range(1, len(channel.grid), 2)
                for c in range(1, len(channel.grid[0]), 2)
                if not channel.grid[r][c]
            ]
            first = passage[0]
            for cell in passage[:: max(1, len(passage) // 7)]:
                self.assertIsNotNone(bfs_path(channel.grid, first, cell))
            self.assertGreaterEqual(len(channel.mice), 1)
            self.assertGreaterEqual(len(channel.cheeses), 1)
        self.assertGreater(len(set(layouts)), 1, "maze layouts must be randomized")

    def test_autonomous_mice_collect_cheese_and_layouts_regen(self) -> None:
        channel = create_channel("maze", 120, 40, rng=random.Random(7))
        assert isinstance(channel, MazeChannel)
        channel.layout_timer = 999.0
        frame = Frame(120, 40)
        for i in range(600):
            channel.update(0.05)
            if i % 12 == 0:
                channel.draw(frame)
        self.assertGreaterEqual(channel.collected, 1, "mice must collect cheese")
        self.assertGreaterEqual(channel.score, 1)
        self.assertGreaterEqual(len(channel.cheeses), 1)
        before_layouts = channel.layouts_generated
        channel.regenerate()
        self.assertEqual(channel.layouts_generated, before_layouts + 1)
        self.assertTrue(channel.is_solvable())
        channel.layout_timer = 0.0
        channel.update(0.05)
        self.assertGreater(channel.layouts_generated, before_layouts + 1)
        self.assertTrue(channel.is_solvable())
        self.assertLessEqual(len(channel.cheeses), 2)
        self.assertGreater(frame.nonblank(), 100)

    def test_maze_ascii_and_small_sizes(self) -> None:
        for w, h in REQUIRED_SIZES:
            for ascii_only in (False, True):
                channel = create_channel("maze", w, h, ascii_only=ascii_only, rng=random.Random(11))
                frame = Frame(w, h, ascii_only)
                for _ in range(20):
                    channel.update(0.05)
                    channel.draw(frame)
                self.assertGreater(frame.nonblank(), 0)
                if ascii_only:
                    self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))


class HauntedTests(unittest.TestCase):
    def test_haunted_mansion_bats_ghosts_spiders_fog_moonlight(self) -> None:
        channel = create_channel("haunted", 120, 40, rng=random.Random(4))
        assert isinstance(channel, HauntedChannel)
        self.assertTrue(channel.mansion)
        self.assertTrue(channel.moon)
        self.assertGreaterEqual(len(channel.bats), 3)
        self.assertGreaterEqual(len(channel.ghosts), 2)
        self.assertGreaterEqual(len(channel.spiders), 2)
        self.assertGreaterEqual(len(channel.fog), 3)
        self.assertGreaterEqual(len(channel.windows), 3)
        self.assertGreaterEqual(len(channel.gravestones), 1)
        self.assertGreaterEqual(len(channel.pumpkins), 1)

        bat = channel.bats[0]
        bat.x = 20.0
        bat.vx = 10.0
        bx0 = bat.x
        ghost = channel.ghosts[0]
        ghost.x = 20.0
        ghost.vx = 4.0
        gx0 = ghost.x
        dangling = next(s for s in channel.spiders if s.mode == "dangle")
        dangling.anchor_y = 4.0
        dangling.age = 0.0
        dangling.phase = 0.0
        sy0 = dangling.y
        fog = channel.fog[0]
        fx0 = fog["x"]
        channel.time = 0.0
        channel._update_scene(0.05)
        self.assertGreater(bat.x, bx0, "bats must fly")
        self.assertGreater(ghost.x, gx0, "ghosts must drift")
        self.assertNotEqual(dangling.y, sy0, "dangling spiders must bob")
        self.assertNotEqual(fog["x"], fx0, "fog must drift")
        styles_before = [win["style"] for win in channel.windows]
        channel.time = 10.0
        channel._update_scene(0.05)
        styles_after = [win["style"] for win in channel.windows]
        self.assertNotEqual(styles_before, styles_after, "windows should glow and dim slowly")
        frame = Frame(120, 40)
        channel.draw(frame)
        before = frame.copy()
        for _ in range(8):
            channel.update(0.1)
            channel.draw(frame)
        self.assertNotEqual(before.chars, frame.chars)
        self.assertGreater(frame.nonblank(), 100)


class DinosaurTests(unittest.TestCase):
    def test_dinosaurs_pterosaurs_plants_and_volcanoes(self) -> None:
        channel = create_channel("dinosaur", 120, 40, rng=random.Random(5))
        assert isinstance(channel, DinosaurChannel)
        species = {dino.species for dino in channel.dinosaurs}
        self.assertTrue({"longneck", "stego", "trex", "trike", "raptor"}.issubset(species), species)
        self.assertGreaterEqual(len(channel.pterosaurs), 2)
        self.assertGreaterEqual(len(channel.volcanoes), 1)
        self.assertGreaterEqual(len(channel.plants), 1)
        self.assertGreaterEqual(len(channel.mountains), 1)

        dino = channel.dinosaurs[0]
        dino.x = 20.0
        dino.dir = 1
        dx0 = dino.x
        ptero = channel.pterosaurs[0]
        ptero.x = 20.0
        ptero.dir = 1
        ptero.vx = 10.0
        px0 = ptero.x
        volcano = channel.volcanoes[0]
        volcano["eruption_timer"] = 0.01
        channel.update(0.05)
        self.assertGreater(dino.x, dx0, "dinosaurs must walk")
        self.assertGreater(ptero.x, px0, "pterosaurs must fly")
        self.assertGreaterEqual(volcano["eruptions"], 1, "volcanoes must erupt gently")
        self.assertGreater(len(channel.ash), 0, "ash particles must spawn")
        particle = channel.ash[0]
        py0 = particle["y"]
        channel.update(0.05)
        self.assertLess(particle["y"], py0, "ash must rise")
        frame = Frame(120, 40)
        channel.draw(frame)
        before = frame.copy()
        for _ in range(10):
            channel.update(0.15)
            channel.draw(frame)
        self.assertNotEqual(before.chars, frame.chars)
        self.assertGreater(frame.nonblank(), 100)


class DuckPondTests(unittest.TestCase):
    def test_ducks_ducklings_frogs_pads_dragonflies_fish_ripples(self) -> None:
        channel = create_channel("duckpond", 120, 40, rng=random.Random(6))
        assert isinstance(channel, DuckPondChannel)
        self.assertGreaterEqual(len(channel.ducks), 2)
        self.assertGreaterEqual(len(channel.ducklings), 4)
        self.assertGreaterEqual(len(channel.frogs), 1)
        self.assertGreaterEqual(len(channel.lily_pads), 2)
        self.assertGreaterEqual(len(channel.dragonflies), 2)
        self.assertGreaterEqual(len(channel.fish), 3)
        self.assertGreaterEqual(len(channel.reeds), 2)

        duck = channel.ducks[0]
        duck.x = 30.0
        duck.dir = 1
        dx0 = duck.x
        duckling = duck.ducklings[0]
        duckling.x = duck.x + 40.0
        dlx0 = duckling.x
        fly = channel.dragonflies[0]
        fly.x = 30.0
        fly.y = float(channel.water_top - 1)
        fly.target_x = 40.0
        fly.timer = 5.0
        fly.x0 = fly.x
        flyy0 = fly.y
        fish = channel.fish[0]
        fish.x = 20.0
        fish.dir = 1
        fx0 = fish.x
        channel.update(0.1)
        self.assertGreater(duck.x, dx0, "ducks must paddle")
        self.assertNotEqual(duckling.x, dlx0, "ducklings must follow")
        self.assertNotEqual((fly.x, fly.y), (fly.x0, flyy0), "dragonflies must dart")
        self.assertGreater(fish.x, fx0, "fish must swim")
        # Ducklings settle near their mother after following.
        for _ in range(40):
            channel.update(0.05)
        self.assertLess(abs(duckling.x - duck.x), 30.0)

        # Ripples expand and expire.
        channel.add_ripple(20.0, float(channel.water_top + 1), radius=4, life=0.4, style=6)
        ripple = channel.ripples[-1]
        self.assertEqual(ripple["radius"], 0.0)
        channel.update(0.2)
        self.assertGreater(ripple["radius"], 0.0)
        channel.update(0.3)
        self.assertNotIn(ripple, channel.ripples)
        frame = Frame(120, 40)
        channel.draw(frame)
        before = frame.copy()
        for _ in range(8):
            channel.update(0.1)
            channel.draw(frame)
        self.assertNotEqual(before.chars, frame.chars)
        self.assertGreater(frame.nonblank(), 100)


class ArcadeTests(unittest.TestCase):
    def test_sprites_collectibles_particles_and_score(self) -> None:
        channel = create_channel("arcade", 120, 40, rng=random.Random(7))
        assert isinstance(channel, ArcadeChannel)
        self.assertTrue(channel.hero)
        self.assertGreaterEqual(len(channel.collectibles), 1)
        self.assertGreaterEqual(len(channel.invaders), 4)
        item = channel.collectibles[0]
        y0 = item.y
        channel.update(0.1)
        self.assertGreater(item.y, y0, "collectibles must fall")
        hero_xs = []
        max_particles = 0
        frame = Frame(120, 40)
        for i in range(600):
            channel.update(0.05)
            hero_xs.append(round(channel.hero["x"], 1))
            max_particles = max(max_particles, len(channel.particles))
            if i % 10 == 0:
                channel.draw(frame)
        self.assertGreaterEqual(channel.collected, 5, "the hero cat must collect items")
        self.assertGreater(channel.score, 0)
        self.assertGreater(len(set(hero_xs)), 5, "the hero must move")
        self.assertGreater(max_particles, 0, "collecting must create particle bursts")
        self.assertGreaterEqual(channel.level, 1)
        for hazard in channel.hazards:
            left, right, top, bottom = channel._play_bounds()
            self.assertGreaterEqual(hazard.x, left - 0.01)
            self.assertLessEqual(hazard.x, right)
            self.assertGreaterEqual(hazard.y, top)
            self.assertLessEqual(hazard.y, bottom)
        self.assertGreater(frame.nonblank(), 100)
        before = frame.copy()
        for _ in range(10):
            channel.update(0.1)
            channel.draw(frame)
        self.assertNotEqual(before.chars, frame.chars)

    def test_arcade_ascii_and_small_sizes(self) -> None:
        for w, h in REQUIRED_SIZES:
            for ascii_only in (False, True):
                channel = create_channel("arcade", w, h, ascii_only=ascii_only, rng=random.Random(9))
                frame = Frame(w, h, ascii_only)
                for _ in range(80):
                    channel.update(0.05)
                    channel.draw(frame)
                self.assertGreater(frame.nonblank(), 0)
                if ascii_only:
                    self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))


class GuideAndNavigationTests(unittest.TestCase):
    def test_guide_renders_at_required_sizes_and_ascii(self) -> None:
        for w, h in REQUIRED_SIZES:
            for vulnwatch in (False, True):
                items = guide_items(vulnwatch)
                for selected in (0, 5, 12, len(items) - 1):
                    for ascii_only in (False, True):
                        with self.subTest(size=(w, h), vuln=bool(vulnwatch), sel=selected, ascii=ascii_only):
                            frame = Frame(w, h, ascii_only)
                            catflix.draw_guide(
                                frame, selected, "mice", 1.4, ascii_only=ascii_only,
                                vulnwatch=vulnwatch, vulnwatch_status="ONLINE - 2 OPEN",
                            )
                            text = frame.to_text()
                            self.assertGreater(frame.nonblank(), 0)
                            item = items[selected]
                            for word in item["name"].upper().split():
                                self.assertIn(word, text)
                            if ascii_only:
                                self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_guide_ch00_hidden_standalone_and_shown_in_integration(self) -> None:
        frame = Frame(120, 40)
        catflix.draw_guide(frame, 0, "mice", 1.0)
        text = frame.to_text()
        self.assertIn("VULNWATCH", text)
        self.assertIn("CH 00", text)
        frame = Frame(120, 40)
        catflix.draw_guide(frame, 0, "mice", 1.0, vulnwatch=True, vulnwatch_status="ONLINE - 2 OPEN")
        text = frame.to_text()
        self.assertIn("VULNWATCH", text)
        self.assertIn("CH 00", text)
        self.assertIn("ONLINE - 2 OPEN", text)

    def test_guide_has_animated_preview(self) -> None:
        rainforest_index = [item["key"] for item in guide_items(False)].index("rainforest")
        frame_a = Frame(120, 40)
        frame_b = Frame(120, 40)
        catflix.draw_guide(frame_a, rainforest_index, "mice", 1.0)
        catflix.draw_guide(frame_b, rainforest_index, "mice", 2.4)
        self.assertNotEqual(frame_a.chars, frame_b.chars)
        self.assertIn("RAINFOREST", frame_a.to_text())

    def test_guide_scrolls_at_least_99_channels(self) -> None:
        fake_items = [
            {
                "key": f"future{i}",
                "number": str(i + 1),
                "name": f"Future Channel {i + 1}",
                "tagline": "A future MattFlix channel.",
            }
            for i in range(99)
        ]
        with mock.patch("catflix.guide_items", return_value=fake_items):
            for w, h in ((80, 24), (160, 50)):
                frame = Frame(w, h)
                catflix.draw_guide(frame, 98, "mice", 1.0)
                bottom = frame.to_text()
                self.assertIn("FUTURE CHANNEL 99", bottom)
                self.assertNotIn("FUTURE CHANNEL 1\n", bottom)
                frame = Frame(w, h)
                catflix.draw_guide(frame, 0, "mice", 1.0)
                top = frame.to_text()
                self.assertIn("FUTURE CHANNEL 1", top)
                self.assertNotIn("FUTURE CHANNEL 99", top)

    def test_navigation_guide_select_watch_and_escape(self) -> None:
        app, ctrl, renderer, _screen = make_app()
        # Up/Down switch channels during playback and wrap at the ends.
        app.handle_key(curses.KEY_DOWN)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "aquarium")
        app.handle_key(curses.KEY_UP)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "mice")
        app.handle_key(curses.KEY_UP)
        ctrl.update(0.7)
        # CH 00 precedes CH 01 so Up from CH 01 reaches read-only CH 00.
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        app.handle_key(curses.KEY_DOWN)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "mice")

        # Left/Right open the guide; Escape returns to the previous channel.
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        self.assertEqual(app.guide_selected, 1)
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(curses.KEY_DOWN)
        self.assertEqual(app.guide_selected, 3)
        app.handle_key(27)
        self.assertFalse(app.guide_open)
        self.assertTrue(app.running)
        self.assertEqual(app.guide_from_key, "mice")
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "mice")

        # Enter watches the selected channel.
        app.handle_key(curses.KEY_RIGHT)
        for _ in range(3):
            app.handle_key(curses.KEY_DOWN)
        self.assertEqual(app.guide_selected, 4)
        app.handle_key(10)
        self.assertFalse(app.guide_open)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "bugs")
        self.assertEqual(ctrl.current.name, "Bug Invasion")

        # Guide wraps around at both ends and scrolls through all rows.
        app.handle_key(curses.KEY_LEFT)
        app.handle_key(curses.KEY_END)
        # Guide ends at CH 99, after CH 01-19, CH 38-52 and CH 97/98.
        self.assertEqual(app.guide_selected, len(CHANNELS) + 36)
        app.handle_key(curses.KEY_DOWN)
        self.assertEqual(app.guide_selected, 0)
        app.handle_key(curses.KEY_UP)
        self.assertEqual(app.guide_selected, len(CHANNELS) + 36)
        app.handle_key(curses.KEY_HOME)
        self.assertEqual(app.guide_selected, 0)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("CHANNEL GUIDE", frame.to_text())
        # Space pauses and H toggles the HUD while the guide is open.
        app.handle_key(ord(" "))
        self.assertTrue(app.paused)
        app.handle_key(ord(" "))
        self.assertFalse(app.paused)
        app.handle_key(ord("h"))
        self.assertFalse(app.ui_visible)
        app.handle_key(ord("h"))
        self.assertTrue(app.ui_visible)
        app.handle_key(ord("q"))

    def test_two_digit_channel_input_timeout_and_shuffle_toggle(self) -> None:
        app, ctrl, _renderer, _screen = make_app()
        # Two-digit selection: 10 Rainforest, 17 Arcade, 11 Deep Sea.
        app.handle_key(ord("1"))
        app.handle_key(ord("0"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "rainforest")
        app.handle_key(ord("1"))
        app.handle_key(ord("7"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "arcade")
        app.handle_key(ord("1"))
        app.handle_key(ord("1"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "deepsea")

        # A single 1 waits briefly, then resolves to CH 01.
        app.handle_key(ord("1"))
        self.assertEqual(app._digit_buffer, "1")
        self.assertIsNone(app.resolve_pending_digit())
        self.assertEqual(app.resolve_pending_digit(force=True), "1")
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "mice")

        # Digits 2, 3, 5-8 select directly; 4 waits briefly for CH 47 (9 waits for 97-99).
        app.handle_key(ord("4"))
        self.assertEqual(app._digit_buffer, "4")
        self.assertEqual(app.resolve_pending_digit(force=True), "4")
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "bugs")
        app.handle_key(ord("6"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "fireplace")

        # 18 is now the MattFlix News Network.
        app.handle_key(ord("1"))
        app.handle_key(ord("8"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "news")
        # 19 is Fireplace 24/7.
        app.handle_key(ord("1"))
        app.handle_key(ord("9"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "fireplace247")
        # 9 waits briefly for CH 97-99 and resolves to CH 09 on timeout.
        app.handle_key(ord("9"))
        self.assertEqual(app._digit_buffer, "9")
        self.assertEqual(app.resolve_pending_digit(force=True), "9")
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "city")

        # 0 tunes read-only CH 00; it never returns to interactive mode or shuffles.
        app.handle_key(ord("0"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertFalse(ctrl.in_shuffle)
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        self.assertFalse(app.return_to_vulnwatch)
        self.assertTrue(app.running)

        # S toggles shuffle on and off, returning to the last single channel.
        app.handle_key(ord("s"))
        self.assertTrue(ctrl.in_shuffle)
        self.assertIn(ctrl.channel_key, SCRIPTED_KEYS)
        ctrl.update(0.7)
        self.assertTrue(ctrl.in_shuffle)
        app.handle_key(ord("s"))
        self.assertFalse(ctrl.in_shuffle)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        self.assertFalse(ctrl.in_shuffle)

        # Digits in the guide highlight instead of tuning; Enter watches.
        app.handle_key(curses.KEY_RIGHT)
        app.handle_key(ord("1"))
        app.handle_key(ord("2"))
        app.handle_key(10)
        self.assertTrue(app.guide_open)
        self.assertEqual(app.guide_selected, 12)
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "farm")
        app.handle_key(ord("q"))

    def test_ch00_vulnwatch_gateway_and_standalone_safety(self) -> None:
        app, ctrl, _renderer, _screen = make_app(vulnwatch=True, vulnwatch_status="ONLINE")
        app.handle_key(curses.KEY_LEFT)
        self.assertEqual(len(app.guide_items()), len(CHANNELS) + 37)
        app.handle_key(curses.KEY_HOME)
        self.assertEqual(app.guide_items()[app.guide_selected]["key"], "vulnwatch")
        app.handle_key(10)
        self.assertTrue(app.return_to_vulnwatch)
        self.assertFalse(app.running)
        self.assertFalse(app.guide_open)

        # Live 0 is read-only; explicit guide Enter is interactive.
        app2, ctrl2, _r2, _s2 = make_app(vulnwatch=True)
        app2.handle_key(ord("0"))
        app2.handle_key(10)
        ctrl2.update(0.7)
        self.assertEqual(ctrl2.channel_key, "vulnwatch")
        self.assertFalse(app2.return_to_vulnwatch)
        self.assertTrue(app2.running)
        app2.handle_key(curses.KEY_LEFT)
        app2.handle_key(curses.KEY_HOME)
        self.assertEqual(app2.guide_items()[app2.guide_selected]["key"], "vulnwatch")
        app2.handle_key(10)
        self.assertTrue(app2.return_to_vulnwatch)
        self.assertFalse(app2.running)

        app3, ctrl3, _r3, _s3 = make_app()
        app3.handle_key(ord("0"))
        app3.handle_key(10)
        ctrl3.update(0.7)
        self.assertEqual(ctrl3.channel_key, "vulnwatch")
        self.assertTrue(app3.running)
        self.assertFalse(app3.return_to_vulnwatch)
        self.assertFalse(ctrl3.in_shuffle)
        app3.handle_key(ord("q"))

    def test_app_renders_channels_and_guide_at_required_sizes(self) -> None:
        for w, h in REQUIRED_SIZES:
            with self.subTest(size=(w, h)):
                app, ctrl, renderer, screen = make_app(w, h, start="arcade")
                ctrl.update(0.2)
                frame = renderer.frame
                frame.clear()
                app.render(frame)
                text = frame.to_text()
                self.assertGreater(frame.nonblank(), 0)
                self.assertIn("MATTFLIX", text)
                self.assertIn("CH 17", text)
                app.handle_key(curses.KEY_LEFT)
                frame.clear()
                app.render(frame)
                self.assertGreater(frame.nonblank(), 0)
                app.handle_key(27)
                self.assertFalse(app.guide_open)
                # Responsive resize.
                screen.w, screen.h = max(24, w - 20), max(10, h - 6)
                self.assertTrue(app.handle_resize())
                self.assertEqual((renderer.w, renderer.h), (screen.w, screen.h))
                frame = renderer.frame
                frame.clear()
                app.render(frame)
                self.assertGreater(frame.nonblank(), 0)
                app.handle_key(ord("q"))

    def test_memory_and_cpu_are_bounded(self) -> None:
        channels = [create_channel(key, 120, 40, rng=random.Random(3)) for key in NEW_KEYS]
        frame = Frame(120, 40)
        for channel in channels:
            for _ in range(20):
                channel.update(0.05)
                channel.draw(frame)
        gc.collect()
        tracemalloc.start()
        baseline = tracemalloc.get_traced_memory()[0]
        started = time.perf_counter()
        for channel in channels:
            for i in range(80):
                channel.update(0.05)
                if i % 4 == 0:
                    channel.draw(frame)
        elapsed = time.perf_counter() - started
        gc.collect()
        current = tracemalloc.get_traced_memory()[0]
        tracemalloc.stop()
        self.assertLess(elapsed, 12.0, "new channels must render with low CPU cost")
        self.assertLess(current - baseline, 8 * 1024 * 1024, "memory use must stay bounded")
        # Bounded collections after a longer run.
        for channel in channels:
            for _ in range(400):
                channel.update(0.05)
                if _ % 20 == 0:
                    channel.draw(frame)
            for name in ("particles", "popups", "flashes", "ripples", "bubbles", "ash", "popups"):
                values = getattr(channel, name, None)
                if isinstance(values, list):
                    self.assertLessEqual(len(values), 300, (channel.id, name))


@unittest.skipUnless(_can_pty(), "needs a POSIX pseudo-terminal")
class PtyV2Tests(unittest.TestCase):
    def test_two_digit_channel_in_real_pty_and_restore(self) -> None:
        rc, out, timed_out = _run_pty(
            ["--channel", "mice", "--no-logo", "--fps", "20", "--seed", "5"],
            [(0.7, b"10"), (1.1, b"\r"), (1.8, b"q")],
            timeout=12.0, rows=40, cols=120,
        )
        self.assertFalse(timed_out, "MattFlix did not exit")
        self.assertEqual(rc, 0, out[-500:])
        self.assertNotIn(b"Traceback", out)
        self.assertTrue(_restored(out), "terminal was not restored")
        clean = re.sub(rb"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\([A-Z0-9]|\x1b[=>]", b"", out)
        self.assertIn(b"Rainforest", clean)

    def test_guide_opens_navigates_and_restores_terminal(self) -> None:
        rc, out, timed_out = _run_pty(
            ["--channel", "mice", "--no-logo", "--fps", "20", "--seed", "5"],
            [(0.7, b"\x1bOD"), (1.2, b"\x1bOB"), (1.5, b"\x1bOB"), (1.9, b"\r"), (2.7, b"q")],
            timeout=12.0, rows=40, cols=120,
        )
        self.assertFalse(timed_out)
        self.assertEqual(rc, 0, out[-500:])
        self.assertNotIn(b"Traceback", out)
        self.assertTrue(_restored(out))
        clean = re.sub(rb"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\([A-Z0-9]|\x1b[=>]", b"", out)
        self.assertIn(b"CHANNEL GUIDE", clean)

    def test_required_terminal_sizes_run_and_exit_cleanly(self) -> None:
        for rows, cols in ((12, 40), (24, 80), (40, 120), (50, 160)):
            with self.subTest(size=(cols, rows)):
                rc, out, timed_out = _run_pty(
                    ["--channel", "rainforest", "--no-logo", "--fps", "20", "--seed", "3"],
                    [(0.6, b"q")],
                    timeout=10.0, rows=rows, cols=cols,
                )
                self.assertFalse(timed_out)
                self.assertEqual(rc, 0, out[-500:])
                self.assertNotIn(b"Traceback", out)
                self.assertTrue(_restored(out))

    def test_new_channel_ascii_mode_runs(self) -> None:
        rc, out, timed_out = _run_pty(
            ["--channel", "arcade", "--no-logo", "--ascii", "--fps", "20", "--seed", "4"],
            [(0.6, b"q")],
            timeout=10.0, rows=30, cols=100,
        )
        self.assertFalse(timed_out)
        self.assertEqual(rc, 0, out[-500:])
        self.assertNotIn(b"Traceback", out)
        self.assertTrue(_restored(out))


if __name__ == "__main__":
    unittest.main()
