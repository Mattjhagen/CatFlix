"""TERM=linux PTY regression tests for black playback backgrounds.

These tests run the real curses application inside an 80x30 Linux PTY and
parse the raw ANSI stream into a screen buffer, so they inspect the terminal
background attributes that curses actually emits rather than only checking
MattFlix's internal frame palette.
"""

from __future__ import annotations

import codecs
import fcntl
import os
import pty
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from channels import manual_channel_keys
from engine import GUIDE_BACKGROUND_STYLES, STYLE_SPECS, style_background


class AnsiScreen:
    """Small ANSI/VT screen emulator for the attributes Linux console curses emits."""

    def __init__(self, rows: int, cols: int) -> None:
        self.rows = rows
        self.cols = cols
        self.reset()

    def reset(self) -> None:
        self.chars = [[" "] * self.cols for _ in range(self.rows)]
        self.bg = [[None] * self.cols for _ in range(self.rows)]
        self.row = 0
        self.col = 0
        self.bg_cur = None
        self.fg_cur = None
        self._saved = (0, 0, None, None)

    def _blank_row(self):
        # Inserted/scrolled blank lines inherit the current SGR background.
        return [" "] * self.cols, [self.bg_cur] * self.cols

    def _clear_line(self, start: int, end: int) -> None:
        if 0 <= self.row < self.rows:
            for c in range(max(0, start), min(self.cols, end)):
                self.chars[self.row][c] = " "
                self.bg[self.row][c] = self.bg_cur

    def _clear_cells(self, r0: int, r1: int) -> None:
        for r in range(max(0, r0), min(self.rows, r1)):
            for c in range(self.cols):
                self.chars[r][c] = " "
                self.bg[r][c] = self.bg_cur

    def _shift_lines(self, count: int, insert: bool) -> None:
        count = max(1, count)
        r = min(max(0, self.row), self.rows - 1)
        if insert:
            for _ in range(count):
                row_chars, row_bg = self._blank_row()
                self.chars.insert(r, row_chars)
                self.bg.insert(r, row_bg)
                self.chars.pop()
                self.bg.pop()
        else:
            for _ in range(count):
                del self.chars[r]
                del self.bg[r]
                row_chars, row_bg = self._blank_row()
                self.chars.append(row_chars)
                self.bg.append(row_bg)

    def put(self, ch: str) -> None:
        if self.row >= self.rows:
            self.row = self.rows - 1
        if self.col >= self.cols:
            self.col = 0
            if self.row < self.rows - 1:
                self.row += 1
            else:
                self._shift_lines(1, False)
                self.row = self.rows - 1
        self.chars[self.row][self.col] = ch
        self.bg[self.row][self.col] = self.bg_cur
        self.col += 1

    def sgr(self, params: list[int]) -> None:
        if not params:
            params = [0]
        i = 0
        while i < len(params):
            p = params[i]
            if p == 0:
                self.bg_cur = None
                self.fg_cur = None
            elif 30 <= p <= 37:
                self.fg_cur = p - 30
            elif p == 39:
                self.fg_cur = None
            elif 40 <= p <= 47:
                self.bg_cur = p - 40
            elif p == 49:
                self.bg_cur = None
            elif 90 <= p <= 97:
                self.fg_cur = p - 90 + 8
            elif 100 <= p <= 107:
                self.bg_cur = p - 100 + 8
            elif p in (38, 48):
                if i + 1 < len(params) and params[i + 1] == 5:
                    i += 2
                elif i + 1 < len(params) and params[i + 1] == 2:
                    i += 4
            i += 1

    def _csi(self, params: list[int], final: str, private: bool, raw: str) -> None:
        def arg(idx: int, default: int = 1) -> int:
            if idx < len(params) and params[idx] > 0:
                return params[idx]
            return default

        if private:
            if raw in ("?1049", "?47", "?1047") and final == "h":
                self.reset()
            return
        if final == "m":
            self.sgr(params)
        elif final in "Hf":
            self.row = max(0, min(self.rows - 1, arg(0) - 1))
            self.col = max(0, min(self.cols - 1, arg(1) - 1))
        elif final == "A":
            self.row = max(0, self.row - arg(0))
        elif final == "B":
            self.row = min(self.rows - 1, self.row + arg(0))
        elif final == "C":
            self.col = min(self.cols - 1, self.col + arg(0))
        elif final == "D":
            self.col = max(0, self.col - arg(0))
        elif final == "G":
            self.col = max(0, min(self.cols - 1, arg(0) - 1))
        elif final == "d":
            self.row = max(0, min(self.rows - 1, arg(0) - 1))
        elif final == "K":
            mode = params[0] if params else 0
            if mode == 0:
                self._clear_line(self.col, self.cols)
            elif mode == 1:
                self._clear_line(0, self.col + 1)
            elif mode == 2:
                self._clear_line(0, self.cols)
        elif final == "J":
            mode = params[0] if params else 0
            if mode == 0:
                self._clear_line(self.col, self.cols)
                self._clear_cells(self.row + 1, self.rows)
            elif mode == 1:
                self._clear_cells(0, self.row)
                self._clear_line(0, self.col + 1)
            elif mode in (2, 3):
                self._clear_cells(0, self.rows)
        elif final == "X":
            if 0 <= self.row < self.rows:
                for c in range(self.col, min(self.cols, self.col + arg(0))):
                    self.chars[self.row][c] = " "
                    self.bg[self.row][c] = self.bg_cur
        elif final == "P":
            cnt = arg(0)
            r = self.row
            if r < self.rows:
                for c in range(self.col, self.cols - cnt):
                    self.chars[r][c] = self.chars[r][c + cnt]
                    self.bg[r][c] = self.bg[r][c + cnt]
                for c in range(max(self.col, self.cols - cnt), self.cols):
                    self.chars[r][c] = " "
                    self.bg[r][c] = self.bg_cur
        elif final == "@":
            cnt = arg(0)
            r = self.row
            if r < self.rows:
                for c in range(self.cols - 1, self.col + cnt - 1, -1):
                    self.chars[r][c] = self.chars[r][c - cnt]
                    self.bg[r][c] = self.bg[r][c - cnt]
                for c in range(self.col, min(self.cols, self.col + cnt)):
                    self.chars[r][c] = " "
                    self.bg[r][c] = self.bg_cur
        elif final == "L":
            self._shift_lines(arg(0), True)
        elif final == "M":
            self._shift_lines(arg(0), False)
        elif final == "s":
            self._saved = (self.row, self.col, self.fg_cur, self.bg_cur)
        elif final == "u":
            self.row, self.col, self.fg_cur, self.bg_cur = self._saved

    def feed(self, data: str) -> None:
        i = 0
        n = len(data)
        while i < n:
            ch = data[i]
            if ch == "\x1b":
                if i + 1 >= n:
                    break
                nxt = data[i + 1]
                if nxt == "[":
                    j = i + 2
                    while j < n and not ("@" <= data[j] <= "~"):
                        j += 1
                    if j >= n:
                        break
                    body = data[i + 2:j]
                    final = data[j]
                    private = body.startswith("?")
                    clean = body.lstrip("?")
                    params: list[int] = []
                    if clean:
                        for part in clean.split(";"):
                            try:
                                params.append(int(part) if part else 0)
                            except ValueError:
                                params.append(0)
                    self._csi(params, final, private, body)
                    i = j + 1
                    continue
                if nxt in "()*+-./":
                    i += 3
                    continue
                if nxt == "]":
                    j = i + 2
                    while j < n and data[j] != "\x07":
                        if data[j] == "\x1b":
                            if j + 1 < n and data[j + 1] == "\\":
                                j += 1
                                break
                            # A bare ESC starts the next escape sequence and
                            # aborts an unterminated OSC.  Linux console
                            # initialization emits ESC ] R without BEL/ST;
                            # do not swallow the following frame update.
                            break
                        j += 1
                    i = j if j < n and data[j] == "\x1b" and not (
                        j + 1 < n and data[j + 1] == "\\"
                    ) else j + 1
                    continue
                if nxt == "7":
                    self._saved = (self.row, self.col, self.fg_cur, self.bg_cur)
                elif nxt == "8":
                    self.row, self.col, self.fg_cur, self.bg_cur = self._saved
                i += 2
                continue
            if ch == "\r":
                self.col = 0
            elif ch == "\n":
                if self.row < self.rows - 1:
                    self.row += 1
                else:
                    self._shift_lines(1, False)
                    self.row = self.rows - 1
            elif ch == "\b":
                self.col = max(0, self.col - 1)
            elif ch == "\t":
                self.col = min(self.cols - 1, (self.col // 8 + 1) * 8)
            elif ord(ch) < 32:
                pass
            else:
                self.put(ch)
            i += 1

    def text(self) -> str:
        return "\n".join("".join(row).rstrip() for row in self.chars)

    def stats(self) -> dict:
        bgs: dict = {}
        blue = 0
        black = 0
        default = 0
        for row in self.bg:
            for b in row:
                bgs[b] = bgs.get(b, 0) + 1
                if b == 4:
                    blue += 1
                elif b == 0:
                    black += 1
                elif b is None:
                    default += 1
        return {
            "total": self.rows * self.cols,
            "blue": blue,
            "black": black,
            "default": default,
            "bgs": bgs,
        }


BASE_ENV = {
    "TERM": "linux",
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "CATFLIX_DISABLE_SPOTLIGHT": "1",
    "CATFLIX_DISABLE_BATTERY": "1",
    "CATFLIX_NEWS_OFFLINE": "1",
    "CATFLIX_LIVE_TEST_SOURCE": "1",
    "CATFLIX_CINEMA_TEST_SOURCE": "1",
    "CATFLIX_TASKS_NO_GIT": "1",
    "CATFLIX_INSIGHTS_DISABLED": "1",
    "CATFLIX_AVIATION_OFFLINE": "1",
}


class PtySession:
    """Run MattFlix (or a small curses helper) in a real 80x30 TERM=linux PTY."""

    def __init__(self, channel: str | None = None, *, args=(), env_extra=None,
                 rows: int = 30, cols: int = 80, command=None, temp_dir: str) -> None:
        self.rows = rows
        self.cols = cols
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        env = dict(os.environ)
        env.update(BASE_ENV)
        env.update({
            "CATFLIX_STATE_FILE": os.path.join(temp_dir, "state.json"),
            "CATFLIX_TASKS_REPO": os.path.join(temp_dir, "tasks"),
            "CATFLIX_CINEMA_STATE_DIR": os.path.join(temp_dir, "cinema"),
        })
        if env_extra:
            env.update(env_extra)
        if command is None:
            command = [
                sys.executable, os.path.join(ROOT, "catflix.py"),
                "--channel", str(channel), "--no-logo", "--mode", "eco", *args,
            ]

        def attach():
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        self.proc = subprocess.Popen(
            command, cwd=ROOT, env=env, stdin=slave, stdout=slave, stderr=slave,
            close_fds=True, preexec_fn=attach,
        )
        os.close(slave)
        self.screen = AnsiScreen(rows, cols)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._pending = ""
        self.closed = False

    def _feed_text(self, text: str) -> None:
        if not text:
            return
        self._pending += text
        # Hold back a trailing incomplete escape sequence until the next read.
        esc = self._pending.rfind("\x1b")
        if esc != -1:
            tail = self._pending[esc:]
            if len(tail) == 1:
                text, self._pending = self._pending[:esc], tail
                self.screen.feed(text)
                return
            if tail.startswith("\x1b["):
                body = tail[2:]
                if not any("@" <= ch <= "~" for ch in body):
                    text, self._pending = self._pending[:esc], tail
                    self.screen.feed(text)
                    return
            elif tail.startswith("\x1b]") and "\x07" not in tail and not tail.endswith("\x1b\\"):
                text, self._pending = self._pending[:esc], tail
                self.screen.feed(text)
                return
            elif len(tail) == 2 and tail[1] in "()*+-./":
                text, self._pending = self._pending[:esc], tail
                self.screen.feed(text)
                return
        self.screen.feed(self._pending)
        self._pending = ""

    def pump(self, wait: float = 0.03) -> None:
        end = time.monotonic() + wait
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            ready, _, _ = select.select([self.master], [], [], min(0.02, remaining))
            if not ready:
                continue
            try:
                chunk = os.read(self.master, 65536)
            except OSError:
                chunk = b""
            if not chunk:
                break
            self._feed_text(self._decoder.decode(chunk))

    def wait_for(self, predicate, timeout: float = 4.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.pump(0.02)
            if predicate(self.screen):
                return True
            if self.proc.poll() is not None:
                self.pump(0.02)
                return bool(predicate(self.screen))
        self.pump(0.02)
        return bool(predicate(self.screen))

    def send(self, data: bytes) -> None:
        try:
            os.write(self.master, data)
        except OSError:
            pass

    def resize(self, rows: int, cols: int) -> None:
        self.pump(0.02)
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.screen = AnsiScreen(rows, cols)
        self._pending = ""
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGWINCH)
        except OSError:
            self.proc.send_signal(signal.SIGWINCH)

    def assert_playback_black(self, testcase: unittest.TestCase, label: str) -> dict:
        stats = self.screen.stats()
        testcase.assertEqual(stats["blue"], 0, f"{label}: blue background leaked: {stats}")
        testcase.assertEqual(stats["default"], 0, f"{label}: default background: {stats}")
        testcase.assertGreater(stats["black"], 0, f"{label}: no explicit black cells: {stats}")
        return stats

    def assert_guide_midnight(self, testcase: unittest.TestCase, label: str) -> dict:
        stats = self.screen.stats()
        testcase.assertEqual(stats["blue"], 0, f"{label}: blue guide background leaked: {stats}")
        testcase.assertEqual(stats["default"], 0, f"{label}: default guide background: {stats}")
        testcase.assertGreater(stats["black"], 500, f"{label}: guide not Obsidian black: {stats}")
        testcase.assertGreater(
            stats["bgs"].get(3, 0), 0, f"{label}: guide has no amber selection indicator: {stats}"
        )
        return stats

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            if self.proc.poll() is None:
                self.send(b"q")
                try:
                    self.proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=2.0)
        finally:
            try:
                os.close(self.master)
            except OSError:
                pass


class BlackBackgroundPtyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.mkdtemp(prefix="catflix-bg-pty-")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def _session(self, channel: str | None = None, **kwargs) -> PtySession:
        kwargs.setdefault("temp_dir", self._tmp)
        return PtySession(channel, **kwargs)

    def test_every_registered_channel_cold_start_guide_and_return(self) -> None:
        keys = manual_channel_keys()
        self.assertGreaterEqual(len(keys), 40)
        for key in keys:
            with self.subTest(channel=key):
                session = self._session(key)
                try:
                    ready = session.wait_for(
                        lambda scr: "MATTFLIX" in scr.text() and scr.stats()["black"] > 500,
                        timeout=5.0,
                    )
                    self.assertTrue(ready, f"{key}: cold playback frame did not render\n{session.screen.text()}")
                    self.assertNotIn("CHANNEL GUIDE", session.screen.text())
                    session.assert_playback_black(self, f"{key} cold startup")

                    session.send(b"\x1b[D")  # Left opens the guide
                    guide_open = session.wait_for(
                        lambda scr: scr.stats()["blue"] == 0
                        and scr.stats()["bgs"].get(3, 0) > 0
                        and "CHANNEL GUIDE" in scr.text(),
                        timeout=3.0,
                    )
                    self.assertTrue(guide_open, f"{key}: guide did not open with Midnight background\n{session.screen.text()}")
                    session.assert_guide_midnight(self, f"{key} guide")
                    self.assertIn("CHANNEL GUIDE", session.screen.text())

                    session.send(b"\x1b")  # Escape closes the guide
                    closed = session.wait_for(
                        lambda scr: scr.stats()["blue"] == 0
                        and "CHANNEL GUIDE" not in scr.text()
                        and "MATTFLIX" in scr.text(),
                        timeout=3.0,
                    )
                    self.assertTrue(closed, f"{key}: guide close failed: {session.screen.stats()}")
                    session.assert_playback_black(self, f"{key} after guide close")
                finally:
                    session.close()

    def test_midnight_home_settings_and_guide_have_black_terminal_backgrounds(self) -> None:
        command = [
            sys.executable, os.path.join(ROOT, "catflix.py"),
            "--startup", "home", "--no-logo", "--mode", "eco",
        ]
        session = self._session(None, command=command)
        try:
            self.assertTrue(session.wait_for(
                lambda scr: "MATTFLIX" in scr.text() and "Watch TV" in scr.text()
                and scr.stats()["black"] > 500,
                timeout=5.0,
            ), session.screen.text())
            stats = session.screen.stats()
            self.assertEqual(stats["blue"], 0)
            self.assertEqual(stats["default"], 0)
            self.assertGreater(stats["bgs"].get(3, 0), 0)  # amber selection bar

            # Watch TV (Enter on the first app) opens the full Midnight guide.
            session.send(b"\r")
            self.assertTrue(session.wait_for(
                lambda scr: "CHANNEL GUIDE" in scr.text() and scr.stats()["bgs"].get(3, 0) > 0,
                timeout=4.0,
            ), session.screen.text())
            session.assert_guide_midnight(self, "Home -> full guide")
            # Esc closes the guide to playback with the preset Midnight background.
            session.send(b"\x1b")
            self.assertTrue(session.wait_for(
                lambda scr: "CHANNEL GUIDE" not in scr.text()
                and "MATTFLIX" in scr.text() and scr.stats()["black"] > 500,
                timeout=4.0,
            ), session.screen.text())
            session.assert_playback_black(self, "Home guide closed to playback")

            # G reopens Home; nine Down steps reach Settings and Enter opens
            # the startup modal, which must stay Obsidian with an amber row.
            session.send(b"g")
            self.assertTrue(session.wait_for(
                lambda scr: "Watch TV" in scr.text() and scr.stats()["black"] > 500,
                timeout=4.0,
            ), session.screen.text())
            for _ in range(10):
                session.send(b"\x1b[B")
                session.pump(0.08)
            session.send(b"\r")
            self.assertTrue(session.wait_for(
                lambda scr: "SETTINGS" in scr.text() and "STARTUP SCREEN" in scr.text()
                and scr.stats()["black"] > 500,
                timeout=4.0,
            ), session.screen.text())
            stats = session.screen.stats()
            self.assertEqual(stats["blue"], 0)
            self.assertEqual(stats["default"], 0)
            self.assertGreater(stats["bgs"].get(3, 0), 0)
            self.assertIn("Home screen", session.screen.text())
            self.assertIn("Last channel", session.screen.text())
            session.send(b"\x1b")
            self.assertTrue(session.wait_for(
                lambda scr: "Watch TV" in scr.text() and "STARTUP SCREEN" not in scr.text()
                and scr.stats()["black"] > 500,
                timeout=4.0,
            ), session.screen.text())
        finally:
            session.close()

    def test_switching_transitions_wraparound_and_shuffle_are_black(self) -> None:
        session = self._session("mice")
        try:
            self.assertTrue(session.wait_for(
                lambda scr: "Mouse Hunt" in scr.text() and scr.stats()["black"] > 500, timeout=5.0
            ))
            session.assert_playback_black(self, "mice cold startup")

            def switch_and_check(seq: bytes, expected: str, label: str) -> None:
                session.send(seq)
                # Sample through the transition wipe at ~30 ms intervals.
                deadline = time.monotonic() + 0.45
                while time.monotonic() < deadline:
                    session.pump(0.025)
                    session.assert_playback_black(self, f"{label} transition")
                self.assertTrue(session.wait_for(
                    lambda scr: expected in scr.text() and scr.stats()["black"] > 500,
                    timeout=3.0,
                ), f"{label}: expected {expected!r}\n{session.screen.text()}")
                session.assert_playback_black(self, label)

            switch_and_check(b"\x1b[B", "CH 02", "forward to CH 02")
            switch_and_check(b"\x1b[A", "Mouse Hunt", "backward to CH 01")
            switch_and_check(b"\x1b[A", "CH 00", "previous to CH 00")
            switch_and_check(b"\x1b[A", "CH 99", "circular wraparound to CH 99")
            switch_and_check(b"\x1b[B", "CH 00", "forward wraparound to CH 00")
            switch_and_check(b"\x1b[B", "Mouse Hunt", "forward back to CH 01")

            session.send(b"s")
            saw_shuffle = False
            deadline = time.monotonic() + 0.8
            while time.monotonic() < deadline:
                session.pump(0.025)
                session.assert_playback_black(self, "shuffle transition")
                text = session.screen.text()
                if ("SHUFFLE" in text or "Shuffle mode" in text
                        or "NEXT " in text):
                    saw_shuffle = True
                    break
            if not saw_shuffle:
                saw_shuffle = session.wait_for(
                    lambda scr: ("SHUFFLE" in scr.text() or "Shuffle mode" in scr.text()
                                 or "NEXT " in scr.text()) and scr.stats()["black"] > 500,
                    timeout=2.0,
                )
            self.assertTrue(saw_shuffle, f"shuffle mode did not engage\n{session.screen.text()}")
            session.assert_playback_black(self, "shuffle mode")
            session.send(b"s")
            deadline = time.monotonic() + 0.45
            while time.monotonic() < deadline:
                session.pump(0.025)
                session.assert_playback_black(self, "shuffle exit transition")
        finally:
            session.close()

    def test_ascii_mode_terminal_resize_and_unicode_guide_are_black(self) -> None:
        session = self._session("dailybrief", args=("--ascii",))
        try:
            self.assertTrue(session.wait_for(
                lambda scr: "MATTFLIX" in scr.text() and scr.stats()["black"] > 500, timeout=5.0
            ))
            session.assert_playback_black(self, "CH 97 ASCII cold startup")
            self.assertNotIn("CHANNEL GUIDE", session.screen.text())

            session.send(b"\x1b[D")
            self.assertTrue(session.wait_for(
                lambda scr: scr.stats()["blue"] == 0
                and scr.stats()["bgs"].get(3, 0) > 0
                and "CHANNEL GUIDE" in scr.text(),
                timeout=3.0,
            ))
            session.assert_guide_midnight(self, "CH 97 ASCII Midnight guide")
            session.send(b"\x1b")
            self.assertTrue(session.wait_for(
                lambda scr: scr.stats()["blue"] == 0 and "CHANNEL GUIDE" not in scr.text(),
                timeout=3.0,
            ))
            session.assert_playback_black(self, "CH 97 ASCII after guide close")

            for rows, cols in ((24, 100), (40, 132), (30, 80)):
                session.resize(rows, cols)
                resized = session.wait_for(
                    lambda scr: scr.rows == rows and scr.cols == cols
                    and "MATTFLIX" in scr.text() and scr.stats()["black"] > 500,
                    timeout=4.0,
                )
                self.assertTrue(resized, f"resize to {rows}x{cols} did not repaint")
                session.assert_playback_black(self, f"resized {rows}x{cols}")
        finally:
            session.close()

    def test_loading_and_offline_slates_have_black_background(self) -> None:
        cases = [
            ("aviation_live", {"CATFLIX_LIVE_TEST_SOURCE": "0", "CATFLIX_AVIATION_OFFLINE": "1"},
             ("OFFLINE", "NO SIGNAL", "CONNECTING")),
            ("cinema", {"CATFLIX_CINEMA_TEST_SOURCE": "0"},
             ("CINEMA", "LOADING", "SLATE")),
        ]
        for channel, env_extra, markers in cases:
            with self.subTest(channel=channel):
                session = self._session(channel, env_extra=env_extra)
                try:
                    ready = session.wait_for(
                        lambda scr: "MATTFLIX" in scr.text()
                        and scr.stats()["black"] > 500
                        and any(marker in scr.text().upper() for marker in markers),
                        timeout=5.0,
                    )
                    self.assertTrue(ready, f"{channel}: slate did not render\n{session.screen.text()}")
                    session.assert_playback_black(self, f"{channel} offline/loading slate")
                finally:
                    session.close()

    def test_dailybrief_all_segments_emit_black_terminal_backgrounds(self) -> None:
        child_script = r"""
import curses, os, sys, time
sys.path.insert(0, os.environ["CATFLIX_ROOT"])
from channels import create_channel
from engine import CursesRenderer, Frame

def main(stdscr):
    renderer = CursesRenderer(stdscr, ascii_only=False)
    channel = create_channel("dailybrief", 80, 30)
    channel.time = float(os.environ["AUDIT_T"])
    frame = Frame(80, 30)
    frame.clear()
    channel.draw(frame)
    renderer.present(frame)
    stdscr.refresh()
    time.sleep(1.5)

curses.wrapper(main)
"""
        segments = [
            ("0.5", "TODAY'S PRIORITIES"),
            ("12.5", "YOUR DAY"),
            ("24.5", "WEATHER WATCH"),
            ("36.5", "THE HEADLINES"),
        ]
        for audit_t, title in segments:
            with self.subTest(segment=title):
                env_extra = {"AUDIT_T": audit_t, "CATFLIX_ROOT": ROOT}
                session = self._session(
                    command=[sys.executable, "-c", child_script],
                    env_extra=env_extra,
                )
                try:
                    ready = session.wait_for(
                        lambda scr: title in scr.text() and scr.stats()["black"] > 500,
                        timeout=4.0,
                    )
                    self.assertTrue(ready, f"CH 97 segment {title} did not render\n{session.screen.text()}")
                    session.assert_playback_black(self, f"CH 97 segment {title}")
                finally:
                    session.close()

    def test_ansi_screen_keeps_frame_after_linux_console_color_reset(self) -> None:
        # Linux terminfo oc/rs1 emits ESC ] R without BEL/ST.  A read chunk
        # that also contains the frame must not let the parser swallow it.
        scr = AnsiScreen(6, 40)
        scr.feed("\x1b[1;6r\x1b[m\x1b]R\x1b[m\x1b[2;3HMATTFLIX CINEMA\x1b[3;1HCH 38")
        self.assertIn("MATTFLIX CINEMA", scr.text())
        self.assertIn("CH 38", scr.text())

    def test_palette_contract_has_no_blue_base_background_styles(self) -> None:
        for style, spec in STYLE_SPECS.items():
            with self.subTest(style=style):
                self.assertEqual(len(spec), 5)
                self.assertNotEqual(style_background(style), 4)
                self.assertIn(style_background(style), (0, 3))


if __name__ == "__main__":
    unittest.main()
