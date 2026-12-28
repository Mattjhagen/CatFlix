#!/usr/bin/env python3
"""Benchmark Eco, Balanced and Smooth profiles at 120x40 for >=60s each.

Runs real MattFlix processes inside a 120x40 PTY, samples /proc for CPU/RSS,
sends HUD-toggle keys to exercise input responsiveness, and exits with q so
MattFlix writes its own frame-pacing stats JSON.
"""

from __future__ import annotations

import fcntl
import json
import os
import pty
import select
import struct
import subprocess
import sys
import termios
import time
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATFLIX_PY = os.path.join(ROOT, "catflix.py")
COLS, ROWS = 120, 40
DURATION = 62.0


def read_proc(pid: int) -> Optional[Dict[str, int]]:
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8") as handle:
            stat = handle.read()
        rest = stat[stat.rfind(")") + 2:].split()
        utime, stime = int(rest[11]), int(rest[12])
        rss = hwm = 0
        with open(f"/proc/{pid}/status", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1])
                elif line.startswith("VmHWM:"):
                    hwm = int(line.split()[1])
        return {"ticks": utime + stime, "rss_kb": rss, "hwm_kb": hwm}
    except (OSError, ValueError, IndexError):
        return None


def drain(fd: int) -> None:
    while True:
        ready, _, _ = select.select([fd], [], [], 0)
        if not ready:
            break
        try:
            chunk = os.read(fd, 65536)
        except OSError:
            break
        if not chunk:
            break


def benchmark_env(stats_path: str, state_path: str) -> Dict[str, str]:
    """Environment that guarantees benchmark children never touch hardware."""
    env = dict(os.environ)
    env.update({
        "TERM": "xterm-256color",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "CATFLIX_STATS_FILE": stats_path,
        "CATFLIX_STATE_FILE": state_path,
        "CATFLIX_DISABLE_SPOTLIGHT": "1",
        "CATFLIX_DISABLE_BATTERY": "1",
    })
    return env


def benchmark_command(profile: str, channel: str, open_guide: bool = False) -> List[str]:
    cmd = [
        sys.executable, CATFLIX_PY, "--channel", channel, "--no-logo",
        "--no-spotlight", "--mode", profile, "--seed", "5", "--duration", "0",
    ]
    if open_guide:
        cmd.append("--news-offline")
    return cmd


def run_profile(
    profile: str, channel: str, duration: float,
    cols: int = COLS, rows: int = ROWS, open_guide: bool = False,
) -> Dict[str, Any]:
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    stats_path = f"/tmp/catflix-bench-{profile}-{os.getpid()}.json"
    state_path = f"/tmp/catflix-bench-state-{os.getpid()}.json"
    for cleanup_path in (stats_path, state_path):
        try:
            os.unlink(cleanup_path)
        except OSError:
            pass
    env = benchmark_env(stats_path, state_path)
    cmd = benchmark_command(profile, channel, open_guide=open_guide)
    started = time.monotonic()
    proc: Optional[subprocess.Popen] = None
    samples: List[Dict[str, int]] = []
    hz = os.sysconf("SC_CLK_TCK")
    try:
        proc = subprocess.Popen(
            cmd, stdin=slave, stdout=slave, stderr=slave, env=env,
            cwd=ROOT, start_new_session=True, close_fds=True,
        )
        os.close(slave)
        slave = -1
        os.set_blocking(master, False)
        key_times = () if open_guide else (15.0, 35.0)
        keys_sent = 0
        guide_opened = not open_guide
        sample_next = 0.0
        while True:
            now = time.monotonic()
            elapsed = now - started
            drain(master)
            if proc.poll() is not None:
                break
            if elapsed >= duration:
                break
            if not guide_opened and elapsed >= 0.8:
                # Right arrow opens the real full-screen guide.
                try:
                    os.write(master, b"\x1bOC")
                except OSError:
                    pass
                guide_opened = True
            if keys_sent < len(key_times) and elapsed >= key_times[keys_sent]:
                try:
                    os.write(master, b"h")
                except OSError:
                    pass
                keys_sent += 1
            if now >= sample_next:
                data = read_proc(proc.pid)
                if data is not None:
                    samples.append(data)
                sample_next = now + 0.25
            time.sleep(0.02)
        # Ask MattFlix to exit cleanly and let it restore the terminal / write stats.
        try:
            os.write(master, b"q")
        except OSError:
            pass
        deadline = time.monotonic() + 5.0
        while proc.poll() is None and time.monotonic() < deadline:
            drain(master)
            time.sleep(0.02)
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
        try:
            drain(master)
        except Exception:
            pass
        try:
            os.close(master)
        except OSError:
            pass
        if slave >= 0:
            try:
                os.close(slave)
            except OSError:
                pass
    elapsed = time.monotonic() - started
    total_ticks = samples[-1]["ticks"] if samples else 0
    max_rss = max((s["rss_kb"] for s in samples), default=0)
    max_hwm = max((s["hwm_kb"] for s in samples), default=0)
    external_cpu = (100.0 * total_ticks / hz / elapsed) if elapsed > 0 else 0.0
    stats: Dict[str, Any] = {}
    try:
        with open(stats_path, "r", encoding="utf-8") as handle:
            stats = json.load(handle)
    except (OSError, ValueError):
        pass
    for cleanup_path in (stats_path, state_path):
        try:
            os.unlink(cleanup_path)
        except OSError:
            pass
    return {
        "profile_requested": profile,
        "channel": channel,
        "open_guide": bool(open_guide),
        "terminal": f"{cols}x{rows}",
        "elapsed_seconds": round(elapsed, 2),
        "exit_code": proc.returncode if proc is not None else None,
        "external_cpu_percent": round(external_cpu, 2),
        "peak_rss_kb": max_rss,
        "peak_vmhwm_kb": max_hwm,
        "stats": stats,
    }


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    channel = "fireplace"
    if "--channel" in args:
        idx = args.index("--channel")
        channel = args[idx + 1]
    duration = DURATION
    if "--duration" in args:
        idx = args.index("--duration")
        duration = float(args[idx + 1])
    cols, rows = COLS, ROWS
    if "--cols" in args:
        cols = int(args[args.index("--cols") + 1])
    if "--rows" in args:
        rows = int(args[args.index("--rows") + 1])
    open_guide = "--open-guide" in args
    profiles = ["eco", "balanced", "smooth"]
    if "--profile" in args:
        profiles = [args[args.index("--profile") + 1]]
    out_path = "/tmp/catflix-v21-benchmark.json"
    if "--out" in args:
        idx = args.index("--out")
        out_path = args[idx + 1]
    results = []
    for profile in profiles:
        result = run_profile(profile, channel, duration, cols=cols, rows=rows, open_guide=open_guide)
        results.append(result)
        print(json.dumps(result, sort_keys=True), flush=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(results, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(f"Wrote {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
