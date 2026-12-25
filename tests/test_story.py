"""Tests for the shared storytelling engine prep (synthetic fixtures only)."""

from __future__ import annotations

import unittest

import story
from engine import Frame

EPISODES = (
    story.StoryEpisode(
        id="demo-episode",
        title="The Example Story",
        category="demo",
        summary="A synthetic story for engine tests.",
        source_note="SYNTHETIC TEST FIXTURE",
        era="DEMO ERA",
        scenes=(
            story.StoryScene(
                id="scene-1",
                title="The Beginning",
                backdrop="stable",
                actors=(
                    story.Actor("narrator", "Narrator", "narrator", 0.2, style=1),
                    story.Actor("friend", "Friend", "friend", 0.8, style=2),
                ),
                lines=(
                    story.DialogueLine("narrator", "This is a synthetic narration line for testing.", kind="narration",
                                       reference="Demo 1:1", source="Synthetic"),
                    story.DialogueLine("friend", "Hello there, this is a spoken test line.", kind="dialogue",
                                       speaker_label="Friend", gesture="wave"),
                ),
            ),
            story.StoryScene(
                id="scene-2",
                title="The Next Place",
                backdrop="athens_court",
                actors=(story.Actor("friend", "Friend", "friend", 0.5, style=2),),
                lines=(story.DialogueLine("friend", "A second scene appears after the first.", kind="quote",
                                          reference="Demo 2:1", source="Synthetic"),),
            ),
        ),
    ),
)


class StoryEngineTests(unittest.TestCase):
    def test_text_helpers_and_pagination(self) -> None:
        self.assertEqual(story.wrap_text("one two three", 7), ["one two", "three"])
        pages = story.split_pages("alpha beta gamma delta epsilon", 16)
        self.assertGreater(len(pages), 1)
        self.assertTrue(all(len(page) <= 16 for page in pages))
        self.assertGreaterEqual(story.reading_seconds("one two three", 150), 1.2)
        beats = story.build_beats(EPISODES, max_chars_per_page=24)
        self.assertGreater(len(beats), 3)
        self.assertEqual(beats[0].line.kind, "narration")

    def test_dialogue_engine_advance_pause_and_navigation(self) -> None:
        engine = story.DialogueEngine(EPISODES, reading_wpm=150)
        self.assertEqual(engine.current_beat.scene_id, "scene-1")
        self.assertFalse(engine.update(0.0))
        engine.update(0.1)
        self.assertGreater(engine.revealed_chars, 0)
        self.assertEqual(engine.typing_complete, False)
        engine.update(engine.beat_seconds + 0.05)
        self.assertEqual(engine.current_beat.scene_id, "scene-1")
        self.assertEqual(engine.index, 1)
        engine.toggle_pause()
        frozen = engine.index
        self.assertFalse(engine.update(10.0))
        self.assertEqual(engine.index, frozen)
        engine.toggle_pause()
        engine.next_beat()
        self.assertEqual(engine.index, 2)
        engine.previous_beat()
        self.assertLess(engine.index, 2)
        engine.restart_episode()
        self.assertEqual(engine.index, 0)
        self.assertEqual(engine.elapsed, 0.0)

    def test_bubble_layout_render_and_ascii_sizes(self) -> None:
        line = EPISODES[0].scenes[0].lines[1]
        placement = story.layout_bubble(
            "A readable speech bubble with enough words to wrap in a small frame.",
            line=line, anchor=(20, 10), bounds=(0, 0, 80, 30),
        )
        self.assertIsNotNone(placement.rect)
        for w, h in ((80, 30), (120, 40)):
            frame = Frame(w, h, ascii_only=True)
            story.render_bubble(frame, placement)
            self.assertGreater(frame.nonblank(), 0)
            self.assertIn("FRIEND", frame.to_text())
            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_backdrops_are_ascii_safe(self) -> None:
        for backdrop in ("stable", "cave", "athens_court", "bethlehem_night", "galilee_hillside", "outside_sun"):
            frame = Frame(80, 30, ascii_only=True)
            story.draw_backdrop(frame, backdrop, (0, 0, 80, 30), 1.5, ascii_only=True)
            self.assertGreater(frame.nonblank(), 0, backdrop)
            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars), backdrop)

    def test_story_channel_and_preview(self) -> None:
        class DemoChannel(story.StoryChannel):
            channel_key = "demo"
            channel_title = "Demo Stories"
            episodes = EPISODES
            source_badge = "DEMO"

        for w, h in ((80, 30), (120, 40)):
            ch = DemoChannel(w, h, ascii_only=True)
            for dt in (0.0, 1.0, 12.0, 40.0):
                ch.time += dt
                if dt:
                    ch.update(dt)
                frame = Frame(w, h, ascii_only=True)
                ch.draw(frame)
                self.assertGreater(frame.nonblank(), 0)
                self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
        for key, name in (("bible", "BIBLE STORIES TV"), ("classics", "THE CLASSICS")):
            for w, h in ((80, 30), (30, 8)):
                frame = Frame(w, h, ascii_only=True)
                story.draw_story_preview(frame, key, 0, 0, w, h, 1.0, ascii_only=True,
                                         episodes=EPISODES, title=name)
                self.assertGreater(frame.nonblank(), 0)
                self.assertIn(name, frame.to_text())
                self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
        self.assertIn("BIRTH OF JESUS", story.scene_label("bible"))
        self.assertIn("ALLEGORY OF THE CAVE", story.scene_label("classics"))


if __name__ == "__main__":
    unittest.main()
