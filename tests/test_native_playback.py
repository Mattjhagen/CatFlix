"""MattFlix 2.6 native fullscreen television playback tests."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import playback
from engine import HeadlessRenderer
from live_video import ResolvedSource
from tests.test_cli import FakeScreen
from tests.test_playback import FakeLiveChannel, FakeSession, local_service


class NativeFakeHost:
    """In-memory stand-in for MpvHost used by native television tests."""

    instances = []
    load_behaviors = []

    def __init__(self, *, screen=None, **kwargs):
        self.kwargs = kwargs
        self.screen = screen
        self.error = ""
        self.media = None
        self.loads = []
        self.overlays = []
        self.texts = []
        self.stops = 0
        self.closed = False
        self._alive = False
        self._reason = ""
        self._polls_to_end = None
        self._end_text = "eof"
        self._on_end = None
        self._fired = False
        self._paused = False
        self._volume = 100
        self._muted = False
        self._position = 0.0
        type(self).instances.append(self)

    def start(self):
        self._alive = True
        return True

    def load(self, media, overlay=""):
        behavior = type(self).load_behaviors.pop(0) if type(self).load_behaviors else {}
        if behavior.get("fail"):
            self.error = "FAKE LOAD FAILED"
            return False
        self.media = media
        self.loads.append(media)
        self.overlays.append(overlay)
        self._reason = ""
        self._position = float(getattr(media, "start_position", 0.0) or 0.0)
        self._polls_to_end = behavior.get("eof_after")
        self._end_text = behavior.get("reason", "eof")
        self._on_end = behavior.get("on_end")
        self._fired = False
        if behavior.get("key") is not None and self.screen is not None:
            self.screen.keys.append(int(behavior["key"]))
        return True

    def stop_media(self):
        self.stops += 1
        self.media = None
        self._reason = "stop"

    def drain_events(self):
        if self._reason:
            return []
        if self._polls_to_end is not None:
            self._polls_to_end -= 1
            if self._polls_to_end <= 0:
                self._reason = self._end_text
                if not self._fired:
                    self._fired = True
                    if callable(self._on_end):
                        self._on_end(self)
        return []

    def end_reason(self):
        return self._reason

    def alive(self):
        return self._alive

    def is_idle(self):
        return self.media is None

    def position(self):
        return self._position

    def paused(self):
        return self._paused

    def buffering(self):
        return False

    def volume(self):
        return self._volume

    def muted(self):
        return self._muted

    def toggle_pause(self):
        self._paused = not self._paused
        return self._paused

    def seek_relative(self, delta):
        if self.media is not None and not self.media.seekable:
            return False
        self._position = max(0.0, self._position + float(delta))
        return self._position

    def seek_absolute(self, target):
        self._position = max(0.0, float(target))
        return self._position

    def adjust_volume(self, delta):
        self._volume = max(0, min(130, self._volume + int(delta)))
        return self._volume

    def toggle_mute(self):
        self._muted = not self._muted
        return self._muted

    def cycle_subtitles(self):
        return "SUBTITLES ON"

    def show_text(self, text, duration_ms=3000):
        self.texts.append((str(text), int(duration_ms)))
        return True

    def close(self):
        self.closed = True
        self._alive = False


class FakeSpotlight:
    """Queue Spotlight action kinds for native playback tests."""

    def __init__(self, kinds):
        self.kinds = list(kinds)

    def drain_actions(self):
        if not self.kinds:
            return []
        return [SimpleNamespace(kind=self.kinds.pop(0))]


def make_app(tmp, service, start="cinema", **kwargs):
    screen = FakeScreen(80, 30)
    renderer = HeadlessRenderer(80, 30)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, cinema_service=service,
        native_host_factory=lambda **kw: NativeFakeHost(screen=screen, **kw),
        **kwargs,
    )
    return app, screen, renderer


def slot_for(movie, now, *, offset=30.0, duration=120.0, in_intermission=False, end_in=None):
    feature_end = now + max(0.0, duration - offset)
    end_ts = now + (end_in if end_in is not None else max(0.0, duration - offset))
    return SimpleNamespace(
        movie=movie, offset=offset, start_ts=now - offset,
        feature_end_ts=feature_end, end_ts=end_ts, in_intermission=in_intermission,
    )


class NativeConfigurationTests(unittest.TestCase):
    def setUp(self):
        NativeFakeHost.instances = []
        NativeFakeHost.load_behaviors = []
        FakeSession.instances = []
        FakeSession.start_ok = True
        FakeSession.exit_code = None
        FakeSession.position_after = None
        FakeSession.completed = False

    def test_mpv_native_default_four_modes_and_ascii_experimental(self):
        self.assertEqual(playback.PLAYBACK_MODES, ("mpv", "vlc", "chromium", "ascii"))
        self.assertEqual(playback.DEFAULT_PLAYBACK_MODE, "mpv")
        self.assertEqual(playback.normalize_playback_mode(None), "mpv")
        self.assertEqual(playback.normalize_playback_mode("bogus"), "mpv")
        self.assertEqual(playback.normalize_playback_mode("ascii"), "ascii")
        self.assertTrue(playback.is_native_mode("mpv"))
        self.assertTrue(playback.is_native_mode("vlc"))
        self.assertTrue(playback.is_native_mode("chromium"))
        self.assertFalse(playback.is_native_mode("ascii"))
        self.assertIn("EXPERIMENTAL", playback.PLAYBACK_LABELS["ascii"].upper())
        self.assertEqual(catflix.resolve_playback_mode(catflix.parse_args([]), {}), "mpv")
        self.assertEqual(
            catflix.resolve_playback_mode(catflix.parse_args([]), {"playback_mode": "ascii"}), "ascii",
        )

    def test_hardware_decode_detected_from_accessible_render_node_only(self):
        with tempfile.TemporaryDirectory() as td:
            env = {"CATFLIX_DRI_DIR": td}
            self.assertFalse(playback.detect_hardware_decode(env))
            node = Path(td) / "renderD128"
            node.write_text("", encoding="utf-8")
            self.assertTrue(playback.detect_hardware_decode(env))
            self.assertIn("ON", playback.hardware_decode_summary(env))
            disabled = dict(env, CATFLIX_DISABLE_HWDEC="1")
            self.assertFalse(playback.detect_hardware_decode(disabled))
            # A card node alone is not a render node.
            node.unlink()
            (Path(td) / "card0").write_text("", encoding="utf-8")
            self.assertFalse(playback.detect_hardware_decode(env))

    def test_mpv_command_borderless_black_hwdec_and_subtitles(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "mpv"
            exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            exe.chmod(0o755)
            sock_dir = Path(td) / "x11"
            sock_dir.mkdir()
            (sock_dir / "X7").write_text("", encoding="utf-8")
            env = {
                "CATFLIX_MPV_BIN": str(exe), "DISPLAY": ":7",
                "CATFLIX_X11_SOCKET_DIR": str(sock_dir), "CATFLIX_DRI_DIR": td,
            }
            avail = playback.detect_player("mpv", env=env, socket_dir=str(sock_dir))
            self.assertTrue(avail.available)
            media = playback.PlaybackMedia(
                kind="movie", title="Probe", source="/tmp/probe.mp4",
                start_position=12.5, duration=100.0,
                subtitle_file="/tmp/probe.srt",
            )
            cmd = playback.build_command(media, "mpv", avail, env=env)
            self.assertIn("--fullscreen", cmd)
            self.assertIn("--no-border", cmd)
            self.assertIn("--no-osc", cmd)
            self.assertIn("--keepaspect=yes", cmd)
            self.assertIn("--background-color=#000000", cmd)
            self.assertIn("--no-config", cmd)
            self.assertIn("--hwdec=no", cmd)
            self.assertIn("--start=12.50", cmd)
            self.assertIn("--sub-file=/tmp/probe.srt", cmd)
            self.assertEqual(cmd[-2:], ["--", "/tmp/probe.mp4"])
            # With a render node, hardware decoding is enabled with safe fallback.
            Path(td, "renderD128").write_text("", encoding="utf-8")
            hw_env = dict(env, CATFLIX_DRI_DIR=td)
            hw_cmd = playback.build_command(media, "mpv", avail, env=hw_env)
            self.assertIn("--hwdec=auto-safe", hw_cmd)
            # Live streams avoid start positions and use native cache.
            live = playback.PlaybackMedia(kind="live", title="Live", source="https://example.test/a.m3u8", is_live=True)
            live_cmd = playback.build_command(live, "mpv", avail, env=env)
            self.assertIn("--cache=yes", live_cmd)
            self.assertFalse(any(arg.startswith("--start=") for arg in live_cmd))

    def test_native_player_unavailable_never_falls_back_to_ascii(self):
        with tempfile.TemporaryDirectory() as td:
            service, movie = local_service(td)
            now = time.time()
            slot = slot_for(movie, now)
            app, _screen, _renderer = make_app(
                td, service, start="cinema",
                player_env={"CATFLIX_MPV_BIN": "/bin/sh", "DISPLAY": ""},
                player_socket_dir=os.path.join(td, "none"),
            )
            with mock.patch.object(service, "slot_at", return_value=slot):
                app._tune("cinema")
            channel = app.controller.pending or app.controller.current
            self.assertTrue(getattr(channel, "_suspended", False))
            self.assertEqual(NativeFakeHost.instances, [])
            self.assertIn("PRESS P TO CHOOSE ASCII VIDEO (EXPERIMENTAL)", app.toast_text or "")

    def test_tuning_video_channel_automatically_starts_native_playback(self):
        with tempfile.TemporaryDirectory() as td:
            service, movie = local_service(td)
            now = time.time()
            slot = slot_for(movie, now, offset=30.0)
            screen_dir = Path(td) / "x11"
            screen_dir.mkdir()
            (screen_dir / "X7").write_text("", encoding="utf-8")
            env = {"CATFLIX_MPV_BIN": "/bin/sh", "DISPLAY": ":7", "CATFLIX_X11_SOCKET_DIR": str(screen_dir)}
            app, screen, _renderer = make_app(
                td, service, start="mice", player_env=env,
                player_socket_dir=str(screen_dir),
            )
            screen.keys.append(ord("q"))
            with mock.patch.object(service, "slot_at", return_value=slot):
                app._tune("cinema")
            host = NativeFakeHost.instances[0]
            self.assertEqual(len(host.loads), 1)
            self.assertAlmostEqual(host.loads[0].start_position, 30.0, places=2)
            self.assertEqual(host.loads[0].channel_key, "cinema")
            self.assertIn("CH 38", host.overlays[0])
            self.assertIn("SYNTHETIC TEST REEL", host.overlays[0])
            self.assertTrue(host.closed)
            self.assertEqual(app.last_native_action, ("exit", ""))
            current = app.controller.pending or app.controller.current
            self.assertTrue(getattr(current, "_suspended", False))

    def test_movie_sshfs_stream_without_copy_and_sidecar_subtitles(self):
        with tempfile.TemporaryDirectory() as td:
            movie_file = Path(td) / "Movie.mkv"
            movie_file.write_bytes(b"video")
            service, _movie = local_service(td)
            service.materialize_movie = mock.Mock(side_effect=AssertionError("movie must not be copied"))
            movie = SimpleNamespace(
                movie_id="r510-movie", title="R510 Movie", source="ssh",
                path="/srv/movies/Movie.mkv", extension=".mkv",
                duration=100.0, effective_duration=100.0, media_kind="movie",
            )
            library = SimpleNamespace(
                ssh_client=SimpleNamespace(host="r510"),
                remote_root="/srv/movies",
                validate_remote_path=lambda path: True,
                read_subtitle_bytes=lambda m, path: b"1\n00:00:00,000 --> 00:00:02,000\nHello\n",
            )
            service.library = library
            track = SimpleNamespace(id="en", kind="sidecar", path="Movie.en.srt")
            service.subtitle_selection = lambda m: "en"
            service.subtitle_tracks = lambda m: [track]
            service.subtitle_track = lambda m, tid: track
            app, _screen, _renderer = make_app(td, service)
            app.cinema_service = service

            class FakeMount:
                def __init__(self, host, root, env=None):
                    self.host = host
                    self.remote_root = root
                    self.mounted = False
                    self.unmounted = False

                def mount(self):
                    self.mounted = True
                    return td

                def local_path(self, remote):
                    return str(movie_file)

                def unmount(self):
                    self.unmounted = True

            cache = Path(td) / "native-sub.srt"
            with mock.patch.object(catflix, "SshfsMount", FakeMount), mock.patch.object(
                app, "_native_subtitle_cache_path", return_value=str(cache),
            ):
                media, error = app._prepare_native_movie_media(
                    movie, 0.0, channel_key="cinema", schedule_key="",
                )
                self.assertEqual(error, "")
                self.assertIsNotNone(media)
                self.assertEqual(media.source, str(movie_file))
                self.assertIn("NO LOCAL COPY", media.source_label)
                self.assertEqual(media.subtitle_file, str(cache))
                self.assertEqual(cache.read_bytes(), b"1\n00:00:00,000 --> 00:00:02,000\nHello\n")
                self.assertFalse(media.subtitle_off)
                self.assertEqual(app._sshfs_mounts[0].host, "r510")
                app._release_remote_mounts()
                self.assertTrue(app._sshfs_mounts == [])
            service.materialize_movie.assert_not_called()

    def test_r510_lan_host_discovery_prefers_direct_lan_endpoint(self):
        payload = {
            "Peer": {
                "key": {
                    "HostName": "r510",
                    "DNSName": "r510.tail3f2448.ts.net.",
                    "CurAddr": "192.168.0.169:41641",
                    "Endpoints": ["100.66.125.34:41641", "[2600::1]:41641"],
                }
            }
        }
        with mock.patch.object(playback.shutil, "which", return_value="/usr/bin/tailscale"), mock.patch.object(
            playback.subprocess, "run",
            return_value=SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr=""),
        ) as run:
            host = playback.discover_r510_lan_host("r510", env={"PATH": "/usr/bin"})
        self.assertEqual(host, "192.168.0.169")
        self.assertEqual(run.call_args.args[0], ["/usr/bin/tailscale", "status", "--json"])
        # Explicit configuration wins and does not run the local query.
        with mock.patch.object(playback.subprocess, "run") as unused:
            self.assertEqual(
                playback.discover_r510_lan_host("r510", env={"CATFLIX_R510_LAN_HOST": "192.168.0.170"}),
                "192.168.0.170",
            )
        unused.assert_not_called()
        self.assertEqual(
            playback.r510_host_candidates("r510", env={"CATFLIX_R510_LAN_HOST": "192.168.0.170"}),
            ["192.168.0.170", "r510"],
        )

    def test_persistent_mount_health_check_and_force_unmount(self):
        with tempfile.TemporaryDirectory() as td:
            mount_dir = Path(td) / "mounts"
            sshfs = Path(td) / "fake-sshfs"
            sshfs.write_text(
                "#!/bin/sh\nmkdir -p \"$3\"\nexit 0\n", encoding="utf-8",
            )
            sshfs.chmod(0o755)
            env = {"PATH": td, "CATFLIX_SSHFS_BIN": str(sshfs), "CATFLIX_SSHFS_MOUNT_DIR": str(mount_dir)}
            mount = playback.SshfsMount("r510", "/srv/movies", env=env)
            with mock.patch.object(mount, "is_mounted", return_value=True):
                self.assertFalse(mount.health_check(timeout=0.2))
            mount.mounted = True
            mount._we_mounted = False
            with mock.patch.object(playback.subprocess, "run") as run:
                run.return_value = SimpleNamespace(returncode=0)
                mount.unmount(force=True)
            run.assert_called()
            self.assertFalse(mount.mounted)

    def test_sshfs_mount_is_read_only_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as td:
            mount_dir = Path(td) / "mounts"
            log = Path(td) / "sshfs.log"
            sshfs = Path(td) / "fake-sshfs"
            sshfs.write_text(
                "#!/bin/sh\n"
                f"echo \"$@\" > {log}\n"
                "mkdir -p \"$3\"\n"
                "exit 0\n",
                encoding="utf-8",
            )
            sshfs.chmod(0o755)
            fusermount = Path(td) / "fusermount3"
            fusermount.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            fusermount.chmod(0o755)
            identity = Path(td) / "id_ed25519_mattflix_media"
            identity.write_text("test-dedicated-key", encoding="utf-8")
            identity.chmod(0o600)
            env = {
                "PATH": td, "CATFLIX_SSHFS_BIN": str(sshfs),
                "CATFLIX_SSHFS_MOUNT_DIR": str(mount_dir),
                "CATFLIX_R510_MEDIA_KEY": str(identity),
            }
            mount = playback.SshfsMount("r510", "/srv/movies", env=env)
            with mock.patch.object(playback.shutil, "which", side_effect=lambda name, *a, **k: str(fusermount) if name == "fusermount3" else None):
                self.assertTrue(mount.mount())
                args = log.read_text(encoding="utf-8")
                self.assertIn("mattflix-media@r510:/srv/movies", args)
                self.assertIn("BatchMode=yes", args)
                self.assertIn(",ro,", args)
                self.assertIn("StrictHostKeyChecking=yes", args)
                self.assertIn(f"IdentityFile={identity}", args)
                self.assertIn("IdentitiesOnly=yes", args)
                self.assertNotIn("borg", args)
                self.assertTrue(mount.local_path("/srv/movies/A.mkv").endswith("A.mkv"))
                with self.assertRaises(ValueError):
                    mount.local_path("/etc/passwd")
                mount.unmount()
                self.assertFalse(mount.mounted)

    def test_sshfs_refuses_missing_dedicated_key_without_trying_other_keys(self):
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "sshfs.log"
            sshfs = Path(td) / "fake-sshfs"
            sshfs.write_text(
                "#!/bin/sh\n"
                f"echo \"$@\" > {log}\n"
                "exit 0\n",
                encoding="utf-8",
            )
            sshfs.chmod(0o755)
            missing = Path(td) / "missing-mattflix-media-key"
            env = {
                "PATH": td, "CATFLIX_SSHFS_BIN": str(sshfs),
                "CATFLIX_SSHFS_MOUNT_DIR": str(Path(td) / "mounts"),
                "CATFLIX_R510_MEDIA_KEY": str(missing),
            }
            mount = playback.SshfsMount("r510", "/srv/movies", env=env)
            self.assertEqual(mount.mount(), "")
            self.assertIn("DEDICATED MEDIA KEY NOT FOUND", mount.error)
            self.assertFalse(log.exists())

    def test_persistent_mount_status_reports_read_only_lan_connection(self):
        with tempfile.TemporaryDirectory() as td:
            sshfs = Path(td) / "fake-sshfs"
            sshfs.write_text("#!/bin/sh\nmkdir -p \"$2\"\nexit 0\n", encoding="utf-8")
            sshfs.chmod(0o755)
            identity = Path(td) / "id_ed25519_mattflix_media"
            identity.write_text("test-dedicated-key", encoding="utf-8")
            identity.chmod(0o600)
            env = {
                "PATH": td, "CATFLIX_SSHFS_BIN": str(sshfs),
                "CATFLIX_SSHFS_MOUNT_DIR": str(Path(td) / "mounts"),
                "CATFLIX_R510_MEDIA_KEY": str(identity),
            }
            connection = playback.PersistentMediaMount(
                "r510", "/srv/movies", hosts=["192.168.0.169", "r510"], env=env,
            )
            with mock.patch.object(playback.SshfsMount, "is_mounted", return_value=True), mock.patch.object(
                playback.SshfsMount, "health_check", return_value=True,
            ):
                self.assertIsNotNone(connection.acquire())
            status = connection.status()
            self.assertTrue(status["connected"])
            self.assertEqual(status["label"], "CONNECTED · LAN")
            self.assertEqual(status["transport"], "LAN")
            self.assertEqual(status["host"], "192.168.0.169")
            self.assertTrue(status["read_only"])
            self.assertTrue(status["dedicated_key"])
            connection.close()


class NativeTelevisionLoopTests(unittest.TestCase):
    def setUp(self):
        NativeFakeHost.instances = []
        NativeFakeHost.load_behaviors = []

    def run_native(self, keys, *, start="cinema", slot=None, service=None, movie=None, behaviors=None, spotlight=None):
        td = tempfile.mkdtemp()
        if service is None:
            service, movie = local_service(td)
        now = time.time()
        if slot is None:
            slot = slot_for(movie, now, offset=30.0)
        screen_dir = Path(td) / "x11"
        screen_dir.mkdir(exist_ok=True)
        (screen_dir / "X7").write_text("", encoding="utf-8")
        FakeHostList = NativeFakeHost
        FakeHostList.instances = []
        FakeHostList.load_behaviors = list(behaviors or [])
        app, screen, renderer = make_app(td, service, start=start)
        if spotlight is not None:
            app.spotlight = spotlight
        screen.keys.extend(keys)
        with mock.patch.object(service, "slot_at", return_value=slot), mock.patch.object(
            service, "virtual_channel_status", return_value="READY",
        ):
            avail = playback.PlayerAvailability("mpv", True, executable="/bin/true", display=":7")
            app._run_native_tv("mpv", start, availability=avail)
        host = NativeFakeHost.instances[0]
        return app, service, screen, renderer, host

    def test_remote_actions_show_overlays_and_clean_player_on_exit(self):
        keys = [
            ord(" "), ord("+"), ord("+"), ord("-"), ord("m"), ord("m"),
            ord("t"), ord(","), ord("."), ord("q"),
        ]
        app, _service, _screen, renderer, host = self.run_native(keys)
        labels = [text for text, _ms in host.texts]
        self.assertIn("PAUSED", labels)
        self.assertTrue(any(text.startswith("VOLUME ") for text in labels))
        self.assertIn("MUTED", labels)
        self.assertIn("SOUND ON", labels)
        self.assertIn("SUBTITLES ON", labels)
        self.assertIn("REWIND 10s", labels)
        self.assertIn("FAST-FORWARD 30s", labels)
        self.assertTrue(host.closed)
        self.assertEqual(app.last_native_action, ("exit", ""))
        self.assertEqual(renderer.terminal_suspend_count, 1)
        self.assertEqual(renderer.terminal_restore_count, 1)

    def test_spotlight_native_mapping_channels_pause_and_exit(self):
        spotlight = FakeSpotlight(["back", "next", "next", "pointer_single", "pointer_double"])
        app, _service, _screen, _renderer, host = self.run_native(
            [], start="cinema_comedy", spotlight=spotlight,
        )
        self.assertEqual(
            [m.channel_key for m in host.loads],
            ["cinema_comedy", "cinema", "cinema_comedy", "cinema_scifi"],
        )
        labels = [text for text, _ms in host.texts]
        self.assertIn("PAUSED", labels)
        self.assertEqual(app.last_native_action, ("exit", ""))
        self.assertTrue(host.closed)

    def test_numeric_tuning_last_channel_guide_and_home(self):
        # Numeric tune to CH 41, then Last Channel returns to CH 38, then Guide.
        app, _service, _screen, _renderer, host = self.run_native(
            [ord("4"), ord("1"), 10, ord("z"), ord("f")],
        )
        self.assertEqual([m.channel_key for m in host.loads], ["cinema", "cinema_scifi", "cinema"])
        self.assertEqual(app.controller.channel_key, "cinema")
        self.assertTrue(app.guide_open)
        self.assertFalse(app.home_open)
        self.assertTrue(host.closed)
        # Circular channel up/down wraps over all tunable channels.
        app2, _s2, _r2, _sc2, host2 = self.run_native([ord("h")])
        keys = [item["key"] for item in app2._manual_navigation_items()]
        current = keys[0]
        self.assertEqual(app2._native_step_channel(current, -1), keys[-1])
        self.assertEqual(app2._native_step_channel(keys[-1], 1), keys[0])
        self.assertTrue(app2.home_open)
        self.assertTrue(host2.closed)

    def test_virtual_linear_positioning_overlay_and_schedule_keys(self):
        td = tempfile.mkdtemp()
        service, movie = local_service(td, duration=120.0)
        now = time.time()
        slot = slot_for(movie, now, offset=42.5, duration=120.0)
        app, _service, _screen, _renderer, host = self.run_native(
            [ord("q")], start="cinema_scifi", service=service, movie=movie, slot=slot,
        )
        media = host.loads[0]
        self.assertAlmostEqual(media.start_position, 42.5, places=2)
        self.assertEqual(media.channel_key, "cinema_scifi")
        self.assertEqual(media.schedule_key, "cinema_scifi")
        overlay = host.overlays[0]
        self.assertIn("CH 41", overlay)
        self.assertIn("MATTFLIX SCI-FI", overlay)
        self.assertIn("SYNTHETIC TEST REEL", overlay)
        self.assertTrue(host.closed)

    def test_scheduled_channel_auto_continues_to_next_program_on_eof(self):
        td = tempfile.mkdtemp()
        service, movie = local_service(td, duration=120.0)
        now = time.time()
        slot_one = slot_for(movie, now, offset=30.0, duration=120.0)
        slot_two = slot_for(movie, now, offset=5.0, duration=120.0)
        state = {"slot": slot_one}

        def advance(_host):
            state["slot"] = slot_two

        behaviors = [
            {"eof_after": 1, "reason": "eof", "on_end": advance},
            {"key": ord("q")},
        ]
        with mock.patch.object(service, "slot_at", side_effect=lambda ts, key: state["slot"]):
            app, screen, _renderer = make_app(td, service, start="cinema")
            avail = playback.PlayerAvailability("mpv", True, executable="/bin/true", display=":7")
            NativeFakeHost.instances = []
            NativeFakeHost.load_behaviors = list(behaviors)
            app._run_native_tv("mpv", "cinema", availability=avail)
        host = NativeFakeHost.instances[0]
        self.assertEqual(len(host.loads), 2)
        self.assertAlmostEqual(host.loads[0].start_position, 30.0, places=2)
        self.assertAlmostEqual(host.loads[1].start_position, 5.0, places=2)
        self.assertTrue(host.closed)
        self.assertFalse(host.alive())

    def test_start_over_and_go_live_reload_correct_positions(self):
        td = tempfile.mkdtemp()
        service, movie = local_service(td, duration=120.0)
        now = time.time()
        slot = slot_for(movie, now, offset=30.0, duration=120.0)
        behaviors = [
            {},
            {"key": ord("v")},  # Start Over reload, then request Go Live.
            {"key": ord("q")},  # Go Live reload, then exit.
        ]
        app, screen, _renderer = make_app(td, service, start="cinema")
        screen.keys.append(ord("r"))
        avail = playback.PlayerAvailability("mpv", True, executable="/bin/true", display=":7")
        NativeFakeHost.instances = []
        NativeFakeHost.load_behaviors = list(behaviors)
        with mock.patch.object(service, "slot_at", return_value=slot):
            app._run_native_tv("mpv", "cinema", availability=avail)
        host = NativeFakeHost.instances[0]
        self.assertEqual(len(host.loads), 3)
        self.assertAlmostEqual(host.loads[0].start_position, 30.0, places=2)
        self.assertAlmostEqual(host.loads[1].start_position, 0.0, places=2)
        self.assertAlmostEqual(host.loads[2].start_position, 30.0, places=2)
        self.assertIn("START OVER", host.overlays[1])
        self.assertIn("GO LIVE", [text for text, _ms in host.texts])
        self.assertTrue(host.closed)

    def test_scheduled_playback_error_retries_then_stops_with_cleanup(self):
        behaviors = [{"eof_after": 1, "reason": "error"} for _ in range(4)]
        app, _service, _screen, _renderer, host = self.run_native(
            [], behaviors=behaviors,
        )
        self.assertEqual(len(host.loads), 4)
        self.assertTrue(host.closed)
        self.assertEqual(app.last_native_action[0], "error")
        self.assertIn("VIDEO PLAYBACK FAILED AFTER RECONNECT ATTEMPTS", app.toast_text or "")

    def test_intermission_is_decoder_free_and_shows_up_next(self):
        td = tempfile.mkdtemp()
        service, movie = local_service(td, duration=120.0)
        now = time.time()
        slot = slot_for(movie, now, offset=120.0, duration=120.0, in_intermission=True, end_in=5.0)
        app, screen, _renderer = make_app(td, service, start="cinema")
        screen.keys.append(ord("q"))
        avail = playback.PlayerAvailability("mpv", True, executable="/bin/true", display=":7")
        NativeFakeHost.instances = []
        NativeFakeHost.load_behaviors = []
        with mock.patch.object(service, "slot_at", return_value=slot):
            app._run_native_tv("mpv", "cinema", availability=avail)
        host = NativeFakeHost.instances[0]
        self.assertEqual(host.loads, [])
        self.assertEqual(host.stops, 0)
        labels = [text for text, _ms in host.texts]
        self.assertTrue(any("UP NEXT" in text for text in labels))
        self.assertTrue(host.closed)


class NativeLiveAndEpisodeTests(unittest.TestCase):
    def setUp(self):
        NativeFakeHost.instances = []
        NativeFakeHost.load_behaviors = []
        FakeSession.instances = []
        FakeSession.start_ok = True
        FakeSession.exit_code = None
        FakeSession.position_after = None
        FakeSession.completed = False

    def test_live_stream_reconnects_and_closes_player(self):
        with tempfile.TemporaryDirectory() as td:
            screen_dir = Path(td) / "x11"
            screen_dir.mkdir()
            (screen_dir / "X7").write_text("", encoding="utf-8")
            service, _movie = local_service(td)
            source = ResolvedSource(
                url="https://example.test/live.m3u8", label="Test House Feed",
                source_page="https://example.test/watch",
            )
            screen = FakeScreen(80, 30)
            renderer = HeadlessRenderer(80, 30)
            app = catflix.MattFlixApp(
                renderer, screen, cat_mode=False, mode="single", start_channel="mice",
                duration_seconds=None, fps=12, seed=2, cinema_service=service,
                native_host_factory=lambda **kw: NativeFakeHost(screen=screen, **kw),
            )
            fake = FakeLiveChannel(source)
            old = app.controller.current
            app.controller.current = fake
            NativeFakeHost.load_behaviors = [
                {"eof_after": 1, "reason": "error"},
                {"key": ord("q")},
            ]
            try:
                avail = playback.PlayerAvailability("mpv", True, executable="/bin/true", display=":7")
                app._run_native_tv("mpv", "capitol_live", availability=avail)
            finally:
                app.controller.current = old
            host = NativeFakeHost.instances[0]
            self.assertEqual(len(host.loads), 2)
            self.assertTrue(all(m.source == source.url for m in host.loads))
            self.assertTrue(all(m.is_live for m in host.loads))
            labels = [text for text, _ms in host.texts]
            self.assertTrue(any("RECONNECTING (1/3)" in text for text in labels))
            self.assertTrue(host.closed)
            self.assertGreaterEqual(fake.suspend_calls, 1)

    def test_live_without_authorized_source_does_not_start_ascii_decoder(self):
        with tempfile.TemporaryDirectory() as td:
            service, _movie = local_service(td)
            screen_dir = Path(td) / "x11"
            screen_dir.mkdir()
            (screen_dir / "X7").write_text("", encoding="utf-8")
            env = {"CATFLIX_MPV_BIN": "/bin/sh", "DISPLAY": ":7", "CATFLIX_X11_SOCKET_DIR": str(screen_dir)}
            app, screen, _renderer = make_app(td, service, start="mice", player_env=env, player_socket_dir=str(screen_dir))
            fake = FakeLiveChannel(ResolvedSource(url="synthetic://capitol_live", synthetic=True))
            old = app.controller.current
            app.controller.current = fake
            try:
                app._maybe_auto_native("capitol_live")
            finally:
                app.controller.current = old
            self.assertEqual(NativeFakeHost.instances, [])
            self.assertIn("SYNTHETIC LIVE TEST SOURCE", (app.toast_text or "").upper())
            self.assertIn("SELECT ASCII VIDEO (EXPERIMENTAL)", app.toast_text or "")

    def test_on_demand_mpv_completed_episode_autoplays_next_episode(self):
        with tempfile.TemporaryDirectory() as td:
            service, _movie = local_service(td, duration=100.0)
            first = SimpleNamespace(
                movie_id="ep1", title="Episode 1", media_kind="episode", series="Show",
                season=1, episode=1, effective_duration=100.0, duration=100.0,
                source="local", path=os.path.join(td, "Test.Reel.2025.mp4"), genres=("Drama",),
            )
            second = SimpleNamespace(
                movie_id="ep2", title="Episode 2", media_kind="episode", series="Show",
                season=1, episode=2, effective_duration=100.0, duration=100.0,
                source="local", path=os.path.join(td, "Test.Reel.2025.mp4"), genres=("Drama",),
            )
            movies = {"ep1": first, "ep2": second}
            service.find_movie = lambda mid: movies.get(mid)
            service.materialize_movie = lambda movie: movie.path
            service.subtitle_selection = lambda movie: "off"
            service.subtitle_tracks = lambda movie: []
            service.next_episode = lambda movie: second if movie.movie_id == "ep1" else None
            service.state = SimpleNamespace(position=lambda mid: 0.0, is_finished=lambda mid: False)
            app, _screen, _renderer = make_app(td, service, start="mice")
            app.playback_mode = "mpv"
            calls = []

            def fake_run(media, mode):
                calls.append((media.movie_id, mode, media.start_position))
                if len(calls) == 1:
                    return playback.PlaybackResult("completed", mode, position=media.duration, finished=True)
                return playback.PlaybackResult("stopped", mode, position=5.0)

            avail = playback.PlayerAvailability("mpv", True, executable="/bin/true")
            with mock.patch("catflix.detect_player", return_value=avail), mock.patch.object(
                app, "_run_graphical_playback", side_effect=fake_run,
            ):
                self.assertTrue(app._play_cinema_movie("ep1", from_beginning=True))
                self.assertTrue(app.up_next.visible)
                app._handle_up_next_action("play")
            self.assertEqual([(mid, mode) for mid, mode, _pos in calls], [("ep1", "mpv"), ("ep2", "mpv")])
            self.assertEqual(calls[1][2], 0.0)

    def test_on_demand_action_tune_closes_browser_and_returns_to_channel(self):
        with tempfile.TemporaryDirectory() as td:
            service, _movie = local_service(td)
            movie = SimpleNamespace(
                movie_id="m1", title="Movie One", media_kind="movie", series="",
                season=0, episode=0, effective_duration=100.0, duration=100.0,
                source="local", path=os.path.join(td, "Test.Reel.2025.mp4"), genres=(),
            )
            service.find_movie = lambda mid: movie if mid == "m1" else None
            service.materialize_movie = lambda item: item.path
            service.subtitle_selection = lambda item: "off"
            service.subtitle_tracks = lambda item: []
            app, _screen, _renderer = make_app(td, service, start="mice")
            app.open_cinema_browser()
            app.cinema_browser.selected_movie = lambda: movie
            avail = playback.PlayerAvailability("mpv", True, executable="/bin/true")
            result = playback.PlaybackResult("stopped", "mpv", position=10.0, action="tune", target="mice")
            with mock.patch("catflix.detect_player", return_value=avail), mock.patch.object(
                app, "_run_graphical_playback", return_value=result,
            ):
                self.assertTrue(app._play_cinema_movie("m1", from_beginning=True))
            self.assertIsNone(app.cinema_browser)
            self.assertEqual(app.controller.channel_key, "mice")


class RealMpvIpcTests(unittest.TestCase):
    """Exercise the real mpv process with null video/audio output (no window)."""

    def setUp(self):
        import shutil

        if not shutil.which("mpv") or not shutil.which("ffmpeg"):
            self.skipTest("mpv/ffmpeg not installed")

    def test_persistent_mpv_host_seek_pause_eof_error_and_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            clip = Path(td) / "clip.mp4"
            subtitle = Path(td) / "clip.srt"
            subtitle.write_text(
                "1\n00:00:00,000 --> 00:00:02,000\nHello native subtitle\n",
                encoding="utf-8",
            )
            subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "color=c=blue:s=160x90:d=2.5", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=2.5", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip),
                ],
                check=True, timeout=30,
            )
            wrapper = Path(td) / "mpv-null"
            wrapper.write_text("#!/bin/sh\nexec /usr/bin/mpv --vo=null --ao=null \"$@\"\n", encoding="utf-8")
            wrapper.chmod(0o755)
            x11 = Path(td) / "x11"
            x11.mkdir()
            (x11 / "X7").write_text("", encoding="utf-8")
            env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "CATFLIX_MPV_BIN": str(wrapper),
                "DISPLAY": ":7",
                "CATFLIX_X11_SOCKET_DIR": str(x11),
                "XDG_RUNTIME_DIR": td,
            }
            avail = playback.detect_player("mpv", env=env, socket_dir=str(x11))
            self.assertTrue(avail.available)
            host = playback.MpvHost(env=env, availability=avail, socket_dir=str(x11))
            try:
                self.assertTrue(host.start(), host.error)
                media = playback.PlaybackMedia(
                    kind="movie", title="Native Probe", source=str(clip),
                    start_position=1.0, duration=2.5, subtitle_file=str(subtitle),
                )
                self.assertTrue(host.load(media, overlay="CH 38  PROBE"), host.error)
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline and host.position() < 1.2:
                    time.sleep(0.05)
                self.assertGreaterEqual(host.position(), 1.0)
                self.assertTrue(host.toggle_pause())
                self.assertTrue(host.paused())
                self.assertTrue(host.toggle_pause())
                self.assertFalse(host.paused())
                self.assertEqual(host.adjust_volume(5), 105)
                self.assertTrue(host.toggle_mute())
                self.assertTrue(host.cycle_subtitles())
                deadline = time.monotonic() + 6.0
                while time.monotonic() < deadline and host.end_reason() != "eof":
                    time.sleep(0.05)
                self.assertEqual(host.end_reason(), "eof")
                ipc_path = host.ipc_path
                host.stop_media()
                missing = playback.PlaybackMedia(
                    kind="movie", title="Missing", source=str(Path(td) / "missing.mp4"),
                    start_position=0.0, duration=10.0,
                )
                self.assertTrue(host.load(missing, overlay="ERR"))
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline and host.end_reason() != "error":
                    time.sleep(0.05)
                self.assertEqual(host.end_reason(), "error")
                self.assertTrue(host.error)
                host.close()
                self.assertFalse(host.alive())
                self.assertFalse(os.path.exists(ipc_path))
            finally:
                host.close()


if __name__ == "__main__":
    unittest.main()
