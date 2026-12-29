#!/usr/bin/env python3
"""Benchmark MattFlix 2.7 graphical frontend candidates on this Kali host.

Measures startup time, resident/PSS memory, idle CPU and channel-switch latency
for:

  * existing terminal curses Home screen (lightweight mode baseline)
  * tkinter minimal fullscreen window
  * PyQt6 minimal fullscreen window (Qt/PySide6 candidate)
  * Pygame SDL2 minimal fullscreen window (SDL candidate)
  * Chromium kiosk local web minimal page (local web candidate)
  * MattFlix 2.7 PyQt6 prototype (Eco and Smooth modes)
  * Prototype state and paint channel-switch latency
  * Existing native mpv host loadfile -> playback-restart latency

Everything runs under an isolated Xvfb display with temporary files.  No
production service, R510 resource, user browser profile or private config is
changed.  PySide6 is checked for importability; PyQt6 represents the Qt option
when the optional PySide6 QtWidgets bindings are not installed.
"""

from __future__ import annotations

import argparse
import json
import os
import pty
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent


def _free_display() -> str:
    for number in range(90, 120):
        if not os.path.exists(f"/tmp/.X11-unix/X{number}"):
            return f":{number}"
    raise RuntimeError("no free X display number")


def _proc_tree(root_pid: int) -> List[int]:
    pids = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid in list(pids):
            try:
                children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
            except OSError:
                continue
            for child in children:
                try:
                    child_pid = int(child)
                except ValueError:
                    continue
                if child_pid not in pids:
                    pids.add(child_pid)
                    changed = True
    return sorted(pids)


def _proc_sample(root_pid: int) -> Dict[str, float]:
    rss_kb = 0
    pss_kb = 0
    cpu_ticks = 0
    for pid in _proc_tree(root_pid):
        try:
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    rss_kb += int(line.split()[1])
                    break
            if Path(f"/proc/{pid}/smaps_rollup").exists():
                for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
                    if line.startswith("Pss:"):
                        pss_kb += int(line.split()[1])
                        break
            stat = Path(f"/proc/{pid}/stat").read_text().split()
            cpu_ticks += int(stat[13]) + int(stat[14])
        except (OSError, ValueError, IndexError):
            continue
    return {"rss_mb": rss_kb / 1024.0, "pss_mb": pss_kb / 1024.0, "cpu_ticks": float(cpu_ticks)}


def _wait_window(name: str, env: Dict[str, str], timeout: float = 10.0) -> float:
    start = time.monotonic()
    deadline = start + timeout
    while time.monotonic() < deadline:
        proc = subprocess.run(
            ["xdotool", "search", "--onlyvisible", "--name", name],
            env=env, capture_output=True, text=True, timeout=3,
        )
        if proc.stdout.strip():
            return (time.monotonic() - start) * 1000.0
        time.sleep(0.03)
    raise RuntimeError(f"window '{name}' did not become visible within {timeout:.0f}s")


def _kill_group(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (OSError, ProcessLookupError):
        try:
            proc.terminate()
        except OSError:
            pass
    try:
        proc.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            proc.kill()
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass


def _measure_gui(
    name: str,
    argv: List[str],
    env: Dict[str, str],
    window_name: str,
    *,
    settle: float = 1.2,
    sample_seconds: float = 3.0,
    cwd: Path = ROOT,
) -> Dict[str, Any]:
    started = time.monotonic()
    proc = subprocess.Popen(
        argv, cwd=str(cwd), env=env, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True,
    )
    result: Dict[str, Any] = {"name": name, "available": True}
    try:
        try:
            result["startup_ms"] = round(_wait_window(window_name, env, timeout=12.0), 1)
        except Exception as exc:
            result["startup_ms"] = None
            result["window_error"] = str(exc)
        time.sleep(settle)
        if proc.poll() is not None:
            result["alive"] = False
            result["error"] = f"process exited early ({proc.returncode})"
            return result
        first = _proc_sample(proc.pid)
        t1 = time.monotonic()
        time.sleep(sample_seconds)
        second = _proc_sample(proc.pid)
        t2 = time.monotonic()
        hz = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        elapsed = max(0.001, t2 - t1)
        result.update({
            "alive": proc.poll() is None,
            "rss_mb": round(second["rss_mb"], 1),
            "pss_mb": round(second["pss_mb"], 1),
            "cpu_pct": round((second["cpu_ticks"] - first["cpu_ticks"]) / hz / elapsed * 100.0, 2),
            "processes": len(_proc_tree(proc.pid)),
        })
    finally:
        _kill_group(proc)
    return result


def _write_tk_script(path: Path) -> None:
    path.write_text(
        "import tkinter as tk\n"
        "root = tk.Tk()\n"
        "root.title('MattFlix 2.7 Tk Benchmark')\n"
        "root.configure(bg='black')\n"
        "root.attributes('-fullscreen', True)\n"
        "tk.Label(root, text='MATTFLIX 2.7', fg='#E7AD58', bg='black', font=('DejaVu Sans', 56, 'bold')).pack(expand=True)\n"
        "root.mainloop()\n",
        encoding="utf-8",
    )


def _write_qt_script(path: Path) -> None:
    path.write_text(
        "import sys\n"
        "from PyQt6.QtWidgets import QApplication, QLabel\n"
        "from PyQt6.QtCore import Qt\n"
        "app = QApplication(sys.argv)\n"
        "w = QLabel('MATTFLIX 2.7')\n"
        "w.setWindowTitle('MattFlix 2.7 Qt Benchmark')\n"
        "w.setAlignment(Qt.AlignmentFlag.AlignCenter)\n"
        "w.setStyleSheet('background:#000000; color:#E7AD58; font-size:64px; font-weight:bold;')\n"
        "w.setWindowFlags(Qt.WindowType.FramelessWindowHint)\n"
        "w.showFullScreen()\n"
        "app.exec()\n",
        encoding="utf-8",
    )


def _write_pygame_script(path: Path) -> None:
    path.write_text(
        "import os, sys\n"
        "os.environ.setdefault('SDL_VIDEODRIVER', 'x11')\n"
        "import pygame\n"
        "pygame.init()\n"
        "screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)\n"
        "pygame.display.set_caption('MattFlix 2.7 SDL Benchmark')\n"
        "font = pygame.font.SysFont('DejaVu Sans', 64, bold=True)\n"
        "clock = pygame.time.Clock()\n"
        "running = True\n"
        "while running:\n"
        "    for event in pygame.event.get():\n"
        "        if event.type == pygame.QUIT:\n"
        "            running = False\n"
        "        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:\n"
        "            running = False\n"
        "    screen.fill((0, 0, 0))\n"
        "    text = font.render('MATTFLIX 2.7', True, (231, 173, 88))\n"
        "    screen.blit(text, text.get_rect(center=screen.get_rect().center))\n"
        "    pygame.display.flip()\n"
        "    clock.tick(10)\n",
        encoding="utf-8",
    )


def _write_web_page(path: Path) -> None:
    path.write_text(
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<title>MattFlix 2.7 Web Benchmark</title>"
        "<style>html,body{margin:0;height:100%;background:#000;color:#fff;font-family:sans-serif}"
        ".t{height:100vh;display:flex;align-items:center;justify-content:center;"
        "color:#E7AD58;font-size:72px;font-weight:700}</style></head>"
        "<body><div class='t'>MATTFLIX 2.7</div></body></html>",
        encoding="utf-8",
    )


def _measure_terminal(env: Dict[str, str], temp_dir: Path) -> Dict[str, Any]:
    master, slave = pty.openpty()
    term_env = dict(env)
    term_env.update({
        "TERM": "xterm-256color",
        "CATFLIX_INSTANCE_LOCK_FILE": str(temp_dir / "terminal-instance.lock"),
        "CATFLIX_QUICKLAUNCH_LOCK_FILE": str(temp_dir / "terminal-quicklaunch.lock"),
        "CATFLIX_SPOTLIGHT_LOCK_FILE": str(temp_dir / "terminal-spotlight.lock"),
        "CATFLIX_DISABLE_SPOTLIGHT": "1",
        "CATFLIX_DISABLE_BATTERY": "1",
    })
    started = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, "catflix.py", "--no-logo", "--mode", "eco", "--startup", "home", "--news-offline"],
        cwd=str(ROOT), env=term_env, stdin=slave, stdout=slave, stderr=slave,
        close_fds=True, start_new_session=True,
    )
    os.close(slave)
    result: Dict[str, Any] = {"name": "terminal-curses-home", "available": True}
    first_output_ms: Optional[float] = None
    try:
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.05)
            if ready:
                try:
                    data = os.read(master, 65536)
                except OSError:
                    data = b""
                if data:
                    first_output_ms = (time.monotonic() - started) * 1000.0
                    break
            if proc.poll() is not None:
                break
        result["startup_ms"] = round(first_output_ms, 1) if first_output_ms is not None else None
        time.sleep(2.0)
        if proc.poll() is not None:
            result.update({"alive": False, "error": f"process exited early ({proc.returncode})"})
            return result
        first = _proc_sample(proc.pid)
        t1 = time.monotonic()
        time.sleep(3.0)
        second = _proc_sample(proc.pid)
        t2 = time.monotonic()
        hz = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        result.update({
            "alive": proc.poll() is None,
            "rss_mb": round(second["rss_mb"], 1),
            "pss_mb": round(second["pss_mb"], 1),
            "cpu_pct": round((second["cpu_ticks"] - first["cpu_ticks"]) / hz / max(0.001, t2 - t1) * 100.0, 2),
            "processes": len(_proc_tree(proc.pid)),
        })
    finally:
        _kill_group(proc)
        os.close(master)
    return result


def _prototype_latency_helper() -> str:
    return r'''
import json, sys, tempfile, time
from pathlib import Path
from PyQt6.QtWidgets import QApplication
from youtube_service import YouTubeService
from v27_state import PrototypeState
from v27_qt import PrototypeWindow

app = QApplication([sys.argv[0]])
temp = Path(tempfile.mkdtemp(prefix="catflix-v27-latency-"))
youtube = YouTubeService(fixture=True, config_dir=str(temp), state_dir=str(temp / "state"),
    config_path=str(temp / "youtube.json"), token_path=str(temp / "state" / "token.json"),
    bookmarks_path=str(temp / "state" / "bookmarks.json"))
state = PrototypeState(youtube=youtube)
window = PrototypeWindow(state)
window.resize(1280, 720)
window.show()
end = time.monotonic() + 0.4
while time.monotonic() < end:
    app.processEvents()
    time.sleep(0.01)

# State-only channel switch latency (no paint).
state.key("select")  # enter live playback overlay
count = 500
t0 = time.perf_counter()
for _ in range(count):
    state.key("channel_up")
state_ms = (time.perf_counter() - t0) * 1000.0 / count

# Prototype channel switch including synchronous full-window repaint.
samples = []
for _ in range(40):
    start = time.perf_counter()
    state.key("channel_up")
    window.repaint()
    app.processEvents()
    samples.append((time.perf_counter() - start) * 1000.0)
samples.sort()
ui_ms = sum(samples) / len(samples)
p95_ms = samples[int(len(samples) * 0.95) - 1]

# Navigation/paint latency inside the Live TV browser (list + mini preview).
state.key("back")
samples_browser = []
for _ in range(40):
    start = time.perf_counter()
    state.key("down")
    window.repaint()
    app.processEvents()
    samples_browser.append((time.perf_counter() - start) * 1000.0)
browser_ms = sum(samples_browser) / len(samples_browser)
window.close()
print(json.dumps({
    "state_switch_ms": round(state_ms, 3),
    "ui_channel_switch_ms": round(ui_ms, 2),
    "ui_channel_switch_p95_ms": round(p95_ms, 2),
    "ui_browser_move_ms": round(browser_ms, 2),
}))
'''


def _mpv_latency_helper() -> str:
    return r'''
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import playback

result = {"available": False}
td = tempfile.mkdtemp(prefix="catflix-v27-mpv-latency-")
try:
    if not shutil.which("mpv") or not shutil.which("ffmpeg"):
        print(json.dumps({"mpv_switch_ms": None, "mpv_error": "mpv or ffmpeg missing"}))
        sys.exit(0)
    result["available"] = True
    clip_a = Path(td) / "channel-a.mp4"
    clip_b = Path(td) / "channel-b.mp4"
    for clip, color, freq in ((clip_a, "black", 440), (clip_b, "gray", 660)):
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
            "-i", f"color=c={color}:s=160x90:d=4.0", "-f", "lavfi",
            "-i", f"sine=frequency={freq}:duration=4.0", "-c:v", "libx264",
            "-preset", "ultrafast", "-tune", "zerolatency", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(clip),
        ], check=True, timeout=30)
    wrapper = Path(td) / "mpv-x11-nullaudio"
    wrapper.write_text("#!/bin/sh\nexec /usr/bin/mpv --vo=x11 --ao=null \"$@\"\n", encoding="utf-8")
    wrapper.chmod(0o755)
    socket_dir = Path(td) / "x11"
    socket_dir.mkdir()
    display = os.environ.get("DISPLAY", ":99")
    number = display.lstrip(":").split(".", 1)[0]
    (socket_dir / f"X{number}").write_text("", encoding="utf-8")
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "CATFLIX_MPV_BIN": str(wrapper),
        "DISPLAY": display,
        "CATFLIX_X11_SOCKET_DIR": str(socket_dir),
        "XDG_RUNTIME_DIR": td,
    }
    avail = playback.detect_player("mpv", env=env, socket_dir=str(socket_dir))
    if not avail.available:
        print(json.dumps({"mpv_switch_ms": None, "mpv_error": avail.reason}))
        sys.exit(0)
    host = playback.MpvHost(env=env, availability=avail, socket_dir=str(socket_dir))
    try:
        if not host.start():
            raise RuntimeError(host.error or "mpv host failed to start")
        media_a = playback.PlaybackMedia(kind="movie", title="Channel A", source=str(clip_a), start_position=0.0, duration=4.0)
        media_b = playback.PlaybackMedia(kind="movie", title="Channel B", source=str(clip_b), start_position=0.0, duration=4.0)
        if not host.load(media_a, overlay="A"):
            raise RuntimeError(host.error or "warm load failed")
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline and not host._file_loaded:
            host.drain_events()
            time.sleep(0.01)
        if not host._file_loaded:
            raise RuntimeError("warm load timeout")
        samples = []
        for index in range(6):
            media = media_b if index % 2 == 0 else media_a
            host.drain_events()
            start = time.perf_counter()
            if not host.load(media, overlay=f"CH {index + 2}"):
                raise RuntimeError(host.error or "switch load failed")
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline and not host._file_loaded:
                host.drain_events()
                time.sleep(0.005)
            if not host._file_loaded:
                raise RuntimeError("switch load timeout")
            samples.append((time.perf_counter() - start) * 1000.0)
        samples.sort()
        print(json.dumps({
            "mpv_switch_ms": round(sum(samples) / len(samples), 1),
            "mpv_switch_p95_ms": round(samples[int(len(samples) * 0.95) - 1], 1),
            "mpv_note": "mpv loadfile to file-loaded/playback-restart, synthetic 160x90 H.264, Xvfb X11, null audio",
        }))
    finally:
        host.close()
except Exception as exc:
    print(json.dumps({"mpv_switch_ms": None, "mpv_error": f"{type(exc).__name__}: {exc}"}))
'''


def _run_helper(script_text: str, env: Dict[str, str], timeout: float = 35.0) -> Dict[str, Any]:
    try:
        proc = subprocess.run(
            [sys.executable, "-c", script_text], cwd=str(ROOT), env=env,
            capture_output=True, text=True, timeout=timeout,
        )
        for line in reversed(proc.stdout.strip().splitlines()):
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    return parsed
            except ValueError:
                continue
        return {"error": (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[-300:]}
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}


def _environment() -> Dict[str, Any]:
    def version(argv: List[str]) -> str:
        try:
            proc = subprocess.run(argv, capture_output=True, text=True, timeout=5)
            return (proc.stdout or proc.stderr).strip().splitlines()[0][:120]
        except Exception:
            return "unknown"

    cpu = "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    mem_gb = 0.0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                mem_gb = round(int(line.split()[1]) / 1024.0 / 1024.0, 2)
                break
    except (OSError, ValueError):
        pass
    modules: Dict[str, str] = {}
    for name in ("PyQt6.QtWidgets", "PySide6.QtWidgets", "PySide6", "pygame", "tkinter", "PyQt5.QtWidgets"):
        try:
            __import__(name)
            modules[name] = "available"
        except Exception as exc:
            modules[name] = f"missing ({type(exc).__name__})"
    packages: Dict[str, str] = {}
    for package in ("python3-pyqt6", "python3-pyside6.qtbase", "python3-pyside6.qtwidgets", "python3-pygame", "python3-tk", "chromium", "mpv"):
        try:
            proc = subprocess.run(
                ["dpkg-query", "-W", "-f=${Status}|${Installed-Size}", package],
                capture_output=True, text=True, timeout=5,
            )
            packages[package] = proc.stdout.strip() or "not installed"
        except Exception:
            packages[package] = "unknown"
    return {
        "cpu": cpu,
        "memory_gb": mem_gb,
        "python": sys.version.split()[0],
        "qt": version([sys.executable, "-c", "from PyQt6.QtCore import QT_VERSION_STR; print(QT_VERSION_STR)"]),
        "chromium": version(["chromium", "--version"]),
        "mpv": version(["mpv", "--version"]),
        "ffmpeg": version(["ffmpeg", "-version"]),
        "x11_display": "Xvfb 1024x768x24",
        "modules": modules,
        "packages": packages,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="MattFlix 2.7 architecture benchmark")
    parser.add_argument("--json", default="", help="Optional path to write the full JSON report")
    parser.add_argument("--sample-seconds", type=float, default=3.0)
    args = parser.parse_args(argv)

    display = _free_display()
    temp_dir = Path(tempfile.mkdtemp(prefix="catflix-v27-benchmark-"))
    xvfb = subprocess.Popen(
        ["Xvfb", display, "-screen", "0", "1024x768x24", "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )
    # Wait for the X socket.
    socket_path = Path(f"/tmp/.X11-unix/X{display.lstrip(':')}")
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and not socket_path.exists():
        time.sleep(0.05)
    base_env = dict(os.environ)
    base_env.update({
        "DISPLAY": display,
        "LANG": "C.UTF-8",
        "QT_QPA_PLATFORM": "xcb",
        "CATFLIX_V27_ECO": "1",
    })
    base_env.pop("QT_QPA_PLATFORMTHEME", None)
    report: Dict[str, Any] = {
        "date": time.strftime("%Y-%m-%d %H:%M:%S"),
        "git_branch": "",
        "environment": _environment(),
        "results": [],
        "latency": {},
    }
    try:
        try:
            report["git_branch"] = subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(ROOT),
                capture_output=True, text=True, timeout=5,
            ).stdout.strip()
        except Exception:
            pass

        tk_script = temp_dir / "tk_app.py"
        qt_script = temp_dir / "qt_app.py"
        pg_script = temp_dir / "pg_app.py"
        html = temp_dir / "index.html"
        _write_tk_script(tk_script)
        _write_qt_script(qt_script)
        _write_pygame_script(pg_script)
        _write_web_page(html)

        results: List[Dict[str, Any]] = []
        results.append(_measure_terminal(base_env, temp_dir))
        results.append(_measure_gui(
            "tkinter-fullscreen", [sys.executable, str(tk_script)], base_env,
            "MattFlix 2.7 Tk Benchmark", sample_seconds=args.sample_seconds,
        ))
        results.append(_measure_gui(
            "pyqt6-fullscreen-minimal", [sys.executable, str(qt_script)], base_env,
            "MattFlix 2.7 Qt Benchmark", sample_seconds=args.sample_seconds,
        ))
        results.append(_measure_gui(
            "pygame-sdl2-fullscreen-minimal", [sys.executable, str(pg_script)], base_env,
            "MattFlix 2.7 SDL Benchmark", sample_seconds=args.sample_seconds,
        ))
        chromium_env = dict(base_env)
        results.append(_measure_gui(
            "chromium-kiosk-local-web-minimal",
            [
                "/usr/bin/chromium", "--kiosk", "--start-fullscreen", "--no-first-run",
                "--no-default-browser-check", "--disable-session-crashed-bubble",
                f"--user-data-dir={temp_dir / 'chromium-profile'}",
                f"--app=file://{html}",
            ],
            chromium_env,
            "MattFlix 2.7 Web Benchmark",
            settle=2.5, sample_seconds=args.sample_seconds,
        ))
        results.append(_measure_gui(
            "pyqt6-prototype-eco",
            [sys.executable, str(ROOT / "v27_prototype.py"), "--section", "live", "--fixture"],
            dict(base_env), "MattFlix 2.7 Prototype",
            settle=1.5, sample_seconds=args.sample_seconds,
        ))
        smooth_env = dict(base_env)
        smooth_env["CATFLIX_V27_ECO"] = "0"
        results.append(_measure_gui(
            "pyqt6-prototype-smooth",
            [sys.executable, str(ROOT / "v27_prototype.py"), "--section", "live", "--fixture"],
            smooth_env, "MattFlix 2.7 Prototype",
            settle=1.5, sample_seconds=args.sample_seconds,
        ))
        report["results"] = results

        # Latency helpers run on the same Xvfb display.
        report["latency"].update(_run_helper(_prototype_latency_helper(), base_env, timeout=40.0))
        report["latency"].update(_run_helper(_mpv_latency_helper(), base_env, timeout=45.0))
    finally:
        _kill_group(xvfb)
        shutil.rmtree(temp_dir, ignore_errors=True)

    print(f"MattFlix 2.7 architecture benchmark — {report['date']} — {report['environment']['cpu']}")
    print(f"{'candidate':<34} {'start ms':>9} {'RSS MB':>8} {'PSS MB':>8} {'CPU %':>7} {'procs':>5}  status")
    for row in report["results"]:
        if not row.get("available", True):
            status = row.get("error", "unavailable")
            print(f"{row['name']:<34} {'-':>9} {'-':>8} {'-':>8} {'-':>7} {'-':>5}  {status}")
            continue
        startup = row.get("startup_ms")
        startup_text = f"{startup:.0f}" if isinstance(startup, (int, float)) else "-"
        rss = row.get("rss_mb")
        pss = row.get("pss_mb")
        cpu = row.get("cpu_pct")
        status = "OK" if row.get("alive") and not row.get("error") else str(row.get("error") or row.get("window_error") or "not running")
        print(
            f"{row['name']:<34} {startup_text:>9} "
            f"{(f'{rss:.1f}' if isinstance(rss, (int, float)) else '-'):>8} "
            f"{(f'{pss:.1f}' if isinstance(pss, (int, float)) else '-'):>8} "
            f"{(f'{cpu:.2f}' if isinstance(cpu, (int, float)) else '-'):>7} "
            f"{row.get('processes', '-'):>5}  {status}"
        )
    latency = report["latency"]
    print("\nLatency (measured on the same Xvfb display):")
    for key in ("state_switch_ms", "ui_channel_switch_ms", "ui_channel_switch_p95_ms", "ui_browser_move_ms", "mpv_switch_ms", "mpv_switch_p95_ms"):
        if key in latency:
            print(f"  {key}: {latency[key]} ms")
    for key in ("mpv_error", "error"):
        if key in latency:
            print(f"  {key}: {latency[key]}")
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nJSON report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
