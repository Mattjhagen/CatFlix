# CatFlix v2.2 — The Broadcast Update — Handoff

Date: 2026-12-24
Working directory: `/home/matt/CatFlix`
Version: **CatFlix 2.2.0**

## Git branch and commit status

- Base branch/commit before v2.2: `828532f Add Logitech Spotlight input, handoff and diagnostics`.
- Dedicated feature branch: **`feature/catflix-v2.2-broadcast-update`** (created from `828532f`).
- Implementation commit: **`93b39e6 Add v2.2 Broadcast Update: retro guide, CH18 news and live assets`** (22 files changed, 3120 insertions, 97 deletions).
- This handoff document is added in the follow-up commit on the same feature branch; after that commit the working tree is clean.
- **Not merged into `main`, not pushed, not released/published.** Merge and release wait for Matty's physical monitor acceptance.
- No destructive Git operations were performed; existing v2.1 work was preserved.
- Recovery checkpoint created before development:

```text
/home/matt/CatFlix-Recovery-20261224-141820-v22-preflight.tar.gz
SHA256: aba780419aec5594970ac5fb8fa320e5e7d80a26dafc3cd84d7b915bf1711db7
```

The existing `CATFLIX-HANDOFF-LATEST.md` (v2.1) is preserved as historical handoff material. This file is the current v2.2 handoff.

## Files changed

### New files

- `news.py` — optional asynchronous RSS/Atom service: feed registry, bounded fetch, parser, sanitisation, dedupe, atomic JSON cache, stale/offline snapshots, background worker activation/refresh/cleanup, cache-only `default_service()`.
- `channels/news.py` — CH 18 CatFlix News Network scene: desk, world map, two cat anchors (Walter Catkite, Katie Purric), ON AIR, lower third, ticker, speech-bubble wrapping/geometry, deterministic alternating dialogue, paper shuffle and studio mouse, stale/offline labels.
- `tests/test_v22.py` — 20 v2.2 tests (see Test results).
- `scripts/capture_v22_screens.py` — live PNG capture helper for the v2.2 guide and CH 18 at 80×30 and 120×40 (plus guide with CH 18 selected).
- `assets/v22/guide-80x30.png`, `guide-120x40.png`, `guide-news-80x30.png`, `news-80x30.png`, `news-120x40.png` — real live captures.
- `assets/gifs/catflix-news.gif` (10 s live CH 18) and `assets/gifs/retro-guide.gif` (9 s live guide) — real recordings of the running app.

### Modified files

- `catflix.py` — v2.2 version, full-screen retro guide (`draw_guide`, `_guide_metrics`, `_guide_scroll_window`, `guide_scroll_target`, clipped `_draw_guide_preview`), safe CH 00 preview, CH 18 preview/information, smooth guide scrolling state, app-owned news activation/deactivation/stop, CLI flags `--news-in-shuffle`, `--no-news-in-shuffle`, `--news-offline`, aliases/help for `18`/`news`, guide layout and interactions.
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

Final checks run on the implementation commit (before adding this handoff file):

- `python3 -m unittest discover -s tests -q` → **Ran 157 tests in 38.489s — OK** (exit 0).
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
- No changes were made to `catflix-viewport.service`, systemd, graphics drivers, framebuffer, GRUB, display configuration, udev, or R510 production services. No physical Spotlight button press was performed in this session; Spotlight remains covered by automated/PTY tests and prior physical v2.1 acceptance.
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

Do **not** merge `feature/catflix-v2.2-broadcast-update` into `main`, push it to a shared remote, or publish a release until Matty explicitly approves physical monitor acceptance of v2.2. After approval, review `git status`, commit/merge intentionally, and only then publish or deploy.
