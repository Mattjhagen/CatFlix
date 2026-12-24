# CatFlix v2.2 — The Broadcast Update — Handoff

Date: 2026-12-24
Working directory: `/home/matt/CatFlix`
Version: **CatFlix 2.2.0**

## Git branch and commit status

- Base branch/commit before v2.2: `828532f Add Logitech Spotlight input, handoff and diagnostics`.
- Dedicated feature branch: **`feature/catflix-v2.2-broadcast-update`** (created from `828532f`).
- V2.2 implementation commit: **`93b39e6 Add v2.2 Broadcast Update: retro guide, CH18 news and live assets`** (22 files changed, 3120 insertions, 97 deletions).
- V2.2 handoff commit: **`79a1bca Add CatFlix v2.2 broadcast update handoff`**.
- Bluetooth Spotlight implementation commit: **`4a54ec9 Add Bluetooth Spotlight support and transport diagnostics`** (5 files changed, 899 insertions, 73 deletions).
- This handoff update is added in the follow-up commit on the same feature branch; after that commit the working tree is clean.
- **Not merged into `main`, not pushed, not released/published.** Merge and release wait for Matty's physical monitor acceptance.
- No destructive Git operations were performed; existing v2.1 work was preserved.
- Recovery checkpoint created before development:

```text
/home/matt/CatFlix-Recovery-20261224-141820-v22-preflight.tar.gz
SHA256: aba780419aec5594970ac5fb8fa320e5e7d80a26dafc3cd84d7b915bf1711db7
```

The existing `CATFLIX-HANDOFF-LATEST.md` (v2.1) is preserved as historical handoff material. This file is the current v2.2 + Bluetooth Spotlight handoff.

## Latest update: Bluetooth Spotlight support

### Verified hardware findings (from user)

| Transport | sysfs bus | Vendor | Product | Interfaces | User verification |
| --- | --- | --- | --- | --- | --- |
| USB receiver | `0003` | `046d` | `c53e` | keyboard-like buttons, mouse-like pointer | Original receiver had repeated USB protocol errors (-71) and unexpected disconnects, including when connected directly to the computer. |
| Direct Bluetooth | `0005` | `046d` | `b503` | `SPOTLIGHT Keyboard`, `SPOTLIGHT Mouse` | Direct Bluetooth pairing succeeded; all three buttons verified with `evtest` (press and release). |

Verified mappings (both transports): Top = `EV_KEY BTN_LEFT (272)`, MSC_SCAN `90001`; Middle = `EV_KEY KEY_RIGHT (106)`, MSC_SCAN `7004f`; Bottom = `EV_KEY KEY_LEFT (105)`, MSC_SCAN `70050`. Existing playback, guide, double-click and VulnWatch handoff actions are unchanged.

### Implementation details

- `spotlight.py` now supports both USB `046d:c53e` on bus `0003` and Bluetooth `046d:b503` on bus `0005`. Discovery validates bus, vendor, product, device identity (`uniq` or shared sysfs device path) and capabilities before any open/grab. Bus mismatches, unsupported capabilities, unrelated keys/mice/Bluetooth devices, and the separate `046d:c534` receiver and paired devices are excluded/ignored.
- **Bluetooth is preferred when both transports are available.** Only one transport is selected at a time, and runtime enforces at most one handle per role. Duplicate discovery entries, duplicate role ownership, and mixed-transport duplicate events are prevented. Keyboard/mouse interfaces are paired by identity where possible.
- The Bluetooth `SPOTLIGHT Keyboard` reports `EV_REL` and many extra keys, so the buttons role requires `KEY_LEFT` + `KEY_RIGHT` without `BTN_LEFT`; the pointer role requires `BTN_LEFT` + `EV_REL` without `KEY_LEFT`/`KEY_RIGHT`. This was found by live sysfs inspection on the current Bluetooth hardware (the old USB-only check rejected the Bluetooth keyboard).
- Automatic recovery: the reader compares sysfs device identity and `stat`/`fstat` node metadata, closes stale descriptors, forces an immediate rescan on read EOF/error or `select` failure, and reopens/regrabs recreated devices even when the event number stays the same. Missing devices rescan at least every 0.25 s; disconnect state is reported as `reconnecting` until the selected interfaces are open/grabbed again. Runtime state includes selected transport, connection state, active roles/grabs, reconnect count and last disconnect reason.
- `CatFlix --diagnostics` and `scripts/vulnwatch-catflix --diagnostics` now report available transports, selected transport and selection policy, device selection, per-device bus/product/transport/capabilities/identity, readability, writability, openability (read-only probe), connection state, and excluded/ignored devices. Diagnostics never grab devices and need no root. The controller keeps fail-closed isolation behavior and now grabs Bluetooth `046d:b503` (preferred) or USB `046d:c53e` while VulnWatch is shown.
- **No system changes were made:** no Bluetooth pairing changes, permissions, udev rules, systemd units, R510 services, display/framebuffer/GRUB configuration or `catflix-viewport.service` edits. No existing process was killed.

### Live unprivileged access verification on this Kali account

- Live `discover_spotlight_devices()` selected `transport=bluetooth`, `available_transports=['bluetooth']`, with `buttons=/dev/input/event9` (`SPOTLIGHT Keyboard`, `046d:b503`, bus `0005`, caps `EV_KEY,EV_REL,KEY_LEFT+KEY_RIGHT`) and `pointer=/dev/input/event10` (`SPOTLIGHT Mouse`, `046d:b503`, bus `0005`, caps `EV_KEY,EV_REL,BTN_LEFT`). Both share identity `bluetooth:046d:b503:f1:37:2f:5c:39:d2`. Paired `046d:4023`/`046d:4091` devices (`event7`/`event8`) remain excluded.
- `matt` has read/write ACL access to `/dev/input/event9` and `/dev/input/event10`; `os.access(..., R_OK)` and `W_OK` are true for both. Unprivileged `open_evdev()` succeeded for both interfaces (diagnostics reports `readable=yes writable=yes openable=yes` and `connection_state=available`).
- Unprivileged `EVIOCGRAB` succeeded and was released on `event9`. On `event10`, the grab check returned `EBUSY` ("Device or resource busy"), not a permission error, because an already-running CatFlix process (PID `3436187`, `/home/matt/.local/bin/CatFlix` in tmux session `catflix-dev`) owned that pointer grab. That process was left untouched. This confirms unprivileged open access but means an independent pointer grab could not be completed while it was running; close other CatFlix instances before physical acceptance.
- A live USB `046d:c53e` receiver was not present during this check (only `b503` Bluetooth Spotlight and `c534` paired devices were in sysfs), so USB fallback is verified by automated tests, not by a current live USB grab. The user reported the USB receiver experienced repeated -71 protocol errors/disconnects.

### Bluetooth regression tests and latest test results

- Latest full suite after Bluetooth changes: `python3 -m unittest discover -s tests -q` → **Ran 165 tests in 39.343s — OK** (exit 0).
- Spotlight + controller suite: `python3 -m unittest tests.test_spotlight tests.test_vulnwatch_controller -q` → **Ran 40 tests in 1.653s — OK**.
- `py_compile` passed for all project, test and script files; `bash -n run.sh scripts/generate-previews.sh scripts/vulnwatch-catflix` passed; `git diff --check` clean; `./catflix.py --version` reports `CatFlix 2.2.0`.
- Added regression coverage for: Bluetooth `b503` keyboard+mouse discovery; bus-mismatch rejection (`b503` on `0003`, `c53e` on `0005`); unrelated Bluetooth/keyboard exclusion and preserved `c534` exclusion; USB fallback; Bluetooth-over-USB preference with no duplicate handles/events; identity pairing when multiple Bluetooth identities exist; runtime vendor/product/bus validation before open/grab; duplicate discovery/role prevention; stale file descriptor/recreated same-event-number recovery; Bluetooth sleep/disappear then reconnect using the same event nodes; permission errors and diagnostics `permission_denied`; Bluetooth button mappings including double-click; diagnostics transport/selection/access/connection state; controller diagnostics reporting `046d:b503` and transport/connection fields.

### Bluetooth limitations (unverified items)

- **Physical CatFlix Bluetooth integration and automatic sleep/disconnect/reconnect recovery are not yet verified on the physical Spotlight.** The user verified pairing and raw button events with `evtest`; this session verified discovery/open diagnostics and automated reconnect tests, but did not press physical buttons or power-cycle the Bluetooth device during a running CatFlix session.
- The pointer grab on `event10` was busy because an existing CatFlix process was running; only `event9` grab/release was independently verified. Close all other CatFlix instances before claiming/testing grab success on both interfaces.
- USB `c53e` fallback is covered by tests; the USB receiver was not attached during this check, and the user reported USB -71 errors/disconnects.
- Physical VulnWatch controller handoff over Bluetooth (Top opens CatFlix guide; Next/Back consumed/dropped while remote TUI shown) remains pending physical acceptance. Automated controller tests cover fail-closed, release/regrab, and Top handoff behavior.
- Diagnostics reports discovery state (`available`, `permission_denied`, `open_failed`, `no_devices`) without grabbing; runtime device state is available from `SpotlightInput.diagnostics_lines()` while the app is running but is not printed live inside the HUD. No udev rule or permission change was made.

### Exact Bluetooth physical acceptance commands

Close any other CatFlix instance first (press `q` in its terminal/tmux window; do not blindly kill processes). Do not modify Bluetooth pairing, permissions, udev rules, systemd units, framebuffer/GRUB/display config or R510 services.

```sh
cd /home/matt/CatFlix

# 1. Confirm branch/clean tree and diagnostics as the normal user
./catflix.py --version
./catflix.py --diagnostics | sed -n '/Spotlight/,$p'
scripts/vulnwatch-catflix --diagnostics | sed -n '/Spotlight\|controller grabs/,$p'
python3 -m unittest tests.test_spotlight tests.test_vulnwatch_controller -q

# 2. Optional unprivileged open/grab probe (no sudo; close CatFlix first)
python3 - <<'PY'
import fcntl, os, spotlight
result = spotlight.discover_spotlight_devices()
print("selected_transport=", result.transport, "available=", result.transports_available)
for info in result.devices:
    fd = spotlight.open_evdev(info.path)
    try:
        try:
            fcntl.ioctl(fd, spotlight.EVIOCGRAB, 1)
            print(info.role, info.path, "open=ok grab=ok")
            fcntl.ioctl(fd, spotlight.EVIOCGRAB, 0)
        except OSError as exc:
            print(info.role, info.path, "open=ok grab_failed=", exc)
    finally:
        os.close(fd)
PY

# 3. Playback/guide mapping over Bluetooth (repeat for CH 18 too)
./catflix.py --no-logo --mode eco --channel fireplace
./catflix.py --no-logo --mode eco --channel news

# 4. VulnWatch controller with Spotlight isolation
scripts/vulnwatch-catflix

# 5. Full automated suite
python3 -m unittest discover -s tests -q
```

Manual Bluetooth acceptance checks:

1. Diagnostics must show `selected_transport=bluetooth`, available roles `buttons` and `pointer`, `bus=0005`, `product=b503`, `transport=bluetooth`, `readable=yes`, `writable=yes`, `openable=yes`, `connection_state=available`, and no `046d:c534` devices selected. Probe step 2 should report `open=ok grab=ok` for both interfaces when no other CatFlix process is running.
2. In `fireplace` and `news`: Top single click opens the guide; Middle/Next moves selection down (or next channel outside guide); Bottom/Back moves up (or previous channel); Top in guide selects; Top double-click pauses/resumes in playback; one press causes exactly one action (no duplicate arrow or double step); `Esc` returns/restores terminal.
3. Let the Spotlight sleep or disconnect/reconnect (power switch or idle timeout; do not change pairing): after it reconnects, all buttons must work again without restarting CatFlix, with no duplicate events. The app should recover from the recreated input device even if its event number stays the same.
4. With `scripts/vulnwatch-catflix`: while VulnWatch is displayed, Next/Back must not reach the remote TUI; Top must open the local CatFlix guide; if Spotlight cannot be grabbed, the controller must fail closed with status 2 instead of forwarding events. If CatFlix is closed and SSH reconnects, Spotlight must be released/regrabbed cleanly.
5. USB fallback (only if a `046d:c53e` receiver is physically attached): with Bluetooth absent/disconnected, diagnostics should show `selected_transport=usb`, `bus=0003`, roles `buttons`/`pointer`, and all buttons should behave the same. If both transports are attached, diagnostics must show `available_transports=bluetooth,usb`, `selected_transport=bluetooth`, and only the Bluetooth paths selected.
6. Re-run the v2.2 physical guide/CH 18/CH 00 and post-reboot viewport checks from the earlier section; no system display or service changes were made by this update.

## Files changed

### New files

- `news.py` — optional asynchronous RSS/Atom service: feed registry, bounded fetch, parser, sanitisation, dedupe, atomic JSON cache, stale/offline snapshots, background worker activation/refresh/cleanup, cache-only `default_service()`.
- `channels/news.py` — CH 18 CatFlix News Network scene: desk, world map, two cat anchors (Walter Catkite, Katie Purric), ON AIR, lower third, ticker, speech-bubble wrapping/geometry, deterministic alternating dialogue, paper shuffle and studio mouse, stale/offline labels.
- `tests/test_v22.py` — 20 v2.2 tests (see Test results).
- `scripts/capture_v22_screens.py` — live PNG capture helper for the v2.2 guide and CH 18 at 80×30 and 120×40 (plus guide with CH 18 selected).
- `assets/v22/guide-80x30.png`, `guide-120x40.png`, `guide-news-80x30.png`, `news-80x30.png`, `news-120x40.png` — real live captures.
- `assets/gifs/catflix-news.gif` (10 s live CH 18) and `assets/gifs/retro-guide.gif` (9 s live guide) — real recordings of the running app.

### Modified files

- `catflix.py` — v2.2 version, full-screen retro guide (`draw_guide`, `_guide_metrics`, `_guide_scroll_window`, `guide_scroll_target`, clipped `_draw_guide_preview`), safe CH 00 preview, CH 18 preview/information, smooth guide scrolling state, app-owned news activation/deactivation/stop, CLI flags `--news-in-shuffle`, `--no-news-in-shuffle`, `--news-offline`, aliases/help for `18`/`news`, guide layout and interactions; Bluetooth update changed the `--no-spotlight` help text to cover USB `046d:c53e` and Bluetooth `046d:b503`.
- `spotlight.py` — Bluetooth update: dual-transport USB `046d:c53e` (bus `0003`) / Bluetooth `046d:b503` (bus `0005`) discovery with bus/vendor/product/identity/capability validation, Bluetooth preference, one-transport/role ownership, Bluetooth keyboard capability compatibility, duplicate prevention, same-event-number recreated-node/stale-FD recovery, sleep/disconnect rescan, runtime connection state and transport/selection diagnostics.
- `scripts/vulnwatch-catflix` — Bluetooth update: diagnostics and fail-closed messages now name Bluetooth `046d:b503` (preferred) and USB `046d:c53e`; controller uses updated `SpotlightInput` discovery/recovery.
- `tests/test_spotlight.py` — Bluetooth update: new discovery, transport preference/fallback, validation, reconnect/stale-FD, duplicate, permission, mappings and diagnostics regression tests.
- `channels/__init__.py` — CH 18 registry entry (`key="news"`, number 18), aliases (`18`, `news`, `catflix news`, `catflix news network`, `news network`, `cfnn`, etc.), module mapping, `create_channel(..., news_service=...)`.
- `engine.py` — navy/gold/cyan/dim/red guide styles and selection bar; `STYLE_COUNT=19`; `NewsService` injection through `ShowController`; CH 18 shuffle configuration; CH 00 excluded from shuffle; ASCII fast path in glyph handling (significant CPU reduction).
- `sprites.py` — style IDs 13–18 and style count 19.
- `scripts/record_gifs.py` — ANSI background SGR parsing/carry across wrapped lines, trailing-cell background fill, background rectangles in rendered GIFs, `open_guide` and `news_offline` recording flags.
- `scripts/benchmark_profiles.py` — optional `--profile`, `--cols`, `--rows`, `--open-guide` for 80×30 CH 18/guide measurements (default behavior unchanged).
- `scripts/recordings/channels.json` — added `catflix-news` (CH 18, 10 s) and `retro-guide` (CH 06 + Right arrow to open guide, 9 s).
- `scripts/recordings/README.md` — documented v2.2 recordings, background handling, `open_guide`/`news_offline`, static screenshot helper.
- `tests/test_cli.py`, `tests/test_v2.py` — updated for 18 numbered channels, `18`/`news`, `19` handling, CH 18 shuffle defaults, `_run_pty(term=...)`.
- `README.md` — v2.2 guide/news sections, feed verification table, safety/cache/offline behavior, new screenshots/GIFs, options, performance table, architecture/tests/notes updates.
- `CHATGPT-HANDOFF-LATEST.md` — this handoff (follow-up commit).

## Architecture decisions

- **Guide:** `CatFlixApp` renders the retro guide as a full-screen dark-blue `Frame`. The upper-left preview is drawn into a separate inner `Frame` of the preview's exact size and blitted cell-by-cell, so channel content cannot leak outside the preview viewport. The guide has no separate playback process: the selected channel draws into a `Frame` using its existing class, without starting SSH/monitoring or a child process. CH 00 uses a static safe information preview only (explicitly not a second VulnWatch session). Smooth scrolling uses a target row and time-based easing in app state; cancel restores the previously watched channel.
- **Responsive priority:** layouts are calculated from the shared viewport and tested at 40×12, 80×24, 80×30, 120×40, 128×48, 160×50 and 240×67, with 80×30 prioritized for the physical Kali console.
- **News service:** `news.py` is standard-library only. The app owns activation: `activate()` is called only while CH 18 is current/pending or its guide preview is selected; `deactivate()` and `stop()` run otherwise. The worker is event-driven, refreshes at most every 900 s using the cache timestamp across restarts, and never blocks animation/input. Direct channel tests use cache-only `default_service()` so they cannot accidentally touch the network.
- **Untrusted input handling:** external XML is parsed with `xml.etree.ElementTree`; DOCTYPE/ENTITY feeds are rejected. Script/style blocks, HTML tags (including double-encoded forms), ANSI escapes and terminal control characters are stripped; text is normalised/truncated. Fetch timeouts are 6 s and response size is capped at 512 KiB. Fetched content is never executed or treated as instructions.
- **Cache/offline:** atomic JSON write via temporary file + `os.replace` to `~/.config/catflix/news_cache.json` (override `CATFLIX_NEWS_CACHE`). Snapshots carry status (`live`, `stale`, `offline`, `loading`), source attribution, category, UTC publication timestamp and age. Stale cache is labelled `STALE CACHED NEWS`; no cache/network shows `NEWS OFFLINE - NO HEADLINES AVAILABLE`.
- **CH 18 rendering/dialogue:** deterministic templates alternate Walter Catkite and Katie Purric around verified headline/description text without adding facts. Speech bubbles wrap by display width, are clamped inside the studio, and are bounded above the desk/ticker/HUD. Real news is persistently labelled separately from fictional cat anchors. Studio elements are cached/redrawn efficiently; a fast ASCII glyph path avoids per-cell Unicode width calls for ordinary text.
- **Shuffle compatibility:** CH 18 is included in automatic shuffle by default; `--no-news-in-shuffle` / `CATFLIX_NEWS_IN_SHUFFLE=0` excludes it. CH 00 is always excluded. Existing 17 entertainment channels, Spotlight, CH 00, pause/resume, native console, SSH/tmux behavior and Eco/Balanced/Smooth profiles are preserved.
- **Physical display constraint:** no systemd unit, framebuffer, GRUB, graphics/display config, udev, or R510 production service was modified.

## News sources and verification results

Verified with real HTTP requests on 2026-12-24 (all HTTP 200 and valid RSS/Atom XML, no API key):

| Category | Source | Feed URL | Result |
| --- | --- | --- | --- |
| World | BBC World | `https://feeds.bbci.co.uk/news/world/rss.xml` | HTTP 200, valid RSS |
| US | NPR National | `https://feeds.npr.org/1003/rss.xml` | HTTP 200, valid RSS |
| Science | NPR Science | `https://feeds.npr.org/1007/rss.xml` | HTTP 200, valid RSS |
| Technology | NPR Technology | `https://feeds.npr.org/1019/rss.xml` | HTTP 200, valid RSS |
| Business | NPR Business | `https://feeds.npr.org/1006/rss.xml` | HTTP 200, valid RSS |
| Positive | Good News Network | `https://www.goodnewsnetwork.org/feed/` | HTTP 200, valid RSS |
| Local (optional) | Omaha World-Herald | `https://omaha.com/search/?f=rss` | HTTP 200, valid RSS |

Checked but **not enabled**: Positive News returned HTTP 403 (Cloudflare challenge), KETV returned HTML instead of RSS, and Nebraska Public Media returned HTTP 404. Local feeds can be disabled with `CATFLIX_NEWS_LOCAL=0`.

Live capture during this session showed real BBC headline data in CH 18 and in the guide's CH 18 preview, confirming the fetch/parse/render path end to end. Public feeds are third-party services and may change, rate-limit or go offline; the app handles that with stale/offline labels.

## Test results

Final v2.2 checks run on the v2.2 implementation commit (before adding the first handoff file); latest Bluetooth-update results are in the section above:

- `python3 -m unittest discover -s tests -q` → **Ran 157 tests in 38.489s — OK** (v2.2 baseline; latest full suite is 165 tests OK after Bluetooth additions).
- `python3 -m py_compile catflix.py engine.py news.py spotlight.py sprites.py channels/*.py tests/*.py scripts/record_gifs.py scripts/benchmark_profiles.py scripts/render_v21_screenshots.py scripts/capture_v22_screens.py scripts/vulnwatch-catflix` → OK.
- `bash -n run.sh scripts/generate-previews.sh scripts/vulnwatch-catflix` → OK.
- `./catflix.py --version` → `CatFlix 2.2.0`.
- `git diff --check` → clean.
- Real live captures generated and inspected: `assets/v22/{guide,news,guide-news}-{80x30,120x40}.png` (5 PNGs); real GIFs: `assets/gifs/catflix-news.gif` (0.43 MB, 150 captured/100 optimized frames) and `assets/gifs/retro-guide.gif` (0.06 MB, 135 captured/13 optimized frames). The first news image/GIF frames showed a real BBC headline.
- Existing v2.1 17-channel GIFs were preserved and not re-recorded; only the two new v2.2 GIFs were recorded.

### v2.2 test coverage added

`tests/test_v22.py` adds 20 tests covering:

- responsive guide layouts at 40×12, 80×24, 80×30, 120×40, 128×48, 160×50 and 240×67;
- navy background fill, preview clipping/animation, CH 00 safe preview, smooth scrolling/selection/digit jump/Spotlight/Enter/cancel-preserves-previous-channel;
- RSS and Atom parsing, malicious/malformed/DOCTYPE feeds, HTML/script/style stripping, ANSI/control removal;
- dedupe, bounded fetch timeout/response size, atomic cache, stale/offline indicators, and fresh-cache suppression of a new process fetch;
- background worker activation, refresh interval and cleanup;
- deterministic dialogue, CH 18 rendering at all sizes, bubble wrapping/overlap bounds, stale/offline CH 18 states;
- app news activation only for CH 18/preview, CH 18 shuffle inclusion configuration, and a native `TERM=linux` 80×30 PTY run.

Existing tests were updated for the 18-channel lineup and still cover all prior channels, Spotlight, v2.1 viewport/diagnostics/VulnWatch controller, and regressions.

## Performance measurements

Environment: same Kali machine, real PTY at **80×30**, 15 s per run, seed 5, `scripts/benchmark_profiles.py` with `/proc` sampling plus CatFlix internal stats. CH 18 runs used a fresh local cache, so these are steady-state rendering numbers without an in-run network fetch; the first fetch runs asynchronously off the animation thread. One run each, not a general guarantee.

| Screen | Profile | Target / actual FPS | External CPU (% one core) | Internal CPU | Peak RSS | Rendered frames / dropped | Max frame gap | Key→present latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CH 18 News | Eco | 12 / 11.99 | 5.76% | 4.92% | 36.9 MB | 179 / 0 | 83.6 ms | 0.0 ms (no keys) |
| CH 18 News | Balanced | 20 / 19.99 | 8.62% | 7.82% | 36.9 MB | 298 / 0 | 50.3 ms | 0.0 ms (no keys) |
| CH 18 News | Smooth | 30 / 29.98 | 12.22% | 11.50% | 36.9 MB | 446 / 0 | 33.8 ms | 0.0 ms (no keys) |
| Retro guide (CH 06 preview) | Eco | 12 / 11.99 | 5.95% | 5.10% | 37.0 MB | 179 / 0 | 83.6 ms | 9.7 ms (Right opens guide) |

All runs exited 0. Before optimization, CH 18 Eco measured 13.82% external CPU and the guide 7.67%; caching snapshot/text/bubble work and adding the ASCII fast path reduced them to the final figures above (about 1.03 ms/frame for a headless 80×30 CH 18 draw loop). The guide run passes `--news-offline` and previews CH 06; CH 18 preview activation is covered by tests.

## Known limitations

- **Physical monitor acceptance of v2.2 is pending.** The physical Kali console findings from the user are: `/dev/tty4`, `TERM=linux`, framebuffer 1024×768, monitor signal 640×480, font 8×16, corrected 80×30; Fireplace, Spotlight and Eco 12 FPS passed on the physical display in v2.1, and `catflix-viewport.service` is installed. Post-reboot verification of that service and physical v2.2 guide/CH 18/Spotlight acceptance have not been performed here and must not be claimed.
- No changes were made to `catflix-viewport.service`, systemd, graphics drivers, framebuffer, GRUB, display configuration, udev, Bluetooth pairing, system permissions, or R510 production services. No physical Spotlight button press or Bluetooth sleep/reconnect cycle was performed during the Bluetooth implementation session; raw button events were verified separately by the user with `evtest`. Bluetooth CatFlix integration/auto-reconnect await physical acceptance, and the existing CatFlix process owning `event10` must be closed before checking both grabs.
- News depends on third-party public feeds. Availability, XML format, rate limits and headline content can change. One feed per category is enabled; there is no full-article view, search or real-time push. Local Omaha/Nebraska news is optional and may be disabled. Long headlines are truncated in narrow lower thirds and bubble text wraps within the bubble limits.
- Offline mode can still show fresh cached headlines labelled `LIVE NEWS` until the 15-minute cache window ages; older cache is labelled `STALE CACHED NEWS`; no cache/network shows an honest offline label.
- The v2.2 screenshots/GIFs were captured with live network data at capture time; regenerating `catflix-news.gif` later may show different headlines. The full 17-channel GIF gallery was not regenerated in this update.
- CPU measurements are single-run PTY results on this machine; Smooth CH 18 (30 FPS) uses more CPU than Eco and may vary on other hardware. Physical 80×30 rendering appearance was verified only from captured PNG/GIF frames and prior physical console findings, not by viewing the physical monitor in this session.
- R510/VulnWatch deployment and SSH connection details remain outside this workspace and were not verified here. CH 00 remains a safe guide/return gateway with no monitoring session started by CatFlix.

## Exact physical acceptance commands

Run these **on the physical Kali console** (`/dev/tty4`, `TERM=linux`, 80×30 viewport). Do not edit or reload `catflix-viewport.service`, GRUB, framebuffer, graphics drivers or display configuration during acceptance.

```sh
cd /home/matt/CatFlix

# 1. Confirm branch, clean tree, version and diagnostics
git branch --show-current          # feature/catflix-v2.2-broadcast-update
git status --short                 # expected: no output
git log --oneline -3               # 93b39e6 implementation + handoff commit
./catflix.py --version             # CatFlix 2.2.0
./catflix.py --diagnostics         # TERM, kernel/curses size, profile, Spotlight, SSH/tmux

# 2. CH 18 live acceptance (wait for LIVE NEWS / real headline)
./catflix.py --channel news --no-logo --mode eco

# 3. Offline/no-cache honesty check (temporary empty cache path)
CATFLIX_NEWS_OFFLINE=1 CATFLIX_NEWS_CACHE=/tmp/catflix-accept-empty-cache.json \
  ./catflix.py --channel news --no-logo --mode eco

# 4. Retro guide acceptance (CH 06 preview, then open the guide)
./catflix.py --channel fireplace --no-logo --mode eco --open-guide

# 5. CH 00 safe preview check in the guide (standalone safe row, no session)
./catflix.py --vulnwatch --open-guide --channel fireplace --no-logo --mode eco

# 6. Post-reboot viewport/service verification (read-only)
systemctl status catflix-viewport.service --no-pager
stty size                          # on the physical console expect: 30 80

# 7. Automated suite
python3 -m unittest discover -s tests -q
```

Manual checks while running the commands:

1. **CH 18 live:** blue studio fills 80×30; `ON AIR`; Walter Catkite and Katie Purric anchors/nameplates and desk/map; speech bubble wraps with no overlap of anchors, ticker or HUD; lower third shows real headline, source, category and UTC timestamp; ticker scrolls; `H` toggles HUD; `Space` pauses/resumes; `E` cycles Eco → Balanced → Smooth; `Right` opens guide with CH 18 selected/live preview; `Esc` returns; `q` exits and restores the console.
2. **Offline check:** with the empty cache path, CH 18 shows `NEWS OFFLINE - NO HEADLINES AVAILABLE` and fictional anchor labels; no traceback, no fabricated current events. If using the normal cache instead, a cache older than 15 minutes must show `STALE CACHED NEWS`.
3. **Guide:** full-screen dark-blue retro guide, gold `CATFLIX`, yellow selection bar, clipped animated preview upper-left, selected info upper-right, local date/time, profile/status, full-width scrolling list; `↑/↓/j/k`, `PageUp/PageDown/Home/End`, digits including `18`, `Enter`, `Esc` (returns to previous channel), `S`, `Space`, `H`, `q`; CH 00 preview shows only safe informational text (`SAFE PREVIEW - NO SESSION`), and selecting CH 00 with `--vulnwatch` exits as the gateway rather than starting a monitoring session.
4. **Spotlight on physical display:** Top opens guide (and selects in guide), Next/Back move channels/selection, Top double-click pauses/resumes during playback; verify no duplicate arrow movement. (Physical Spotlight was accepted on v2.1 per user; confirm v2.2 specifically.)
5. **Post-reboot display:** confirm `catflix-viewport.service` is active (read-only) and the console remains 80×30 with `TERM=linux`, with no clipping.

## Approval gate

Do **not** merge `feature/catflix-v2.2-broadcast-update` into `main`, push it to a shared remote, or publish a release until Matty explicitly approves physical monitor acceptance of v2.2 and physical Bluetooth Spotlight integration/acceptance. After approval, review `git status`, commit/merge intentionally, and only then publish or deploy.
