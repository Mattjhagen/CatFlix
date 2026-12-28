# MattFlix CH 00 VulnWatch Dual Mode Handoff (v2.4)

Branch: `feature/catflix-v2.4-storytelling` in `/home/matt/CatFlix-consolidation`.
No R510 source, services, security settings or tmux sessions were changed. No
merge to `main`, no deployment and no production launcher changes.

## Delivered

- **Mode 1 — Read-only broadcast (`channels/vulnwatch.py`, `vulnwatch.py`)**
  - CH 00 is a real channel (`number=0`, aliases `0`, `00`, `ch0`, `vulnwatch`),
    always the first guide row, and participates in manual circular surfing
    (CH 99 wraps to CH 00). It remains out of `SHUFFLE_KEYS` and automatic
    shuffle.
  - The 80×30-capable ASCII/Unicode screen shows connection state and
    freshness (`R510 CONNECTED`, `STALE`, `OFFLINE`, `NO LIVE DATA`), source,
    actual captured/status lines and an honest offline/stale/unconfigured
    banner. It never invents monitoring results and never forwards keys.
  - `ReadOnlyVulnWatchFeed` refreshes in a daemon background thread only while
    CH 00 is playing or previewed. Sources:
    - fixed non-interactive `ssh -T -o BatchMode=yes -o ConnectTimeout=4
      <host> tmux capture-pane -p -t <session>` (no PTY, no input, bounded
      timeout, fixed validated args);
    - `--vulnwatch-status TEXT`;
    - `--vulnwatch-status-file PATH` (JSON or text).
  - Snapshots strip ANSI/control characters, bound line count/width, retain
    last-good data as STALE on later failure, and report OFFLINE with no fake
    lines if no capture ever succeeded. R510 outages never block MattFlix.
- **Mode 2 — Interactive from the guide (`catflix.py`, `scripts/vulnwatch-catflix`)**
  - Pressing `0` / `--channel 0` or surfing to CH 00 tunes the read-only
    broadcast. Explicit guide Enter or Spotlight select on CH 00 sets
    `return_to_vulnwatch`; the controller prints a brief `VULNWATCH INTERACTIVE
    MODE` indicator and attaches with validated `ssh -t <host> tmux
    attach-session -t <session>` (never `new-session`).
  - After local detach the controller opens local MattFlix with
    `--open-guide --vulnwatch-guide-channel vulnwatch --vulnwatch-interactive-notice 3`,
    so the guide opens on CH 00 with a brief interactive-mode indicator. User
    can select another channel or re-enter interactive mode repeatedly.
- **Remote-only return gesture**
  - Double-press Spotlight Top while interactive SSH owns the terminal is
    intercepted by the Kali controller's grabbed `SpotlightInput`.
  - `_stop_process` sends `SIGTERM` to the local SSH client only; it never
    sends Escape/Ctrl+C/SIGINT to R510 and never stops the remote tmux
    session/monitoring. `TerminalGuard` restores terminal attributes before
    launching MattFlix.
  - Single Top clicks remain delayed by `ClickDecoder` until the double-click
    window expires, then are consumed/dropped in interactive SSH; Middle/Bottom
    are also dropped and never forwarded. QuickLaunch triple-click
    (`quicklaunch.py`) and Bluetooth reconnect/dedupe in `spotlight.py` were
    not changed. Spotlight isolation still fails closed with status 2.
- **CLI/config**: `--vulnwatch-status-file`, `--vulnwatch-host`,
  `--vulnwatch-tmux-session`, `--vulnwatch-guide-channel`,
  `--vulnwatch-interactive-notice`; controller `--tmux-session` (env
  `VULNWATCH_TMUX_SESSION`, default `vulnwatch`). Empty session keeps the
  explicit legacy direct `vulnwatch tui` fallback without safe tmux detach.
- **Tests**: new `tests/test_vulnwatch_dual_v24.py` covers feed commands/
  sanitisation/staleness/outage/timeout/status-file/background cleanup,
  80×30 ASCII channel rendering, read-only live `0`, guide Enter/Spotlight
  select, CH 99→CH 00 wrap and shuffle exclusion, feed activation only on
  CH 00/preview, detach-guide highlight and re-entry, delayed single click,
  SIGTERM-only local detach, single-Top drop, repeated re-entry with one
  interactive SSH at a time (no `new-session`), disconnect recovery and PTY
  terminal restoration. Existing CH 00/guide/controller tests were updated to
  the dual-mode behavior.

## V2.4 final stabilization (2026-12-26)

- **Local-first startup:** the controller launches local MattFlix first with
  `--no-logo --vulnwatch --resume-last --mode eco`. MattFlix restores the last
  watched channel from state; if none is saved, it opens the guide. The
  controller does not SSH to R510 at startup and passes no invented CONNECTED
  status. CH 00 remains read-only while surfing.
- **Explicit interactive request only:** guide Enter or Spotlight select on
  CH 00 returns exit status 43 to the controller. The controller then grabs
  Spotlight and attaches to the existing tmux session. `Esc` and `q` in local
  MattFlix quit cleanly with status 0 and do not request interactive mode.
- **Clean controller exit:** quitting local MattFlix (startup, reopened guide,
  or offline fallback) exits the controller; it does not reconnect to
  interactive VulnWatch. Re-entry only occurs after another explicit CH 00
  guide selection.
- **Double Top unchanged:** detaches only the local SSH display (SIGTERM),
  preserves the remote tmux/monitoring session, restores the terminal and
  reopens the guide on CH 00. Single Top and Middle/Bottom are dropped.
- **Configurable tmux session:** `--tmux-session` / `VULNWATCH_TMUX_SESSION` is
  validated and passed to both attach and read-only capture. It is never
  created and never checked at startup; an invalid value fails closed with
  status 2. The default `vulnwatch` remains an unverified, configurable name.
- New/updated tests cover local-first startup without SSH, resume-last
  restore/guide fallback, explicit guide-only interactive request, clean quit,
  repeated re-entry, SSH failure offline exit, Spotlight isolation timing,
  invalid tmux session config, and PTY terminal restoration.

## Validation

- Focused baseline before stabilization: `python3 -m unittest tests.test_vulnwatch_dual_v24 -q` — 20 tests OK.
- Stabilization focused: controller/dual/v2.1/Spotlight/v2/v2.2/guide/CLI — 166 tests OK.
- Full regression after final edits: `python3 -m unittest discover -s tests -q` — **358 tests OK (56.631 s)**, exit 0. All 354 pre-existing tests pass, plus new stabilization coverage.
- Compile: `python3 -m py_compile catflix.py engine.py schedule.py vulnwatch.py
  channels/__init__.py channels/vulnwatch.py channels/customer_info.py
  scripts/vulnwatch-catflix`.
- Physical-console acceptance, deployment and rollback: see
  `V2.4-FINAL-ACCEPTANCE-DEPLOY-ROLLBACK.md`.

## Known limits / required R510 verification

- The repository documents `vulnwatch tui` and `bin/vulnwatch-tui` but does
  **not** document a verified remote tmux session name. `vulnwatch` is a
  configurable assumption (`--tmux-session` / `VULNWATCH_TMUX_SESSION`).
  Confirm the existing R510 tmux session name before deployment. If it is
  absent, SSH exits and the controller opens local MattFlix offline with an
  honest `R510 ... OFFLINE` CH 00 status (no remote changes are attempted).
- No verified remote read-only monitoring API exists in this repo; the
  read-only feed is a capture of the existing tmux pane or an explicit
  local status file/text. It never creates or starts a remote session.
- Physical Spotlight double-Top and real R510/tmux detach were validated with
  unit/fake-process and PTY tests only, not on the physical console/R510.
