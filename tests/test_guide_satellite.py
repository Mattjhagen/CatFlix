"""Tests for the classic satellite-receiver program guide."""

from __future__ import annotations

import curses
import os
import re
import sys
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import schedule
from channels import CHANNELS, SHUFFLE_INFO, VULNWATCH_INFO, channel_info, guide_items
from engine import (
    Frame,
    HeadlessRenderer,
    GUIDE,
    GUIDE_CYAN,
    GUIDE_DIM,
    GUIDE_GOLD,
    GUIDE_RED,
    SELECT_BAR,
)
from tests.test_battery import _snap
from tests.test_cli import FakeScreen

FIXED_NOW = 1766580000.0  # deterministic local date/time for layout text
GUIDE_STYLES = {GUIDE, GUIDE_CYAN, GUIDE_DIM, GUIDE_GOLD, GUIDE_RED, SELECT_BAR}


def make_app(w: int = 80, h: int = 30, start: str = "mice", **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, **kwargs,
    )
    return app, app.controller, renderer, screen


class FakeActualProvider(schedule.ScheduleProvider):
    def programs_for(self, items, slot_starts, now_ts):
        result = {}
        for item in items:
            if item["key"] == "fireplace":
                result["fireplace"] = [
                    schedule.Program(
                        channel_key="fireplace",
                        title="Yule Log Special",
                        description="A real scheduled Yule Log Special for the test.",
                        duration_minutes=60,
                        actual=True,
                        status="SPECIAL",
                        source="studio-test",
                    ),
                    {  # Dict form is accepted for future feed/AI adapters.
                        "title": "Midnight Fireplace",
                        "description": "Second actual schedule entry.",
                        "duration_minutes": 30,
                        "actual": True,
                        "status": "NEW",
                        "source": "studio-test",
                    },
                ]
        return result


class ScheduleModelTests(unittest.TestCase):
    def test_half_hour_boundaries_headers_and_durations(self) -> None:
        base = schedule.slot_start(FIXED_NOW)
        self.assertEqual(time.localtime(base).tm_min in (0, 30), True)
        self.assertEqual(time.localtime(base).tm_sec, 0)
        self.assertLessEqual(base, FIXED_NOW)
        self.assertLess(FIXED_NOW - base, schedule.SLOT_SECONDS)
        slots = schedule.half_hour_slots(FIXED_NOW, 4)
        self.assertEqual(len(slots), 4)
        for first, second in zip(slots, slots[1:]):
            self.assertAlmostEqual(second - first, 1800.0, places=3)
        for slot in slots:
            label = schedule.format_slot_time(slot)
            self.assertRegex(label, r"^(1[0-2]|[1-9]):(00|30) (AM|PM)$")

    def test_station_ids_are_abbreviated_and_data_driven(self) -> None:
        self.assertEqual(schedule.station_id(channel_info("mice")), "MICE")
        self.assertEqual(schedule.station_id(channel_info("fireplace")), "FIRE")
        self.assertEqual(schedule.station_id(channel_info("news")), "NEWS")
        self.assertEqual(schedule.station_id(VULNWATCH_INFO), "VULN")
        self.assertEqual(schedule.station_id(SHUFFLE_INFO), "SHUF")
        self.assertEqual(schedule.station_id({"key": "future", "name": "Future Channel"}), "FUTU")
        self.assertEqual(schedule.station_id({"key": "x", "name": "X", "station": "CUSTOMID"}), "CUSTO")
        for item in CHANNELS:
            station = schedule.station_id(item)
            self.assertLessEqual(len(station), 5)
            self.assertTrue(station.isalnum())

    def test_placeholder_schedule_is_deterministic_and_clearly_marked(self) -> None:
        slots = schedule.half_hour_slots(FIXED_NOW, 3)
        for item in guide_items(False):
            first = schedule.placeholder_program(item, slots[0], FIXED_NOW, 0)
            again = schedule.placeholder_program(item, slots[0], FIXED_NOW, 0)
            self.assertEqual(first, again)
            self.assertFalse(first.actual)
            self.assertEqual(first.source, "placeholder")
            self.assertEqual(first.marker, "~")
            self.assertEqual(first.kind_label, "PLACEHOLDER PROGRAMMING")
            self.assertEqual(first.duration_minutes, 30)
            self.assertTrue(first.title)
            self.assertTrue(first.description)
            self.assertIn("Placeholder", first.description)
            self.assertNotIn("\x1b", first.title + first.description)
        mouse_only = [i for i in guide_items(False) if i["key"] == "mice"][0]
        rows = [schedule.placeholder_program(mouse_only, slot, FIXED_NOW, idx) for idx, slot in enumerate(slots)]
        self.assertGreaterEqual(len({p.title for p in rows}), 2)
        self.assertIn("NOW", schedule.program_status_text(rows[0], 0))
        self.assertIn("UPCOMING", schedule.program_status_text(rows[1], 1))

    def test_provider_actual_entries_coexist_with_placeholder_fallback(self) -> None:
        items = guide_items(False)
        built = schedule.build_guide_schedule(items, 4, FIXED_NOW, provider=FakeActualProvider())
        self.assertEqual(len(built["slots"]), 4)
        fireplace = built["programs"]["fireplace"]
        self.assertEqual(len(fireplace), 4)
        self.assertTrue(fireplace[0].actual)
        self.assertEqual(fireplace[0].title, "Yule Log Special")
        self.assertEqual(fireplace[0].duration_minutes, 60)
        self.assertEqual(fireplace[0].status, "SPECIAL")
        self.assertEqual(fireplace[0].marker, "*")
        self.assertEqual(fireplace[0].kind_label, "ACTUAL SCHEDULE")
        self.assertTrue(fireplace[1].actual)
        self.assertEqual(fireplace[1].title, "Midnight Fireplace")
        # Slots the provider did not supply remain clearly marked placeholders.
        self.assertFalse(fireplace[2].actual)
        self.assertEqual(fireplace[2].marker, "~")
        # Other channels are placeholder programming.
        self.assertFalse(built["programs"]["mice"][0].actual)
        self.assertEqual(schedule.current_program(channel_info("fireplace"), FIXED_NOW, provider=FakeActualProvider()).title, "Yule Log Special")

    def test_failing_or_malformed_provider_falls_back_to_placeholder(self) -> None:
        class BrokenProvider:
            def programs_for(self, items, slot_starts, now_ts):
                raise RuntimeError("studio offline")

        class BadValuesProvider:
            def programs_for(self, items, slot_starts, now_ts):
                return {
                    "mice": [None, {"title": ""}, {"title": "\x1b[31mBad\x07"}, {"not": "a program"}],
                }

        built = schedule.build_guide_schedule(guide_items(False), 4, FIXED_NOW, provider=BrokenProvider())
        self.assertFalse(built["programs"]["mice"][0].actual)
        bad = schedule.build_guide_schedule(guide_items(False), 4, FIXED_NOW, provider=BadValuesProvider())
        row = bad["programs"]["mice"]
        self.assertEqual(len(row), 4)
        self.assertFalse(row[0].actual)
        self.assertFalse(row[1].actual)
        self.assertFalse(row[2].actual)
        self.assertNotIn("\x1b", row[2].title)
        self.assertNotIn("\x07", row[2].title)
        self.assertFalse(row[3].actual)


class SatelliteGuideLayoutTests(unittest.TestCase):
    def test_80x30_classic_grid_geometry_header_columns_and_preview(self) -> None:
        frame = Frame(80, 30)
        mouse_index = [i["key"] for i in guide_items(False)].index("mice")
        catflix.draw_guide(
            frame, mouse_index, "mice", 1.0, vulnwatch=False,
            profile_label="ECO 12FPS", now=FIXED_NOW,
            battery_snapshot=_snap(100),
        )
        metrics = catflix._guide_metrics(80, 30, len(guide_items(False)))
        grid = catflix._guide_grid_layout(80)
        self.assertEqual(metrics["list_top"], 14)
        self.assertEqual(metrics["row_h"], 1)
        self.assertGreaterEqual(metrics["visible"], 12)
        self.assertEqual(grid["slot_count"], 4)
        self.assertEqual(len(grid["columns"]), 4)
        self.assertTrue(all(col["width"] >= 16 for col in grid["columns"]))
        text = frame.to_text()
        lines = [frame.row_text(y) for y in range(30)]
        # Gold brand, guide title, battery and local date/time share the header.
        self.assertIn("MATTFLIX", lines[0])
        self.assertIn("CHANNEL GUIDE", lines[0])
        self.assertIn("BAT", lines[0])
        self.assertIn("100%", lines[0])
        self.assertRegex(lines[0], r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
        # Classic remote hints along the bottom.
        self.assertIn("CH", lines[-1])
        self.assertIn("TIME", lines[-1])
        self.assertIn("ENTER WATCH", lines[-1])
        self.assertIn("ESC BACK", lines[-1])
        # Time headings cover current and upcoming half-hour columns.
        header = lines[metrics["list_header_y"]]
        self.assertIn("CHANNEL", header)
        self.assertEqual(header.count(":"), grid["slot_count"])
        self.assertIn("NOW", header)
        for slot in schedule.half_hour_slots(FIXED_NOW, 4):
            label = schedule.format_slot_time(slot)
            self.assertIn(label, header)
        # Channel number + station identifier in the left column.
        selected_line = lines[metrics["list_top"] + mouse_index]
        self.assertIn("01", selected_line)
        self.assertIn("MICE", selected_line)
        self.assertIn("Whisker Watch", selected_line)
        self.assertIn("Estimated schedule", text)
        self.assertNotIn("PLACEHOLDER", text)
        self.assertNotIn("ACTUAL", text)
        # Selected program cell, not a full modern card/row, is golden.
        base = (metrics["list_top"] + mouse_index) * 80
        col0 = grid["columns"][0]
        cell_styles = frame.styles[base + col0["x"]: base + col0["x"] + col0["width"]]
        self.assertTrue(cell_styles)
        self.assertTrue(all(style == SELECT_BAR for style in cell_styles))
        channel_styles = frame.styles[base + grid["channel_x"]: base + grid["channel_x"] + grid["channel_w"]]
        self.assertTrue(all(style == SELECT_BAR for style in channel_styles))
        # Other channels/program cells are not selected.
        other_base = (metrics["list_top"] + mouse_index + 1) * 80
        other_styles = frame.styles[other_base + col0["x"]: other_base + col0["x"] + col0["width"]]
        self.assertNotIn(SELECT_BAR, other_styles)
        # Upper-right preview, upper-left details and clipped preview.
        px, py, pw, ph = metrics["preview"]
        ix, iy, iw, ih = metrics["info"]
        self.assertGreater(px, ix)
        self.assertGreater(pw, 20)
        self.assertGreater(iw, 30)
        self.assertIn("00 VULN", text)
        # Every style outside the preview stays in the guide palette.
        for index, style in enumerate(frame.styles):
            if style in GUIDE_STYLES:
                continue
            yy, xx = divmod(index, 80)
            self.assertTrue(px <= xx < px + pw and py <= yy < py + ph)

    def test_selected_program_info_title_description_duration_status_and_column_nav(self) -> None:
        items = guide_items(False)
        mouse_index = [i["key"] for i in items].index("mice")
        frame_a = Frame(80, 30)
        frame_b = Frame(80, 30)
        catflix.draw_guide(frame_a, mouse_index, "mice", 1.0, profile_label="ECO 12FPS", now=FIXED_NOW, selected_slot=0)
        catflix.draw_guide(frame_b, mouse_index, "mice", 1.0, profile_label="ECO 12FPS", now=FIXED_NOW, selected_slot=1)
        text_a, text_b = frame_a.to_text(), frame_b.to_text()
        slots = schedule.half_hour_slots(FIXED_NOW, 4)
        prog_a = schedule.placeholder_program(items[mouse_index], slots[0], FIXED_NOW, 0)
        prog_b = schedule.placeholder_program(items[mouse_index], slots[1], FIXED_NOW, 1)
        self.assertIn(prog_a.title, text_a)
        self.assertIn("Estimated schedule", text_a)
        self.assertIn("30 min", text_a)
        self.assertIn("NOW", text_a)
        self.assertIn(prog_b.title, text_b)
        self.assertIn("UPCOMING", text_b)
        self.assertNotEqual(text_a, text_b)
        # Selected program cell moves to the second half-hour column.
        grid = catflix._guide_grid_layout(80)
        metrics = catflix._guide_metrics(80, 30, len(items))
        base = (metrics["list_top"] + mouse_index) * 80
        col0 = grid["columns"][0]
        col1 = grid["columns"][1]
        styles_a = frame_a.styles[base + col0["x"]: base + col0["x"] + col0["width"]]
        styles_b = frame_b.styles[base + col1["x"]: base + col1["x"] + col1["width"]]
        self.assertTrue(all(s == SELECT_BAR for s in styles_a))
        self.assertTrue(all(s == SELECT_BAR for s in styles_b))
        nonselected_b = frame_b.styles[base + col0["x"]: base + col0["x"] + col0["width"]]
        self.assertNotIn(SELECT_BAR, nonselected_b)
        # Duration/status from an actual provider is clearly distinguished.
        frame_actual = Frame(80, 30)
        fire_idx = [i["key"] for i in items].index("fireplace")
        catflix.draw_guide(
            frame_actual, fire_idx, "mice", 1.0, now=FIXED_NOW,
            selected_slot=0, schedule_provider=FakeActualProvider(),
        )
        actual_text = frame_actual.to_text()
        self.assertIn("Verified schedule", actual_text)
        self.assertIn("60 min", actual_text)
        self.assertIn("SPECIAL", actual_text)
        self.assertIn("Yule Log Special", actual_text)
        self.assertNotIn("ACTUAL", frame_actual.to_text())

    def test_large_screens_adapt_row_height_and_keep_grid_tight_and_ascii_safe(self) -> None:
        sizes = ((40, 12), (80, 24), (80, 30), (120, 40), (128, 48), (160, 50), (240, 67))
        for w, h in sizes:
            for ascii_only in (False, True):
                with self.subTest(size=(w, h), ascii=ascii_only):
                    frame = Frame(w, h, ascii_only)
                    items = guide_items(True)
                    sel = len(items) - 1
                    catflix.draw_guide(
                        frame, sel, "mice", 1.0, ascii_only=ascii_only,
                        vulnwatch=True, vulnwatch_status="ONLINE - 2 OPEN",
                        profile_label="ECO 12FPS", now=FIXED_NOW,
                        battery_snapshot=_snap(42, charging=True),
                        selected_slot=1,
                    )
                    text = frame.to_text()
                    self.assertEqual(len(frame.chars), w * h)
                    self.assertIn("MATTFLIX", text)
                    for word in items[sel]["name"].upper().split():
                        self.assertIn(word, text)
                    metrics = catflix._guide_metrics(w, h, len(items))
                    grid = catflix._guide_grid_layout(w)
                    self.assertGreaterEqual(grid["slot_count"], 2)
                    self.assertEqual(len(grid["columns"]), grid["slot_count"])
                    self.assertTrue(all(col["width"] >= 10 for col in grid["columns"]))
                    if w >= 80 and h >= 24:
                        self.assertIn("CHG", frame.row_text(0))
                        self.assertIn("42%", frame.row_text(0))
                    if w >= 80:
                        self.assertIn("CHANNEL", text)
                    if h >= 36:
                        self.assertGreaterEqual(metrics["row_h"], 2)
                        self.assertIn("Estimated schedule", text)
                    if ascii_only:
                        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
                    # Selected program cell stays in the golden style.
                    visible = metrics["visible"]
                    row_start = catflix._guide_scroll_window(len(items), visible, sel, None)
                    first_y = metrics["list_top"] + (sel - row_start) * metrics["row_h"]
                    col = grid["columns"][1]
                    base = first_y * w
                    styles = frame.styles[base + col["x"]: base + col["x"] + col["width"]]
                    self.assertEqual(len(styles), col["width"])
                    self.assertIn(SELECT_BAR, styles)
                    self.assertGreaterEqual(styles.count(SELECT_BAR), col["width"] - 2)

    def test_actual_and_placeholder_are_distinguishable_in_grid_and_info(self) -> None:
        items = guide_items(False)
        fire_idx = [i["key"] for i in items].index("fireplace")
        frame = Frame(120, 40)
        catflix.draw_guide(
            frame, fire_idx, "mice", 1.0, now=FIXED_NOW,
            selected_slot=0, schedule_provider=FakeActualProvider(),
        )
        text = frame.to_text()
        self.assertIn("Verified schedule", text)
        self.assertIn("Yule Log Special", text)
        self.assertNotIn("ACTUAL", text)
        self.assertNotIn("PLACEHOLDER", text)
        # The info panel and grid actual cells use gold/cyan, placeholders stay white/dim.
        self.assertIn(GUIDE_GOLD, frame.styles)
        # Provider slot 2 falls back to a placeholder on the same channel.
        frame_slot2 = Frame(120, 40)
        catflix.draw_guide(
            frame_slot2, fire_idx, "mice", 1.0, now=FIXED_NOW,
            selected_slot=2, schedule_provider=FakeActualProvider(),
        )
        self.assertIn("Estimated schedule", frame_slot2.to_text())
        self.assertIn("UPCOMING", frame_slot2.to_text())

    def test_two_hour_program_is_one_duration_scaled_block(self) -> None:
        class MovieProvider:
            def programs_for(self, items, slot_starts, now_ts):
                start = float(slot_starts[0])
                end = start + 2 * 60 * 60
                return {"fireplace": [schedule.Program(
                    channel_key="fireplace", title="A Two Hour Feature",
                    description="One continuous feature.", duration_minutes=120,
                    actual=True, source="test-feed", start_ts=start, end_ts=end,
                ) for _ in slot_starts]}

        items = guide_items(False)
        selected = [i["key"] for i in items].index("fireplace")
        frame = Frame(120, 40)
        catflix.draw_guide(
            frame, selected, "fireplace", 0.5, now=FIXED_NOW,
            schedule_provider=MovieProvider(), selected_slot=0,
        )
        metrics = catflix._guide_metrics(120, 40, len(items))
        row_y = metrics["list_top"] + (selected - catflix._guide_scroll_window(
            len(items), metrics["visible"], selected, None
        )) * metrics["row_h"]
        row = frame.row_text(row_y)
        self.assertEqual(row.count("A Two Hour Feature"), 1)
        expected_start = time.strftime("%I:%M %p", time.localtime(schedule.slot_start(FIXED_NOW))).lstrip("0")
        expected_end = time.strftime("%I:%M %p", time.localtime(schedule.slot_start(FIXED_NOW) + 2 * 60 * 60)).lstrip("0")
        self.assertIn(expected_start, frame.to_text())
        self.assertIn(expected_end, frame.to_text())
        self.assertIn("120 min", frame.to_text())
        self.assertNotIn("ACTUAL", frame.to_text())
        self.assertNotIn("PLACEHOLDER", frame.to_text())

    def test_horizontal_navigation_browses_a_week_of_schedule_data(self) -> None:
        app, _ctrl, renderer, _screen = make_app(80, 30)
        app.open_guide()
        columns = catflix._guide_grid_layout(80)["slot_count"]
        for _ in range(columns - 1):
            app.handle_key(curses.KEY_RIGHT)
        self.assertEqual(app.guide_program_col, columns - 1)
        app.handle_key(curses.KEY_RIGHT)
        self.assertEqual(app.guide_time_offset_slots, 1)
        for _ in range(7 * 48 + 20):
            app.handle_key(curses.KEY_RIGHT)
        self.assertEqual(app.guide_time_offset_slots, 7 * 48)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("CHANNEL", frame.to_text())
        # Scrolling left at the limit remains bounded and works through the
        # same timeline controls used by a remote.
        for _ in range(columns):
            app.handle_key(curses.KEY_LEFT)
        self.assertEqual(app.guide_time_offset_slots, 7 * 48 - 1)

    def test_app_guide_horizontal_time_navigation_and_spotlight_preserved(self) -> None:
        app, ctrl, renderer, _ = make_app(80, 30, start="mice")
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        self.assertEqual(app.guide_program_col, 0)
        slots = catflix._guide_grid_layout(80)["slot_count"]
        app.handle_key(curses.KEY_RIGHT)
        self.assertEqual(app.guide_program_col, 1)
        for _ in range(10):
            app.handle_key(curses.KEY_RIGHT)
        self.assertEqual(app.guide_program_col, slots - 1)
        app.handle_key(curses.KEY_LEFT)
        self.assertEqual(app.guide_program_col, slots - 2)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("UPCOMING", frame.to_text())
        # Up/Down still select channels, Enter watches, Spotlight remains compatible.
        app.handle_key(curses.KEY_DOWN)
        selected_key = app.guide_items()[app.guide_selected]["key"]
        app._handle_spotlight_action(type("Action", (), {"kind": "back"})())
        app._handle_spotlight_action(type("Action", (), {"kind": "next"})())
        self.assertEqual(app.guide_items()[app.guide_selected]["key"], selected_key)
        app._handle_spotlight_action(type("Action", (), {"kind": "pointer_single"})())
        self.assertFalse(app.guide_open)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, selected_key)
        # Reopening starts at the current half-hour column again.
        app.open_guide()
        self.assertEqual(app.guide_program_col, 0)
        app.close_guide()
        # At 40x12 there are only two visible half-hour columns; navigation clamps.
        app40, _ctrl40, _r40, _ = make_app(40, 12, start="mice")
        app40.open_guide()
        for _ in range(6):
            app40.handle_key(curses.KEY_RIGHT)
        self.assertEqual(app40.guide_program_col, catflix._guide_grid_layout(40)["slot_count"] - 1)

    def test_app_scroll_keeps_selected_channel_program_visible(self) -> None:
        app, _ctrl, renderer, _ = make_app(80, 30, start="mice")
        app.open_guide()
        app.handle_key(curses.KEY_END)
        for _ in range(120):
            app._update_guide_scroll(0.05)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        last = app.guide_items()[-1]
        self.assertIn(last["name"].upper(), text)
        self.assertNotIn("PLACEHOLDER", frame.to_text())
        self.assertIn("ECO 12FPS", text)


class ClassicChannelBannerTests(unittest.TestCase):
    def test_channel_change_shows_classic_banner_and_dismisses(self) -> None:
        app, ctrl, renderer, _ = make_app(80, 30, start="mice")
        self.assertEqual((app.profile, app.fps), ("eco", 12))
        self.assertEqual(app.channel_banner_timer, 0.0)
        app.handle_key(curses.KEY_DOWN)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "aquarium")
        self.assertGreater(app.channel_banner_timer, 0.0)
        self.assertEqual(app.channel_banner_key, "aquarium")
        self.assertIsNotNone(app.channel_banner_program)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("CH 02", text)
        self.assertIn("FISH TANK", text)
        self.assertIn("FISH", text)
        self.assertIn("Estimated schedule", text)
        self.assertIn("30 MIN", text)
        self.assertIn("Tuned to Fish Tank", text)  # existing toast behavior preserved
        # Banner is a compact classic rectangle, not a full-screen card.
        self.assertTrue("┌" in text or "+---" in text)
        # Tick down and verify it disappears.
        app.channel_banner_timer = 0.01
        app._update_banner(0.05)
        self.assertEqual(app.channel_banner_timer, 0.0)
        frame.clear()
        app.render(frame)
        self.assertNotIn("PLACEHOLDER PROGRAMMING", frame.to_text())
        # Eco profile remains unchanged after banner and tuning.
        self.assertEqual((app.profile, app.fps), ("eco", 12))

    def test_channel_banner_ascii_actual_provider_and_small_screen_guard(self) -> None:
        app, ctrl, renderer, _ = make_app(80, 30, start="mice", schedule_provider=FakeActualProvider())
        ctrl.switch_to("fireplace")
        app.controller.update(0.7)
        # Tune via digit/key path triggers the banner for current provider.
        app._tune("fireplace")
        ctrl.update(0.7)
        program = app.channel_banner_program
        self.assertIsNotNone(program)
        self.assertTrue(program.actual)
        frame = Frame(80, 30, True)
        catflix.draw_channel_banner(
            frame, "fireplace", program=program, now_ts=FIXED_NOW,
            ascii_only=True, schedule_provider=FakeActualProvider(),
        )
        text = frame.to_text()
        self.assertIn("CH 06", text)
        self.assertIn("FIRE", text)
        self.assertIn("Verified schedule", text)
        self.assertIn("Yule Log Special", text)
        self.assertIn("60 MIN", text)
        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
        self.assertEqual(len(frame.chars), 80 * 30)
        # Small frames skip the banner safely; odd widths clip without error.
        tiny = Frame(24, 8)
        tiny.clear()
        catflix.draw_channel_banner(tiny, "fireplace", program=program, now_ts=FIXED_NOW)
        self.assertEqual(tiny.to_text().strip(), "")
        minus = Frame(35, 10)
        minus.clear()
        catflix.draw_channel_banner(minus, "fireplace", program=program, now_ts=FIXED_NOW, ascii_only=True)
        self.assertEqual(len(minus.chars), 35 * 10)

    def test_guide_enter_triggers_banner_after_closing_guide(self) -> None:
        app, ctrl, renderer, _ = make_app(80, 30, start="mice")
        app.open_guide()
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(curses.KEY_RIGHT)
        app.handle_key(10)
        self.assertFalse(app.guide_open)
        self.assertEqual(app.channel_banner_key, "aquarium")
        self.assertGreater(app.channel_banner_timer, 0.0)
        ctrl.update(0.7)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("CH 02", frame.to_text())
        self.assertIn("FISH TANK", frame.to_text())

    def test_cat_mode_skips_banner_and_keeps_toast_text_untouched(self) -> None:
        screen = FakeScreen(80, 30)
        renderer = HeadlessRenderer(80, 30)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=True, mode="single", start_channel="mice",
            duration_seconds=None, fps=12, seed=2,
        )
        frame = renderer.frame
        frame.clear()
        app._tune("aquarium")
        app.render(frame)
        text = frame.to_text()
        self.assertNotIn("CH 02", text)
        self.assertNotIn("PLACEHOLDER PROGRAMMING", text)
        self.assertNotIn("Tuned to", text)


if __name__ == "__main__":
    unittest.main()
