#!/usr/bin/env python3
"""Benchmark MattFlix Cinema's synthetic playback pipeline at 80x30 Eco FPS.

This measures the real CinemaChannel + AsciiRenderer loop using original
synthetic footage only: CPU time, peak/current RSS, rendered FPS, subtitle
clock/cue coverage and close/restart channel-switch latency.  It makes no
network or R510 SSH connections; the R510 network/library benchmark is a
separate owner-approved test.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from channels.cinema import CinemaChannel
from cinema import CinemaLibrary, CinemaService
from engine import Frame


def rss_kb() -> int:
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return 0


def make_service(base: str) -> CinemaService:
    lib = CinemaLibrary(
        env={}, state_dir=base, cache_dir=os.path.join(base, "cache"), synthetic=True,
    )
    return CinemaService(lib)


def wait_live(channel: CinemaChannel, frame: Frame, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        channel.update(0.01)
        frame.clear()
        channel.draw(frame)
        if channel.player_state == "live" and channel._player is not None and channel._player.latest_frame is not None:
            return True
        time.sleep(0.005)
    return False


def benchmark(duration: float, fps: int, width: int, height: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="catflix-cinema-bench-") as td:
        service = make_service(td)
        channel = CinemaChannel("cinema", width, height, service=service)
        frame = Frame(width, height)
        # On-demand playback keeps the synthetic benchmark deterministic even
        # when wall-clock broadcast time is in an intermission/bumper block.
        channel.start_on_demand("synthetic-signal", from_beginning=True)
        channel.draw(frame)
        if not wait_live(channel, frame, 2.0):
            raise RuntimeError("synthetic cinema channel did not reach live state")
        base = channel._base_position
        started_wall = time.monotonic()
        started_cpu = time.process_time()
        first = time.monotonic()
        next_tick = first
        frames = 0
        deviations = []
        cue_samples = 0
        cue_hits = 0
        render_ms = []
        while time.monotonic() - first < duration:
            channel.update(0.02)
            frame.clear()
            t0 = time.monotonic()
            channel.draw(frame)
            render_ms.append((time.monotonic() - t0) * 1000.0)
            frames += 1
            expected = base + max(0.0, time.monotonic() - first)
            if channel._latest is not None:
                deviations.append(abs(channel.video_position - expected))
                cue_samples += 1
                if channel.caption_manager.active_cue(channel.video_time) is not None:
                    cue_hits += 1
            next_tick += 1.0 / max(1, fps)
            delay = next_tick - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        elapsed = max(0.0001, time.monotonic() - started_wall)
        cpu = max(0.0, time.process_time() - started_cpu)
        rss = rss_kb()
        actual_fps = frames / elapsed
        result = {
            "mode": "synthetic_local_on_demand",
            "terminal": f"{width}x{height}",
            "target_fps": fps,
            "duration_seconds": round(elapsed, 3),
            "frames": frames,
            "actual_fps": round(actual_fps, 2),
            "cpu_seconds": round(cpu, 3),
            "cpu_percent_of_one_core": round(100.0 * cpu / elapsed, 2),
            "rss_kb": rss,
            "rss_mb": round(rss / 1024.0, 1),
            "render_ms_avg": round(sum(render_ms) / max(1, len(render_ms)), 2),
            "render_ms_max": round(max(render_ms) if render_ms else 0.0, 2),
            "subtitle_sync_max_deviation_ms": round((max(deviations) if deviations else 0.0) * 1000.0, 1),
            "subtitle_sync_avg_deviation_ms": round((sum(deviations) / len(deviations) if deviations else 0.0) * 1000.0, 1),
            "subtitle_cue_coverage": f"{cue_hits}/{cue_samples}",
            "external_network_bytes": 0,
            "r510_ssh_requests": 0,
            "network_note": "Synthetic footage only: no sockets, no SSH, no R510 access. Real R510 network usage requires separate owner approval.",
            "active_decoder": channel.player_state,
        }
        channel.close()

        # Switch test: close an old synthetic movie channel, open a new one and
        # time until the first live frame is available (on-demand start).
        switch_times = []
        for _ in range(5):
            t0 = time.monotonic()
            ch = CinemaChannel("cinema", width, height, service=service)
            ch.start_on_demand("synthetic-signal", from_beginning=True)
            f2 = Frame(width, height)
            ch.draw(f2)
            wait_live(ch, f2, 2.0)
            switch_times.append(time.monotonic() - t0)
            ch.close()
        result["channel_switch_avg_ms"] = round(sum(switch_times) / len(switch_times) * 1000.0, 1)
        result["channel_switch_max_ms"] = round(max(switch_times) * 1000.0, 1)
        result["switch_note"] = "Close previous channel + start new synthetic movie channel + first live frame."
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=float, default=5.0, help="Playback sample duration in seconds")
    parser.add_argument("--fps", type=int, default=12, help="Eco target FPS (8-12 recommended)")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    args = parser.parse_args()
    result = benchmark(max(1.0, args.duration), max(1, min(30, args.fps)), 80, 30)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print("MattFlix Cinema benchmark (synthetic footage, 80x30 Eco)")
        for key in (
            "target_fps", "actual_fps", "cpu_percent_of_one_core", "cpu_seconds",
            "rss_mb", "render_ms_avg", "render_ms_max",
            "subtitle_sync_max_deviation_ms", "subtitle_sync_avg_deviation_ms",
            "subtitle_cue_coverage", "external_network_bytes", "r510_ssh_requests",
            "channel_switch_avg_ms", "channel_switch_max_ms", "network_note", "switch_note",
        ):
            print(f"  {key}: {result[key]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
