# Midnight Elite graphical development and acceptance environment

Date: 2026-12-29
Branch: `feature/mattflix-v2.7-midnight-elite`
Separate worktree: `/home/matt/CatFlix-midnight-elite`
Base commit: `532d2f8` (`Build Midnight Elite Qt schedule guide`); the sandbox
launcher, test and this document are local uncommitted changes in the worktree

This environment is separate from the unified development checkout
(`/home/matt/CatFlix-consolidation`) and the production release
(`/home/matt/CatFlix-release-v2.5`). It does not change the physical console,
tty4, XRDP, VulnWatch, the R510 or boot/systemd configuration.

## Dependency inspection (read-only)

| Component | Status | Detail |
| --- | --- | --- |
| Python virtual environments | Available | Python 3.14.7; `python3-venv` 3.14.7-3; local `.venv` created with `--system-site-packages` |
| PyQt6 | Available | `python3-pyqt6` 6.11.0-4; import works in `.venv` (PyQt6 6.11.0, Qt 6.11.2) |
| Qt multimedia support | **Partial / missing Python binding** | Qt6 C++ libraries `libqt6multimedia6` and `libqt6multimediawidgets6` 6.11.2-3 and `qml6-module-qtmultimedia` 6.11.2-3 are installed; `python3-pyqt6.qtmultimedia` is not installed and `from PyQt6 import QtMultimedia` fails |
| Native mpv | Available | `/usr/bin/mpv` 0.42.0-3 |
| libmpv | **Missing** | No `libmpv` shared library found; `libmpv2` 0.42.0-3 is available in apt |
| FFmpeg | Available | `/usr/bin/ffmpeg` 9.1-3+b1 and `/usr/bin/ffprobe` |
| Xvfb | Available | `/usr/bin/Xvfb` 2:21.1.24-1; `xvfb-run` is also installed |
| Physical Xorg display `:0` | Available (not used by default) | Xorg `:0 -seat seat0 -auth /var/run/lightdm/root/:0 -nolisten tcp vt7`; `/tmp/.X11-unix/X0` exists; `xdpyinfo -display :0` succeeds; `/home/matt/.Xauthority` exists; active VT is tty7 |
| Screenshot tools | Available | ImageMagick 7.1.2-31 `/usr/bin/import`, `/usr/bin/xwd`, `/usr/bin/xdotool`, `/usr/bin/xauth` |

Read-only service check at inspection time: `xrdp.service`,
`xrdp-sesman.service` and `catflix-viewport.service` were active;
`mattflix-tty4.service` was inactive. No service or production file was
changed. The production checkout remained clean at `6af8f27` (detached HEAD).
No R510 connection or remote decoder was started.

## Missing dependencies and exact owner-approved commands

No system package was installed. The current Qt widgets prototype runs with
PyQt6 alone; QtMultimedia and libmpv are missing for embedded video work.

For owner approval:

```bash
sudo apt-get update
sudo apt-get install -y python3-pyqt6.qtmultimedia libmpv2
```

Optional development packages, only if C or Python libmpv bindings are needed:

```bash
sudo apt-get install -y libmpv-dev python3-mpv
```

After approval, rerun the read-only check:

```bash
cd /home/matt/CatFlix-midnight-elite
scripts/midnight-elite-sandbox --check
```

## Isolation design

`scripts/midnight-elite-sandbox` starts the Qt app from this worktree only.
For every launch it creates a private temporary sandbox under
`/tmp/midnight-elite-sandbox-*` (unless `--sandbox-dir` is given):

- `home/`, `config/`, `state/`, `cache/` replace the owner's real config and
  state. The launcher clears inherited `CATFLIX_*` and `MATTFLIX_*` variables.
- `runtime/instance.lock`, `runtime/spotlight.lock`,
  `runtime/quicklaunch.lock` and `runtime/launcher.lock` are private runtime
  locks. The production files under `/run/user/1000/catflix-*.lock` are never
  used.
- `CATFLIX_STATE_FILE`, `CATFLIX_MPV_IPC_DIR`, cinema state/cache, YouTube
  state/config and news cache all point inside the sandbox.
- Synthetic/offline data is the default: `CATFLIX_CINEMA_TEST_SOURCE=1`, an
  empty local cinema directory, `CATFLIX_NEWS_OFFLINE=1`,
  `CATFLIX_AVIATION_OFFLINE=1`, `CATFLIX_YOUTUBE_TEST_FIXTURE=1`,
  `CATFLIX_DISABLE_SPOTLIGHT=1`, `CATFLIX_DISABLE_BATTERY=1`, and the app runs
  with `--fixture`. It does not read owner media, credentials or R510 state.
- The default display is a private Xvfb server (`1280x720x24`, TCP disabled)
  on a free display number. The physical Xorg `:0` is used only when the
  owner passes `--display :0`.
- The launcher holds an exclusive lock on its sandbox and stops only its own
  child app and its own Xvfb. It never calls `systemctl`, `chvt`, the
  production launcher or `scripts/catflix-player-vt`.
- Automatic temp sandboxes are removed on exit. `--keep-sandbox` keeps one for
  inspection. An explicit `--sandbox-dir` is kept.

## Launch Midnight Elite independently

Run all commands from the separate worktree:

```bash
cd /home/matt/CatFlix-midnight-elite
scripts/midnight-elite-sandbox --check
```

Owner-visible acceptance on the physical Xorg desktop (`:0`), windowed by
default so it does not take over the display or tty4:

```bash
scripts/midnight-elite-sandbox --display :0 --section live
```

Use `--fullscreen` only if you explicitly want a fullscreen Qt window on
`:0`. The app's `Esc` key is Back, not Quit. Close the window with the window
manager or press `Ctrl+C` in the launching terminal to exit.

Headless Xvfb run (useful for startup checks; no visible window):

```bash
scripts/midnight-elite-sandbox --section live --overlay guide
```

Show the isolated paths and planned command without launching:

```bash
scripts/midnight-elite-sandbox --print-env
scripts/midnight-elite-sandbox --print-env --json
```

Useful app options: `--section live|movies|series|youtube|stories|news|myday|vulnwatch|settings|screensavers`,
`--overlay guide|keyboard|remotes|screensaver|playback`, `--query TEXT`,
`--focus N`, `--fixture` (default), `--no-fixture`, `--width W --height H`.
The launcher passes `--windowed` unless `--fullscreen` is given.

## Capture screenshots

The sandbox uses the app's built-in Qt screenshot capture on a private Xvfb
display. This does not open a window on `:0`:

```bash
scripts/midnight-elite-sandbox --screenshot /tmp/midnight-elite-live.png --section live
scripts/midnight-elite-sandbox --screenshot /tmp/midnight-elite-guide.png --section live --overlay guide
scripts/midnight-elite-sandbox --screenshot /tmp/midnight-elite-movies.png --section movies
scripts/midnight-elite-sandbox --screenshot /tmp/midnight-elite-youtube.png --section youtube --fixture
scripts/midnight-elite-sandbox --screenshot /tmp/midnight-elite-1080.png --section live --width 1920 --height 1080
```

Each command prints `screenshot: PATH (N bytes)` and exits. To capture the
whole X display externally while an interactive run is visible, the
installed tools are:

```bash
import -display :0 -window root /tmp/midnight-elite-desktop.png
xwd -display :0 -root -out /tmp/midnight-elite-desktop.xwd
```

Prefer the built-in `--screenshot` capture for a clean app-only image; an
external root capture may include other desktop windows.

## Return to production

1. Close the Midnight Elite window, or press `Ctrl+C` in the launching
   terminal. The launcher stops only its own child process and Xvfb and removes
   its temp sandbox.
2. Production was never stopped. Use the existing production launcher for
   `/home/matt/CatFlix-release-v2.5` if tty4 is not showing production.
3. On the physical keyboard, use `Ctrl+Alt+F4` to return to the tty4 console
   if that is the production display; the launcher does not switch VTs.
4. Optional read-only check that preserved services are still running:

```bash
systemctl is-active xrdp.service xrdp-sesman.service catflix-viewport.service
```

Do not restart XRDP, MattFlix, VulnWatch or R510 services for this sandbox.

## Verification and limits

Verified in this worktree:

- `scripts/midnight-elite-sandbox --check` and `--check --json`.
- Isolated environment and lock path inspection with `--print-env --json`.
- Qt screenshot capture on private Xvfb with isolated state and locks
  (`tests/test_midnight_elite_sandbox.py`).
- Focused Midnight regression tests.

Not verified here:

- Interactive launch on physical Xorg `:0` was not performed, to avoid
  touching the owner's active desktop. The owner should run the visible
  command above.
- QtMultimedia and libmpv remain unavailable until the owner approves the apt
  commands. Embedded Qt video and libmpv playback were not tested.
- Real R510 media, live streams, audio output and physical monitor/tty4/touch
  behavior were not tested.
