"""V2.4 regression tests for CH 25 Bible Stories TV and CH 26 The Classics."""

from __future__ import annotations

import curses
import os
import unittest
from unittest import mock

import catflix
import story
from channels import (
    CHANNELS,
    SCRIPTED_KEYS,
    create_channel,
    guide_items,
    manual_channel_keys,
    normalize_channel,
)
from channels import bible_stories, classics
from engine import Frame, HeadlessRenderer
from tests.test_cli import FakeScreen


def make_app(start: str = "mice"):
    screen = FakeScreen(120, 40)
    renderer = HeadlessRenderer(120, 40)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2,
    )
    return app, app.controller, renderer, screen


class StoryRegistryTests(unittest.TestCase):
    def test_channels_registered_with_numbers_aliases_and_guide_order(self) -> None:
        for alias in ("25", "ch25", "bible", "bible stories", "bible stories tv", "scripture"):
            self.assertEqual(normalize_channel(alias), "bible")
        for alias in ("26", "ch26", "classics", "the classics", "plato", "pilgrim"):
            self.assertEqual(normalize_channel(alias), "classics")
        keys = [item["key"] for item in guide_items(False)]
        self.assertLess(keys.index("fireplace247"), keys.index("bible"))
        self.assertEqual(keys[keys.index("bible") + 1], "classics")
        self.assertLess(keys.index("classics"), keys.index("dailybrief"))
        self.assertNotIn("bible", SCRIPTED_KEYS)
        self.assertNotIn("classics", SCRIPTED_KEYS)
        manual = manual_channel_keys()
        self.assertIn("bible", manual)
        self.assertIn("classics", manual)
        self.assertNotIn("shuffle", manual)
        self.assertIn("vulnwatch", manual)
        self.assertEqual([c["key"] for c in CHANNELS][-1], "news")

    def test_channel_objects_and_episode_titles(self) -> None:
        bible = create_channel("bible", 80, 30, ascii_only=True)
        klass = create_channel("classics", 80, 30, ascii_only=True)
        self.assertEqual((bible.id, bible.number, bible.name), ("bible", 25, "Bible Stories TV"))
        self.assertEqual((klass.id, klass.number, klass.name), ("classics", 26, "The Classics"))
        self.assertEqual(
            [ep.title for ep in bible.episodes],
            ["The Birth of Jesus", "David and Goliath", "The Sermon on the Mount"],
        )
        self.assertEqual(
            [ep.title for ep in klass.episodes],
            [
                "Plato's Allegory of the Cave",
                "The Trial of Socrates",
                "Plato's Sophist",
                "Augustine's City of God",
                "The Pilgrim's Progress",
            ],
        )


class StoryContentTests(unittest.TestCase):
    def test_episodes_are_deep_and_ascii_safe(self) -> None:
        for mod in (bible_stories, classics):
            for ep in mod.EPISODES:
                self.assertGreaterEqual(len(ep.scenes), 6, ep.id)
                self.assertGreaterEqual(sum(len(s.lines) for s in ep.scenes), 30, ep.id)
                texts = [ep.title, ep.summary, ep.source_note, ep.category, ep.era]
                for scene in ep.scenes:
                    self.assertTrue(scene.backdrop)
                    texts.append(scene.title)
                    texts.append(scene.id)
                    for actor in scene.actors:
                        texts.append(actor.name)
                    for line in scene.lines:
                        texts.extend([line.text, line.reference, line.source, line.speaker_label])
                for text in texts:
                    self.assertTrue(all(ord(ch) < 128 for ch in text), repr(text))

    def test_quotation_provenance_is_explicit_and_distinct_from_narration(self) -> None:
        for mod, marker in ((bible_stories, "King James Version"), (classics, "Public-domain")):
            self.assertIn(marker, mod.create(80, 30).source_note)
            for ep in mod.EPISODES:
                for scene in ep.scenes:
                    for line in scene.lines:
                        self.assertIn(line.kind, ("narration", "dialogue", "scripture", "quote"), line.text)
                        if line.kind == "scripture":
                            self.assertEqual(line.source, "KJV")
                            self.assertTrue(line.reference)
                            self.assertIn("SCRIPTURE", story.bubble_source(line))
                            self.assertIn("KJV", story.bubble_source(line))
                            self.assertIn(line.reference, story.bubble_source(line))
                        elif line.kind == "quote":
                            self.assertTrue(line.source)
                            self.assertTrue(line.reference)
                            self.assertTrue(line.translation)
                            self.assertIn("public domain", line.source.lower())
                            self.assertIn("QUOTE", story.bubble_source(line))
                            self.assertIn(line.reference, story.bubble_source(line))
                        elif line.kind == "narration":
                            self.assertIn("NOT A DIRECT QUOTE", story.bubble_source(line))
                        else:
                            self.assertTrue(line.speaker)


class StoryEngineFeatureTests(unittest.TestCase):
    def test_speaker_bubbles_typewriter_speed_pause_replay_advance(self) -> None:
        self.assertNotEqual(story.speaker_style("mary"), story.speaker_style("goliath"))
        self.assertEqual(story.bubble_border_style("narration"), story.NAVY_GOLD)
        self.assertNotEqual(story.bubble_border_style("dialogue", "mary"),
                            story.bubble_border_style("dialogue", "jesus"))
        with mock.patch.dict(os.environ, {"CATFLIX_STORY_WPM": "210"}, clear=False):
            ch = create_channel("bible", 80, 30, ascii_only=True)
            self.assertEqual(ch.engine.reading_wpm, 210.0)
        ch = create_channel("bible", 80, 30, ascii_only=True)
        self.assertTrue(ch.handle_key(ord("]")))
        self.assertGreater(ch.engine.reading_wpm, story.DEFAULT_READING_WPM)
        self.assertTrue(ch.handle_key(ord("[")))
        start_index = ch.engine.index
        self.assertTrue(ch.handle_key(ord(" ")))
        self.assertTrue(ch.engine.paused)
        frame = Frame(80, 30, True)
        ch.update(1.0)
        ch.draw(frame)
        self.assertIn("PAUSED", frame.to_text())
        self.assertTrue(ch.handle_key(ord("n")))
        self.assertEqual(ch.engine.index, start_index + 1)
        self.assertFalse(ch.engine.paused)
        self.assertTrue(ch.handle_key(ord("b")))
        self.assertEqual(ch.engine.index, start_index)
        self.assertTrue(ch.handle_key(ord("r")))
        self.assertEqual(ch.engine.index, 0)
        self.assertTrue(ch.handle_key(ord(" ")))
        self.assertTrue(ch.engine.paused)
        self.assertTrue(ch.handle_key(ord(" ")))
        self.assertFalse(ch.engine.paused)

    def test_character_motion_and_cinematic_scene_transition(self) -> None:
        actor = story.Actor("walker", "Walker", "pilgrim", 0.1, x_to=0.8, motion="walk")
        xs = {story._actor_x(0, 60, actor, 8, t) for t in (0.0, 1.0, 2.0, 4.0)}
        self.assertGreater(len(xs), 1)
        ch = create_channel("classics", 80, 30, ascii_only=True)
        ch.update(0.1)
        self.assertEqual(ch._transition_elapsed, 1.0)
        ch.engine.next_beat()
        ch._sync_beat(force_transition=True)
        # Advance to the next scene explicitly through the engine queue.
        while ch.engine.current_beat is not None and ch.engine.current_beat.scene_index == 0:
            if not ch.engine.next_beat():
                break
        ch._sync_beat(force_transition=True)
        if ch.engine.current_beat is not None and ch.engine.current_beat.scene_index > 0:
            self.assertEqual(ch._transition_elapsed, 0.0)

    def test_ascii_rendering_compact_resize_and_animation(self) -> None:
        for key in ("bible", "classics"):
            ch = create_channel(key, 80, 30, ascii_only=True)
            frames = []
            for t in (0.2, 1.1, 3.4):
                ch.update(0.8)
                frame = Frame(80, 30, True)
                ch.draw(frame)
                text = frame.to_text()
                self.assertTrue(all(ord(c) < 128 for c in frame.chars))
                self.assertGreater(frame.nonblank(), 100)
                frames.append(text)
            self.assertGreater(len(set(frames)), 1)
            for w, h in ((40, 12), (20, 6), (12, 4)):
                ch.resize(w, h)
                frame = Frame(w, h, True)
                ch.update(0.4)
                ch.draw(frame)
                self.assertEqual(len(frame.chars), w * h)
                self.assertTrue(all(ord(c) < 128 for c in frame.chars))

    def test_previews_and_guide_schedules(self) -> None:
        for key, label in (("bible", "BIBLE"), ("classics", "CLAS")):
            a = Frame(80, 30)
            catflix._draw_preview(a, key, 2, 2, 1.0)
            b = Frame(80, 30)
            catflix._draw_preview(b, key, 2, 2, 2.3)
            self.assertGreater(a.nonblank(), 2)
            self.assertNotEqual(a.to_text(), b.to_text())
            p1 = Frame(60, 20, True)
            p2 = Frame(60, 20, True)
            story.draw_story_preview(p1, key, 0, 0, 60, 20, 1.0, ascii_only=True,
                                     episodes=(bible_stories if key == "bible" else classics).EPISODES)
            story.draw_story_preview(p2, key, 0, 0, 60, 20, 2.7, ascii_only=True,
                                     episodes=(bible_stories if key == "bible" else classics).EPISODES)
            self.assertGreater(p1.nonblank(), 20)
            self.assertNotEqual(p1.to_text(), p2.to_text())
            items = guide_items(False)
            idx = [i["key"] for i in items].index(key)
            g = Frame(120, 40)
            catflix.draw_guide(g, idx, "mice", 1.0, ascii_only=True, now=1700000000.0)
            text = g.to_text()
            self.assertIn(label, text)
            self.assertIn("Estimated schedule", text)
            self.assertGreater(g.nonblank(), 200)


class StoryTuningTests(unittest.TestCase):
    def test_numeric_and_guide_tuning_25_26_and_pending_2(self) -> None:
        app, ctrl, _r, _s = make_app("mice")
        app.handle_key(ord("2"))
        self.assertEqual(app.resolve_pending_digit(force=True), "2")
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "aquarium")

        app.handle_key(ord("2"))
        app.handle_key(ord("5"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "bible")
        self.assertEqual(ctrl.current.name, "Bible Stories TV")
        self.assertIn("Bible Stories TV", app.toast_text)
        frame = Frame(120, 40, True)
        app.render(frame)
        self.assertIn("BIBLE STORIES TV", frame.to_text())

        app.handle_key(ord("2"))
        app.handle_key(ord("6"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "classics")
        self.assertEqual(ctrl.current.name, "The Classics")

        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        app.handle_key(ord("2"))
        app.handle_key(ord("5"))
        app.handle_key(10)
        items = app.guide_items()
        self.assertEqual(items[app.guide_selected]["key"], "bible")
        self.assertEqual(ctrl.channel_key, "classics")  # no tuning until Enter
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "bible")
        app.handle_key(ord("q"))

    def test_manual_navigation_includes_story_channels_after_19(self) -> None:
        app, ctrl, _r, _s = make_app("fireplace247")
        app.handle_key(curses.KEY_DOWN)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "bible")
        app.handle_key(curses.KEY_DOWN)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "classics")
        app.handle_key(ord("q"))

    def test_disabling_story_channels_skips_them(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_DISABLED_CHANNELS": "25,26"}, clear=False):
            app, ctrl, _r, _s = make_app("fireplace247")
            self.assertNotIn("bible", app._manual_navigation_items())
            app.handle_key(curses.KEY_DOWN)
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, "rainy_night")
            app.handle_key(ord("q"))


if __name__ == "__main__":
    unittest.main()
