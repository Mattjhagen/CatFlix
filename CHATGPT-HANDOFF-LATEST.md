# MattFlix Consolidation Handoff — v2.2 Broadcast Update + CH 97/98/99 + Private Insights

> **Latest update (2026-12-28 late evening): production acceptance continuation, dedicated no-shell tty4 session, native media verification and version/channel reconciliation.** See [`V2.5-ACCEPTANCE-CONTINUATION.md`](V2.5-ACCEPTANCE-CONTINUATION.md), [`V2.5-DEDICATED-SESSION-SECURITY.md`](V2.5-DEDICATED-SESSION-SECURITY.md) and [`VERSION-AND-CHANNEL-REGISTRY.md`](VERSION-AND-CHANNEL-REGISTRY.md). Native VLC 3.0.24, mpv 0.42.0 and FFmpeg/ffprobe 9.1 were installed by the owner; real headless decode and embedded SRT extraction passed, and MattFlix detects VLC/Chromium ready on `:0`. The old tty4 getty autologin plan was removed after security review; the prepared cold-boot design is now a dedicated unprivileged systemd session (`mattflix-tty4.service` as `matt`, `PAMName=login`, `TTYPath=/dev/tty4`, `scripts/catflix-tty4-session`, no getty autologin, no login shell, minimal idle screen, QuickLaunch/Spotlight and Bluetooth reconnect preserved). Cold-boot/session tests: 13 OK; focused acceptance tests: 370 OK in 100.939 s (run with temporary test-only lock/state while the owner's live tty3 app was running); units verified with `systemd-analyze verify`; pre-apply reboot check read-only. **No cold-boot unit/user file/state/`.zshrc` change has been applied and no reboot was performed.** Version reconciliation: application reports `MattFlix 2.6.0`; V2.5 is the retained release/branch label and live directory/branch names were not changed. Channel registry: 55 tunable channels + 1 Shuffle = 56 entries; `--list-channels` prints 72 lines total including headings/notes (not 72 channel rows). Only `feature/catflix-v2.5-live-tv` is pushed; `main` and R510 services are untouched. Remaining physical/owner checks: real fullscreen VLC/Chromium on `:0` with VT return, Spotlight/QuickLaunch gestures, subtitles/autoplay appearance, virtual-channel Start Over/Go Live, CH 00 attach/detach, metadata confirmations and XRDP client login.

> **Previous update (2026-12-28 late evening): V2.5 final release preparation and production acceptance.** See [`V2.5-FINAL-RELEASE-PREP.md`](V2.5-FINAL-RELEASE-PREP.md) for the exact approved system-level configuration, apply/rollback commands, operator checks, metadata guide and controlled reboot acceptance test. A rollback checkpoint was created (`release-checkpoint-bd59ac9-20261228-194803`), and the production release checkout `/home/matt/CatFlix-release-v2.5` was updated to verified development commit `8fa4054` cleanly (release `git fsck --full` clean). All four launchers pass; production non-root refusal and single-instance lock were verified (mocked root rc 1; isolated PTY second instance rc 3, lock releases after exit). Focused acceptance tests: 239 OK; cold-boot tests: 10 OK; previous full regression: 637 OK. Private 37-group metadata review guide created at `~/.local/share/catflix-metadata-review/pending-guide.md` (`0600`); no metadata saved. XRDP/SSH/LightDM active and port 3389 listening; R510 `vulnwatch-tui` untouched. **No system-level change has been applied**: native VLC/mpv/FFmpeg packages, cold-boot units/user timer/`.zshrc` block (`scripts/install-coldboot-recovery.sh --apply`) and the controlled reboot wait for owner approval. `scripts/verify-reboot-acceptance.sh` is prepared; no reboot was performed. Only `feature/catflix-v2.5-live-tv` is pushed; `main` and R510 services are untouched.

> **Previous update (2026-12-28 evening, post-outage): V2.5 verification and prepared cold-boot recovery.** See [`V2.5-COLD-BOOT-RECOVERY.md`](V2.5-COLD-BOOT-RECOVERY.md) for the full post-outage verification and proposed system changes. The development and deployed release checkouts are now clean at `bd59ac9`; the release checkout's four empty Git objects and two zero-byte docs were restored from the intact development repo/commit without changing deployed code. All four launchers target `/home/matt/CatFlix-release-v2.5` and pass `--version`/`--list-channels`; tty4 is 80×30 with QuickLaunch listener PID 5989 owning Spotlight; Bluetooth Spotlight `...D2` is connected/trusted; R510 read-only access and both SQLite catalogs pass integrity checks (760 rows, 42 auto matches, 37 pending); TMDB is configured; player-VT `:0` switch-and-return passed with a dummy player; XRDP/SSH/LightDM are active; `vulnwatch-tui` exists on R510. Cold-boot recovery is **prepared, not applied**: commit `608164b` adds a dry-run-by-default reversible installer (`scripts/install-coldboot-recovery.sh`), tty4-only autologin/console drop-ins, user Spotlight reconnect timer, tty4 zsh auto-resume helper and an app-level single-instance/root guard. No `/etc` file, `~/.zshrc` block, user unit or `coldboot.enabled` state was installed; the current tty4 session was not stopped. Focused tests 76 OK; full regression 637 tests OK. Only `feature/catflix-v2.5-live-tv` is pushed; `main` is untouched.

> **Previous update (2026-12-28 evening): V2.5 production deployment checkpoint.** See [`V2.5-PRODUCTION-ACCEPTANCE.md`](V2.5-PRODUCTION-ACCEPTANCE.md) for the exact deployment state, rollback commands, validation results and remaining owner actions. The release `/home/matt/CatFlix-release-v2.5` ran on physical `tty4` (80×30); the console is now at a fresh zsh prompt with the QuickLaunch listener active and owning Spotlight. The four wrappers (`mattflix`, `MattFlix`, `catflix`, `CatFlix`) target the release checkout; the original `/home/matt/CatFlix` checkout and all launcher/shell rollback backups are preserved. QuickLaunch integration is installed idempotently in `~/.zshrc` for physical tty4 only. R510 catalogs hold 760 media rows; Metadata Review has 42 auto matches and 37 pending owner items with a PENDING filter. Native VLC/mpv/FFmpeg installation is still blocked by sudo password; physical triple-press, Spotlight buttons, metadata confirmations and fullscreen playback checks remain owner actions. No `main` merge, R510 service change, security-control change or package install was made. Earlier notes below remain historical.

### V2.5 final deployment checkpoint (2026-12-28 evening)

- **Release/launchers:** `/home/matt/CatFlix-release-v2.5` is pinned to the verified branch commit; all four wrappers in `~/.local/bin` (`mattflix`, `MattFlix`, `catflix`, `CatFlix`) target it. `mattflix --version` returns `MattFlix 2.6.0`; `--list-channels` prints 72 lines total (55 tunable channels + Shuffle = 56 entries; lines include headings/notes). See `VERSION-AND-CHANNEL-REGISTRY.md`. The original `/home/matt/CatFlix` checkout (`d0e72a5`) is untouched.
- **Physical console:** old tty4 instance was stopped cleanly; new release ran on tty4 18:40:26–18:53:56 (handoff log `rc=-2`), then fresh login zsh PID `333842` started at 18:54:00. Current tty4 is 30×80 at the zsh prompt; QuickLaunch listener is active and owns Spotlight (`/run/user/1000/catflix-spotlight.lock`). The one-time gdb/handoff helper stays attached until that fresh shell exits.
- **Spotlight/QuickLaunch:** Bluetooth SPOTLIGHT `F1:37:2F:5C:39:D2` is Connected/Paired/Bonded/Trusted; `...D0` is unavailable. `~/.config/catflix/quicklaunch.enabled` exists; `~/.zshrc` has backup and one idempotent block (lines 265–272) restricted to physical tty4 and blocked in SSH/tmux/Freebuff/XRDP/X11/Wayland. Physical triple-press and button/reconnect checks remain owner actions.
- **R510/catalogs:** read-only R510 reachable; both `cinema.sqlite3` and `library.sqlite3` have 760 media rows (68 movies, 692 episodes, 11 series, 65 seasons); 749 AppleDouble `._*` entries ignored; private `cinema.json` points to R510 root; no R510 change.
- **Metadata:** 79 groups = 42 auto (`AUTO?`) + 37 pending; 0 owner-confirmed manual matches; 36 pending have cached candidates, 1 no match. Settings → Metadata Review now has `F` filters ALL/PENDING/NEEDS REVIEW/CONFIRMED and renders `TOTAL 79 AUTO 42 PENDING 37`; uncertain matches are never saved automatically.
- **Graphical/playback:** Xorg `:0` VT7 XFCE 1024×768 and XRDP `:10` are running; active VT is tty4. `scripts/catflix-player-vt` switches to VT7 and back; Chromium fullscreen smoke test verified on `:0` only. Native `vlc`/`mpv`/`ffmpeg` are absent; snap VLC fails (`snapd.apparmor` inactive). Reviewed apt command (blocked by sudo password; 15 new, 12 upgraded, 0 removed): `sudo apt-get update && sudo apt-get install --no-install-recommends vlc mpv ffmpeg`.
- **Validation:** focused 160 tests OK; full regression 627 tests OK. The first full run exposed a test-only leak in `tests/test_black_background.py` (it read real `cinema.json` and started 60 remote decoders); 63 leaked SSH FFmpeg processes were cleaned up and checkpoint `665fa7a` isolates the test with synthetic/temp state and closes controllers. Affected 16 tests pass with no leaks.
- **Exact owner actions:** install the reviewed packages; triple-click Spotlight Top at tty4 zsh prompt (verify MattFlix starts and `q` returns with listener); open Home → Settings → Metadata Review → `F` to PENDING, `A`/`S`/Enter fetch, Left/Right candidate, Enter confirm, `X` reset, Esc back; run physical buttons/playback/guide/virtual-channel/CH00/CPU checks. Rollback: stop MattFlix with `q`; run `/home/matt/CatFlix-consolidation/scripts/rollback-production-launcher.sh "/home/matt/.local/share/catflix-launcher-backups/launcher-backup-20261228-172852"`; `python3 /home/matt/CatFlix-release-v2.5/scripts/catflix-quicklaunch disable`; restore `~/.zshrc` from `/home/matt/.local/share/catflix-deployment-backups/v2.5-deploy-20261228-182235/zshrc.before` if desired. Full detail is in `V2.5-PRODUCTION-ACCEPTANCE.md`.

Date: December 24, 2026 (historical baseline; latest V2.5 deployment checkpoint is above)
Worktree: `/home/matt/CatFlix-consolidation`
Branch: `feature/catflix-v2.5-live-tv` for the current deployment; original checkout `/home/matt/CatFlix` is preserved unchanged at `d0e72a5` with its legacy untracked files. The V2.5 feature branch is deployed to `/home/matt/CatFlix-release-v2.5` and is not merged into `main`. Push target is only `origin feature/catflix-v2.5-live-tv`.

## Milestone commits

| Milestone | Commit | Summary |
| --- | --- | --- |
| Starting base | `d0e72a5` | `origin/main` base commit |
| Phase 1 — consolidation | `9696ef1` | Merged `origin/main`; resolved all 9 conflicts preserving both feature sets |
| Phase 1 — Muse docs | `cb42b6c` | Merged Muse branch docs/contract updates |
| Phase 2 — briefing/dashboard | `9c32012` | CH 97 Daily Briefing Broadcast, CH 98 interactive dashboard, shared `briefing.py` readers/tests |
| Phase 3 — personalized news | `0b345d4` | Local read-only `insights.py` reader + strict controls + CH 97/98 integration/tests |
| Phase 4 — validation/previews | `226378e` | Phase 4 tests, fresh fictional CH 97/98/99 GIFs, README/contract updates |
| Storytelling preparation | `bdb0428` | Shared `story.py` copied + synthetic tests + `STORYTELLING-HANDOFF.md` |
| Handoff update | this commit | Final consolidated handoff (see `git log -1 --oneline`) |

No destructive Git operations were used. No force-push, reset, deploy or main merge was performed.

## Approved channel map (preserved)

- **CH 00** — reserved for remote VulnWatch; never in standalone shuffle; guide shown only with `--vulnwatch`.
- **CH 01–CH 18** — original entertainment/news lineup preserved (CH 18 MattFlix News Network remains).
- **CH 97** — Daily Briefing Broadcast (`dailybrief`, station `BRF`), new.
- **CH 98** — Interactive Daily Dashboard (`tasks`, station `TASK`), Muse CH 98 preserved and expanded.
- **CH 99** — Customer Information Network (`customerinfo`, station `INFO`), Freebuff `channels/customer_info.py` registered; Muse `channels/info.py` remains in repo as legacy/unregistered for direct tests.
- `CHANNELS` remains CH 01–18 only. `UTILITY_CHANNELS` is 97/98/99. `SCRIPTED_KEYS`/`SHUFFLE_KEYS` are CH 01–18 only; CH 97/98 never enter shuffle; CH 99 remains excluded by default with the existing `--ci-in-shuffle` legacy opt-in path.
- Combined style IDs: NAVY 13–18, INFO 19–23, `STYLE_COUNT=24`.

## Phase 1 — consolidation details

All nine merge conflicts were resolved by keeping both branches' functionality, including engine palette/style/background support, `catflix.py` CLI/guide/preview/input paths, channel registry ordering, `schedule.py` station IDs/placeholders, combined tests and docs. The consolidated baseline passed before Phase 2 work began.

## Phase 2 — CH 97 Daily Briefing Broadcast and CH 98 dashboard

### CH 97 (`channels/dailybrief.py`)

- Four time-based TV-style segments: **priorities**, **appointments**, **weather**, **headlines**.
- Animated ASCII presenters **Mittens** (morning host) and **Barometer Bea** (weather desk), readable anchored speech bubbles, ticker, reminder/weather-alert lower-third, and segment dots.
- Today's priorities with checkbox state; upcoming appointments with verified travel only; five-day forecast (up to five days; missing days explicitly unavailable) with current conditions, precip, stale label and unexpired alerts; sourced headlines with source, published time and detail.
- Handles `R` reload and an animated guide preview. Works at 80×30 ASCII and larger SSH sizes (120×40, 160×50 tested), plus compact 80×24.

### CH 98 (`channels/tasks.py`)

- Task checkboxes and persistent `tasks-state.json` state preserved; toggles write state atomically and push privately in the background.
- Added `UP NEXT`, departure reminders, travel line + route timestamp, weather line, appointments panel on taller screens, sourced news panel, `DAILY DASHBOARD` title, and ticker content. Existing CH 98 behavior and tests preserved.

### Shared `briefing.py`

- Reads optional `appointments[]` from private `tasks.json` and separate private `weather.json`; no network I/O.
- Validated appointment fields, timezone-aware ISO, past filtering, Muse-vs-CalDAV dedup (Muse wins; CalDAV IDs `caldav-<12 hex SHA-256>`), privacy mode, travel no-fabrication rules, 30/15/5 departure reminders, optional bell (off by default), weather stale >3h and expired-alert filtering.
- Never invents travel times, traffic, weather values, forecasts or alerts. Basic routes are labelled `OSRM basic estimate, no live traffic`; traffic-aware routing requires real `traffic` data and is labelled `live traffic`. Missing/malformed private data shows `WEATHER UNAVAILABLE`, `travel estimate unavailable`, `address unverified - no travel estimate`, `no travel needed`, or equivalent explicit states.
- Fictional examples: `tasks.json.example` and `weather.json.example` (no real personal data).

### Known Phase 2 limits

- **No live CalDAV network fetch or live NWS fetch is implemented.** The reader consumes verified appointments/weather already written to private files and fails closed when absent/malformed. Credentials and personal data stay outside the public repo; live fetches need separate approval.
- Physical console deployment was not performed.

## Phase 3 — local read-only personalized news (`insights.py`)

- Reads private `editorial/preferences.json`, `sources/chatgpt.json`, `sources/muse.json` from `CATFLIX_INSIGHTS_DIR` (default `~/.local/share/catflix-insights`; `CATFLIX_INSIGHTS_DISABLED=1` disables).
- Strict stdlib validation (no network, no writes, no arbitrary code/commands/paths/URLs from insight records):
  - exact keys, schema version, expected source filename/source ID, valid ISO dates, duplicate IDs rejected, safe text, keyword limits, approval shape/range.
  - preferences: `approved_only`, `require_expiration`, fraction `0..0.5`, allowed sources, excluded topics, all 11 mandatory privacy exclusions, all allow flags false, news max age `1..168` hours, URL/published/timestamp controls, `fallback: unpersonalized`, weather location source.
- Selection-time checks: enabled, allowed source, approved status, owner approval, UTC window `approved_on <= today < expires_on`, explicit excluded topics, revocation in either source overrides approval, sensitive-topic defense-in-depth exclusion. Topic dedup across sources prevents multiplied ranking weight; keyword union is capped.
- Local ranking of already-retrieved public stories: dedupe by URL/normalized headline, prefer primary/corroborated reporting, require public http(s) source URL + provenance + offset-aware published timestamp (`published_at`, legacy `ts` accepted) + age within `max_age_hours`, reject future timestamps beyond 5 minutes.
- Personalization ceiling: `floor(total_stories * max_personalized_fraction)` and never more than half even for one story; at least half of results remain unpersonalized. No private topic or selection reason is placed in result items for display, logs, GIFs or docs.
- Missing/malformed/disabled controls fail closed: if preferences are unavailable, legacy unpersonalized order is returned unchanged; if preferences validate but sources fail, strict public-news controls still apply with personalization disabled.
- Integrated into CH 97/CH 98 on reload with atomic snapshot replacement in channel state. Existing tests and backward-compatible legacy news remain intact.
- The temporary private inspection clone `/home/matt/.local/share/catflix-insights-audit` was removed after validation; no private repository contents were copied into this public repository.

### Known Phase 3 limits

- No background private-checkout refresh/fetch is implemented in this milestone; channels re-read the local validated files on reload/`R`/pull callback and re-check expiry at selection time. Malformed/current policy changes disable personalization on the next read.
- No external AI/search calls and no conversation export exist by design.
- No auto-generated watch list or news feed is added; existing public news sources / private `tasks.json` supply stories.

## Phase 4 — validation results

### Automated tests (run in `/home/matt/CatFlix-consolidation`)

- Full suite: `python3 -m unittest discover -s tests -q` → **Ran 289 tests in 49.211s — OK** (exit 0).
- Phase 4 focused (`tests.test_phase4`): 6 tests OK — every guide preview at 80×30 and 120×40 Unicode/ASCII, utility guide rows, numeric selection `9` then `7`/`8`/`9`, offline utility playback with socket blocked, missing/malformed private data, Eco profile/frame stability.
- Briefing/dashboard (`tests.test_briefing`): 17 tests OK.
- Insights (`tests.test_insights`): 12 tests OK; private schema validation was also checked against the private checkout schemas before removing the audit clone; only synthetic fixtures are committed.
- Story prep (`tests.test_story`): 5 tests OK.
- Spotlight + battery + QuickLaunch + VulnWatch controller: `tests.test_spotlight tests.test_battery tests.test_quicklaunch tests.test_vulnwatch_controller` → **77 tests OK**.
- Guide/v2.2/v2.1: `tests.test_guide_satellite tests.test_v22 tests.test_v21` → **51 tests OK**.
- Syntax: `python3 -m py_compile` all top-level modules, channels, tests and listed scripts → OK.

### Eco mode CPU and memory (real 80×30 tmux PTY, fictional sample data, 6 s sample, one run each — not a general guarantee)

| Channel | Sample | CPU (% of one core) | Peak RSS |
| --- | --- | --- | --- |
| CH 97 Daily Briefing | 6.0 s | 6.16% (0.370 s CPU) | 39.9 MB |
| CH 98 Interactive Dashboard | 6.0 s | 7.33% (0.440 s CPU) | 39.9 MB |
| CH 99 Customer Information | 6.0 s | 6.33% (0.380 s CPU) | 39.6 MB |

### Physical/manual checks not possible in this workspace

- No physical tty4 console interaction, Bluetooth hardware grab, battery hardware event, QuickLaunch physical triple-click or R510/VulnWatch SSH run was performed here. These rely on existing automated suites and prior hardware verification; re-check on the physical Kali console after approval.
- Existing Spotlight/Bluetooth, battery and QuickLaunch implementation was preserved; no system settings, udev, shell startup, display service or R510 were modified.

### Fresh GIF previews (fictional sample data only)

Generated with:

```sh
CATFLIX_TASKS_FILE="$PWD/tasks.json.example" \
CATFLIX_WEATHER_FILE="$PWD/weather.json.example" \
CATFLIX_TASKS_NO_GIT=1 \
CATFLIX_INSIGHTS_DIR=/nonexistent/catflix-insights-preview \
CATFLIX_INSIGHTS_DISABLED=1 \
CATFLIX_NEWS_OFFLINE=1 \
scripts/generate-previews.sh --only daily-briefing,daily-tasks,customer-info
```

- `assets/gifs/daily-briefing.gif` — 26.0 s, 390 captured / 182 optimized, 0.91 MB
- `assets/gifs/daily-tasks.gif` — 9.0 s, 135 captured / 80 optimized, 0.40 MB
- `assets/gifs/customer-info.gif` — 26.0 s, 390 captured / 375 optimized, 1.50 MB

Frames were visually spot-checked (CH 97 appointments/weather; CH 98 dashboard) and contain only fictional sample data. No private data appears in GIFs, README, tests, logs or public docs.

## Storytelling preparation

- `story.py` copied unchanged from `/home/matt/CatFlix/story.py`; original checkout untouched (still has `story.py` untracked).
- Shared engine has `DialogueEngine`, typed beats/pagination/150 WPM/2 s hold, collision-aware bubbles, ASCII backdrops for Bible/Classics scenes, `StoryChannel`, and `draw_story_preview` keys `bible`/`classics`.
- Added synthetic `tests/test_story.py` (5 tests OK) and `STORYTELLING-HANDOFF.md`.
- **CH 25 Bible Stories TV and CH 26 The Classics are preparation targets only and remain unregistered** pending approval of the extended channel map. No guide rows/aliases/schedule entries were added, preserving the approved 97/98/99 map.

## Deployment and rollback (requires approval)

Do not deploy, merge into `main`, change physical console service, or touch R510 without explicit approval. When approved:

1. Verify the only branch to integrate is `feature/catflix-consolidation` (or a reviewed merge commit from it). Confirm clean tests `python3 -m unittest discover -s tests -q`.
2. Review `git diff main...feature/catflix-consolidation --stat` and confirm no private files (`tasks.json`, `weather.json`, calendar credentials, private insights contents) are tracked: `git grep -nE 'CATFLIX_CALDAV|calendar.env|api[_-]?key|password'` etc. Only fictional examples belong here.
3. Merge/cherry-pick through normal reviewed Git flow or deploy the existing working tree as approved by the owner; keep `/home/matt/CatFlix` untouched until deployment is authorized.
4. On Kali, private data setup remains outside the public repo: `~/.local/share/catflix-tasks/tasks.json`, optional `weather.json`, and `~/.local/share/catflix-insights` with restricted permissions; configure credentials only outside Git.
5. Physical smoke after approval: 80×30 CH 97/98/99, numeric `97`/`98`/`99`, `R`, guide previews, Spotlight buttons/battery, QuickLaunch tty4, offline mode, malformed/missing data states, and VulnWatch CH 00 handoff.

Rollback: revert or reset the deployment to the previous approved commit/branch before this consolidation (or `git revert` the milestone commits); no database migrations or external service changes are involved. Restore physical service only through the existing approved process.

## Quick file map

- New: `briefing.py`, `insights.py`, `channels/dailybrief.py`, `weather.json.example`, `story.py`, `STORYTELLING-HANDOFF.md`, `tests/test_briefing.py`, `tests/test_insights.py`, `tests/test_phase4.py`, `tests/test_story.py`, `assets/gifs/daily-briefing.gif`, `assets/gifs/daily-tasks.gif`.
- Modified: `channels/tasks.py` (CH 98 dashboard), `channels/__init__.py` (CH 97/98/99 registry), `catflix.py` (previews, modes, digits), `schedule.py`, `README.md`, `TASKS-CHANNEL-SPEC.md`, `BRIEFING-SCHEMA-PROPOSAL.md`, `tasks.json.example`, `scripts/recordings/channels.json`, `assets/gifs/customer-info.gif`, tests.
- Preserved legacy/unregistered: `channels/info.py` (Muse CH 99 history), original CH 00/01–18 behavior, existing Spotlight/battery/QuickLaunch/VulnWatch services.

## MattFlix V2.4 development (branch `feature/catflix-v2.4-storytelling`)

Base: latest `origin/main` at merge commit `5b55ba8`. Worktree: `/home/matt/CatFlix-consolidation`. `/home/matt/CatFlix` remains untouched with its original untracked `story.py`. Not deployed and not merged into `main`.

### Committed milestones so far

- `4b3c57f` — Fireplace update: CH 06 renamed to **Cozy Fireplace** (year-round cabin hearth, stone-and-brick fireplace, wooden mantel, stacked firewood, rug, sleeping cat with breathing/ear/tail motion, subtle ambient flicker, seasonal window themes winter/spring/summer/autumn and optional Christmas; manual theme via `T` or `CATFLIX_FIREPLACE_THEME=`), plus new **CH 19 Fireplace 24/7** (full-screen procedural flames/logs/embers/ash/sparks, brief tune-in brand only, no persistent captions/borders, no furniture/windows/cats/Christmas). Aliases preserved for CH 06; CH 19 aliases include `19`, `fireplace247`, `24/7`, `flame`. Launcher untouched.
- Circular channel navigation fix (this commit) — Spotlight Next/Back, keyboard Up/Down and guide Up/Down/Page keys now use the actual enabled registered channel list with wrap in both directions; guide highlight wraps and updates its preview without tuning; disabled channels (`CATFLIX_DISABLED_CHANNELS` or registry `disabled`/`enabled` flags) and unregistered entries are skipped; CH 00 VulnWatch keeps its existing guide-only entry and playback exclusion rules; manual navigation never uses the shuffle eligibility list; `ShowController` refuses a channel-switch transition when the active channel does not change; empty/single-channel lists are safe.

Validation for these milestones: full suite 300 tests OK before the navigation fix; navigation-focused suites (navigation, v2, engine, spotlight, v22, guide) 115 tests OK after it.

### Storytelling and CH 25/CH 26 milestone (current branch state)

- `story.py` completed: layered animated backdrops for all Bible/Classics scenes, movable and gesturing characters, wipe/curtain/iris transitions, speaker-coloured bubbles, narration boxes, typewriter reveal, adjustable WPM (`[`/`]` or `CATFLIX_STORY_WPM`), pause (`Space`), advance (`N`/`Enter`), replay (`B`), restart scene (`R`), and clear quote-vs-narration source strips.
- **CH 25 Bible Stories TV** (`channels/bible_stories.py`, number 25, key `bible`): The Birth of Jesus, David and Goliath, The Sermon on the Mount; exact KJV quotations with references; original narration labelled as such.
- **CH 26 The Classics** (`channels/classics.py`, number 26, key `classics`): Plato's Allegory of the Cave, The Trial of Socrates, Plato's Sophist, Augustine's City of God, The Pilgrim's Progress; public-domain Jowett/Dods/Bunyan quotations with references and translator/source labels; original narration/dialogue labelled separately.
- Integrated into `channels/__init__.py` (`STORY_CHANNELS`, aliases `25`/`26`/names, `_MODULES`), `catflix.py` (animated menu/guide previews, MODE/LIVE labels, numeric tuning with pending `2` for 25/26, guide selection), `schedule.py` station IDs/placeholder episode titles, and `scripts/record_gifs.py` + `scripts/recordings/channels.json`.
- New README GIFs from the real renderer: `assets/gifs/cozy-fireplace.gif`, `assets/gifs/fireplace-247.gif`, `assets/gifs/bible-stories.gif`, `assets/gifs/classics.gif`.
- Tests: `tests/test_story.py` preserved (5); new `tests/test_story_v24.py` (11) covers registry/order, episode depth/ASCII, provenance, speaker bubbles, WPM/pause/replay/advance, motion/transitions, compact/resize rendering, previews/schedules, tuning 25/26, disabled channels. `tests/test_navigation_v24.py` and `tests/test_v2.py` updated for CH 25/26 in guide/navigation.
- Full suite: **321 tests OK** (`python3 -m unittest discover -s tests -q`).
- Not pushed/deployed/merged into `main` yet at time of writing; `/home/matt/CatFlix` untouched.

## Private-data safety notes

- No credentials, calendar secrets, addresses, real appointments, raw conversations or real insight profiles are in this public repository.
- The reader never logs private content or sends it to external services.
- Private audit clone removed; tests set `CATFLIX_INSIGHTS_DIR` to a nonexistent path by default in `tests/__init__.py` so running the public suite cannot read a real private checkout unless explicitly configured.

## v2.4 Ambient Collection (2026-12-25)

- Added the 14-channel Ambient Collection: existing CH 06 Cozy Fireplace and CH 19 Fireplace 24/7 plus new CH 20 Rainy Night, CH 21 The Old Library, CH 22 Midnight Express, CH 23 Mountain Retreat, CH 24 Late Night Cafe, CH 27 Lighthouse, CH 28 Zen Garden, CH 29 Northern Lights, CH 30 Orbital Observatory, CH 31 Back to 2002, CH 32 Quiet Sanctuary and CH 33 Ocean Sunset. No existing channel numbers changed.
- Added `ambient.py` shared deterministic scene engine (weather particles, water ripples/reflections, flickering lights, clouds/stars, parallax, slow sky arcs, seasonal hooks) and `channels/ambient_collection.py` with pilot modules `channels/rainy_night.py` and `channels/old_library.py`.
- Added dedicated Ambient category in the guide, animated previews, schedule station IDs/titles and aliases. Guide `A` toggles Ambient category; guide `M` starts Ambient Mode. Live `A` toggles Ambient Mode; live `I` cycles 15/30/60/never rotation. CLI: `--ambient-mode`, `--ambient-rotate`. Branding/HUD auto-hides after the tuning indicator; guide access, circular navigation, Eco mode, ASCII 80×30 and offline operation preserved.
- Added `tests/test_ambient_v24.py` (13 tests) and updated guide-count/order expectations; full suite 334 tests OK.
- Added original real-app GIFs for all 12 new ambient channels and updated README gallery, channel table, controls and feature tree. Detailed notes: `AMBIENT-HANDOFF.md`.
- No merge to `main`; no R510, production launcher, physical console or deployment changes.

## MattFlix V2.4.1 release acceptance (2026-12-27)

- Branch `feature/catflix-v2.4.1-release-fixes` based on `origin/main` `22cf434`, with V2.4 storytelling merged at `ede015b`; worktree `/home/matt/CatFlix-consolidation`; `/home/matt/CatFlix` untouched.
- Commits: `56160a3` (numeric tuning/canonical CLI keys/animated Haunted preview/SSH Spotlight guard/`vulnwatch-tui` default/version 2.4.1), `1ffd965` (isolated production launcher candidate + installer/rollback/tests), `687d1ab` (black-background GIF/static preview regeneration), `831191b` (initial report/README/handoff), `fcf03ad` (recommended release runtime SHA: reversed Spotlight Middle/Bottom mapping across playback/guide/startup menu/CH 98, Top/double/triple and keyboard arrows preserved, full Bluetooth adapter reconnect rediscovery test). Updated README/handoff/CH 99 captures/report committed separately after `fcf03ad`. Nothing merged to `main` or permanently deployed.
- Bugs fixed: two-digit channel tuning in playback and start menu; canonical underscore channel keys rejected by `--channel`; static Haunted House guide preview; SSH previews could claim Spotlight/battery; controller defaulted to unverified `vulnwatch` session; missing `catflix` command/release isolation; stale README CH 99 wording. CH 18 was already black in the V2.4 tree (`c93cdd5`); the physical blue test was running the old `/home/matt/CatFlix` checkout. All 37 channels verified black-background on the current branch and affected previews regenerated.
- Validation: full suite **387 tests OK** (67.3 s); compile/shell checks and `git diff --check` clean; all-channel render/transition audit 0 problems; all 37 guide previews nonblank and animated; 60-minute simulated playback per channel with 0 overlays/blank frames; process cleanup verified. Eco 120x40 20 s: 5.62% external CPU / 4.85% internal, 42.6 MB RSS, 11.99 FPS, 0 dropped. All 37 channels Eco 80x30 2 s: 11.02-33.79% CPU, 41.8-42.2 MB RSS, all exit 0.
- Integration audit: CH 18 live public news cache operational (40 items, live/non-stale); private tasks file present (8 tasks, 0 appointments; no contents exposed); weather file missing -> honest unavailable; live NWS/CalDAV/insights generation not implemented; CH 99 offline operational; insights dir absent -> fail-closed unpersonalized. No private data in Git/logs/previews.
- Production launcher audit: `MattFlix` still points to old `/home/matt/CatFlix`; `catflix` absent; `~/.local/bin` precedes `~/bin`; `catflix-viewport.service` enabled/active and tty4 80x30; `getty@tty4` disabled; old tty4 process untouched. Candidate installer creates pinned `/home/matt/CatFlix-release`, backs up launchers to `~/.local/share/catflix-launcher-backups`, installs both names. **Not run against live home.** Exact install/rollback/boot commands and physical pending checklist are in `V2.4.1-RELEASE-ACCEPTANCE.md`.
- Spotlight mapping correction (2026-12-27): owner recovered the Bluetooth controller (USB adapter moved; `btusb` reloaded) and confirmed the physical Logitech Spotlight works. Code now maps Middle (`KEY_RIGHT`, 106) to up/previous and Bottom (`KEY_LEFT`, 105) to down/next in playback, guide, startup menu and CH 98 dashboard; Top contextual behavior, double-click pause/select, QuickLaunch triple-click and physical keyboard arrows are unchanged. Circular navigation, SSH isolation, VulnWatch read-only/interactive, black backgrounds, Eco mode and 80x30 remain preserved. MattFlix rediscovers Spotlight on normal rescans after disconnect/reconnect without restart and never resets system Bluetooth drivers; regression test covers full node loss and return on new event numbers/identity.
- Physical acceptance remains pending for the reversed mapping and final build: real Spotlight buttons/double-click, physical Bluetooth adapter disconnect/reconnect without restart, battery/charging, QuickLaunch triple-click, physical tty4 appearance of new build, live R510 attach/detach, and private-data toggles. Do not merge to `main` or deploy without owner approval.

## MattFlix V2.5 — Live Television and Personal Cinema (branch `feature/catflix-v2.5-live-tv`)

Date: 2026-12-27/28. Worktree `/home/matt/CatFlix-consolidation`; `/home/matt/CatFlix` and production launcher untouched. No merge to `main`, no deployment, no R510 writes/config/install, no real R510 SSH test performed from this worktree.

### Commits

- Live TV milestones (already pushed before cinema work): `7534fe9` reusable ASCII video engine/synthetic source/verified resolvers; `384e934` CH 34–37 live television with captions/slates/integration; `ca26ffd` live docs and synthetic previews.
- Cinema core milestone `4cca7c8`: `cinema.py` private SQLite catalog/state/scheduler/subtitles/SSH reader, remote R510 FFmpeg frame forwarding and remote embedded-subtitle extraction, incremental bounded-concurrency probing, movie/episode/clip/incomplete classification; `live_video.py` remote decode, movie captions/ASS/high-contrast/single-shot; `engine.py` cinema service injection; `schedule.py` cinema stations CH 38–46.
- Cinema channel/UI milestone `5bc6ae1`: CH 38 `channels/cinema.py`, decoder-free `cinema_browser.py`, registry/guide/Spotlight/keyboard integration, CH 39–46 reserved and not registered, 30 cinema tests and existing test updates.
- Docs/previews/benchmark/handoff commit follows this file update: README, `scripts/benchmark_cinema.py`, synthetic `cinema.gif`/`cinema-browser.gif`, recorder specs/guide, handoff.

### Implemented architecture

- **CH 38 MattFlix Cinema** is the only active cinema channel. Reserved CH 39–46: Action, Comedy, Sci-Fi, Classics, Documentary, Late Night, Series, On Demand. Reserved channels are not in the registry, guide, tuning, numeric aliases or shuffle.
- **Remote decode preferred:** for an SSH library, MattFlix runs FFmpeg on the R510 with its existing installation and receives only small RGB frames over SSH stdout; Kali performs ASCII conversion. Remote commands use `BatchMode=yes`, preserve host-key checking, restrict paths to `CATFLIX_CINEMA_REMOTE_ROOT`, and shell-quote every argument. R510 Tailscale auth prompts surface as `R510 SSH AUTH REQUIRED - RUN SSH ONCE, THEN RETRY`; authentication is never weakened. `CATFLIX_CINEMA_DECODE_MODE=local` keeps the older read-only fetch-to-private-cache + local-decode fallback.
- **Private SQLite catalog:** `~/.config/catflix/cinema/cinema.sqlite3` (0600, untracked) stores media rows and probe JSON; unchanged files (same size/mtime) are skipped on refresh, new/changed files are probed with bounded `CATFLIX_CINEMA_PROBE_WORKERS` (default 4). FFprobe metadata includes duration, video codec/dimensions, audio tracks, embedded subtitle tracks, title tags and episode identifiers; `CATFLIX_CINEMA_REPROBE=1` forces re-probe. Watch state stays in private `state.json`.
- **Media/subtitles:** authorized unencrypted MP4/MKV/AVI/MOV/WebM; embedded text subtitle extraction runs on the R510 in remote mode; SRT/VTT/ASS sidecars are read read-only via SSH; bitmap subtitle streams skipped; audio disabled (`-an`); true-black ASCII, grayscale/colour, high-contrast, aspect correction/letterboxing, seeking/resume, play-from-beginning, favorites/recent/search, `CC MOVIE SUBTITLES`.
- **Scheduler/lifecycle:** deterministic wall-clock per-channel schedule; no decode for unwatched channels; return recalculates movie/timestamp; guide shows actual titles/start/end/upcoming; one active decoder only; channel change/guide/suspend/close terminate FFmpeg, embedded-subtitle and remote-decode SSH process groups. Browser/previews are decoder-free.
- **Browser:** guide `O` or CH 38 `O`; `↑/↓`, PageUp/PageDown/Home/End, `1`–`5`/Tab/←/→ sections ALL/RESUME/RECENT/FAVORITES/SEARCH, `/` search, Enter play/resume, `B` play from beginning, `F` favorite, `S` subtitles, `R` refresh, Esc close; Spotlight Next/Back select and Top/Top-double. Series/episodes sort by series/season/episode; clips/incomplete files are classified and excluded from broadcast schedule.

### Validation and benchmark

- Full suite: **448 tests OK** (`python3 -m unittest discover -s tests -q`, 70.4 s). 30 cinema tests use synthetic footage, temp files and fake FFmpeg/FFprobe/SSH scripts only. Existing live/registry tests updated for CH 38 and reserved CH 39–46.
- Synthetic benchmark (`scripts/benchmark_cinema.py --duration 5 --fps 12`, 80×30 Eco, local synthetic in-process): 12.0 FPS / 12 target, 45.18% of one core, 30.2 MB RSS, 19.85 ms average frame work, subtitle clock deviation 62.2 ms average / 133.2 ms max, 60/60 cue coverage, 0 external network bytes, 0 R510 SSH requests, channel switch 27.3 ms average / 32.0 ms max.
- Synthetic GIFs recorded from real app at 120×36: `assets/gifs/cinema.gif` (5 s, 3.76 MB), `assets/gifs/cinema-browser.gif` (6 s, 0.14 MB, optimized frames). Synthetic source and `/tmp` private state/cache only.

### Pending owner approval (not done)

- No SSH connection to R510 was attempted; do not merge/deploy without approval. Real R510 acceptance still needs owner approval for: read-only inspection of mounts/aliases (`/srv/storage/MBMovies`, `/srv/storage/MBMovies/MBDownload`, `/home/matt/MBMovies`) to confirm duplicates/backups and choose the approved root; real catalog indexing with R510 FFprobe; one authorized movie playback test; remote-vs-local decode CPU/RAM/network/subtitle-sync/channel-switch benchmark; physical Kali 80×30 console/Spotlight check; and any push of the V2.5 feature branch (push only this branch, never `main`).

### V2.5 follow-up milestone `b190499` (continuity, Whisper, decode limits)

- Added a deterministic 30-second continuity block after each scheduled movie slot: original `ORIGINAL STATION IDENT` bumper (first 7 s), `MOVIE INTRODUCTION` / `UP NEXT` slate (next 7 s), then `INTERMISSION` countdown with upcoming title. No decoder runs during these blocks; guide descriptions include the intermission and upcoming start time.
- Added optional one-movie local Whisper captions: `CATFLIX_CINEMA_WHISPER=1` + browser `W` for the selected movie only; never automatic and never full-library. Audio is extracted mono 16 kHz with R510 FFmpeg over SSH in remote mode or local FFmpeg; locally installed Whisper CLI writes timestamped SRT; cache is separate private `~/.config/catflix/cinema/transcripts/<movie_id>.whisper.srt` (0600); tracks/captions are labelled `AI CAPTIONS (WHISPER)` / `AUTOMATED TRANSCRIPTION`; empty or unparseable transcripts fail honestly. No real Whisper binary exists on this build machine, so only fake-script tests verify the path.
- Bounded FFmpeg decode threads (`-threads 2`) and added `nice -n 10` prefix for remote R510 decoding (`CATFLIX_CINEMA_REMOTE_NICE=0` disables).
- Full suite now **450 tests OK** (70.1 s). Synthetic on-demand benchmark: 11.99 FPS, 43.06% of one core, 30.4 MB RSS, 15.64 ms average frame work, 56.6 ms average / 132.5 ms max subtitle deviation, 60/60 cue coverage, 0 network bytes/0 SSH requests, 26.2 ms average / 31.4 ms max switch. Docs/benchmark follow-up commit and push of only `feature/catflix-v2.5-live-tv` follow this handoff update.

### Aviation Live CH 47 milestone (committed on feature branch)

- Added **CH 47 Aviation Live** (key `aviation_live`, station `AVIA`) with a configurable authorized still-image camera feed, default AviationWX.org public KSPB North Runway camera (`access_type: public`, `permission_required: false`, operator `aviationwx`, 60 s refresh, attribution `Weather data from AviationWX.org`). It is excluded from shuffle; guide, menu, numeric `4` then `7`, aliases (`aviation`, `airport`, `flight`, etc.), banner, schedule and manual circular navigation are integrated.
- Flightradar24/YouTube feeds are **not** used: the streams page is a YouTube listing, individual feeds are YouTube videos and may be offline, Flightradar24 terms restrict automated access/display, and YouTube embed terms prohibit media extraction. No Flightradar24 or YouTube URL is fetched or transformed.
- New `aviation.py`: feed config loading (`CATFLIX_AVIATION_FEED_URL` or `~/.config/catflix/aviation_feeds.json`), metadata freshness check, recent-failure offline reporting, optional Pillow decoder `CameraImageDecoder` with aspect-preserving fit and black letterbox, one in-memory frame only, 60–900 s refresh clamp, no disk writes/recordings. New `channels/aviation.py`: `AviationChannel(LiveTVChannel)` with no FFmpeg/Whisper/caption path and attribution/camera footer. `channels/live_tv.py` gained a footer hook so existing CH 34–37 caption behavior is unchanged.
- Live verification: real AviationWX.org KSPB image fetched into memory at 640×360 JPEG (29,579 bytes); headless 80×30 and PTY 80×30 both rendered readable ASCII on black with attribution and `SILENT CAMERA`; PTY exited cleanly on Q. 12 s watched headless sample: 0.815 CPU s (~6.8% of one core), 43.7 MB peak RSS including imports; network is one ~29.6 KB fetch/60 s. Synthetic tests cover registry/alias/guide/preview/shuffle, config validation, stale/failed feed offline slate, letterbox/aspect ratio, fetch failure and synthetic-mode integration. Physical Kali `tty4` and long-duration real-camera checks remain owner checks.
- Full suite: **458 tests OK** after updating existing guide/order/count expectations and adding 8 aviation tests. README documents access, playback and licensing limitations and config.

### Midnight Entertainment OS Milestone 3 — Shared Playback Engine (2026-12-28)

Worktree `/home/matt/CatFlix-consolidation`, branch `feature/catflix-v2.5-live-tv`; commit/push this milestone only on that development branch. No deploy, `main` merge or system configuration change.

- Added `playback.py`: shared `PlaybackMedia`, `PlayerAvailability`, `PlaybackResult`, availability detection, argv construction, `PlaybackSession` process-group ownership, live-media gating and the Midnight playback chooser. Modes are **ASCII Theater** (default), **Fullscreen VLC** and **Fullscreen Chromium**. No display server, display-manager, permission or boot-service change is made by code; root launch is blocked both in detection and at session start.
- `catflix.py` now accepts `--playback-mode ascii|vlc|chromium` / `CATFLIX_PLAYBACK_MODE`, saves the preference in `state.json`, and restores it through `resolve_playback_mode`. `home.py` Settings modal now has three startup rows plus three playback rows with current selection and availability (80×30 safe); `cinema_browser.py` supports `P` mode selection and shows `PLAYBACK: ...`; `engine.py` adds `CursesRenderer.suspend_terminal()` / `restore_terminal()` and headless counters.
- Choosing a movie or authorized live broadcast launches the preferred mode when a non-root user, executable and graphical display socket are present. MattFlix suspends its controller/terminal, runs the player in a new process group, restores terminal/menu/selection in `finally`, and terminates/reaps the group on return, exit or failure (no orphaned processes). VLC uses fullscreen + rc control (`--start-time`, pause/seek via Spotlight/keyboard); Chromium uses kiosk/fullscreen, `--app=<uri>`, and a private profile without `--no-sandbox`. Spotlight double-Top returns to MattFlix; Chromium exposes return/quit only (pause/seek not claimed).
- Movie positions are tracked across pause/resume and saved to private Cinema state; VLC resumes with `--start-time`, Chromium with `#t=`. Missing display/player, synthetic movies/live sources, missing files and failed/exited players fall back honestly to ASCII Theater with the real reason; selection/menu survives. External live playback is limited to verified public CH 34–37. **CH 47 remains Aviation Live** and was not overwritten; no unused channel number was allocated for local TV in this milestone.
- Tests: added `tests/test_playback.py` (17 tests) covering availability/root/display/wayland/socket detection, VLC/Chromium argv, real fake-process launch/resume/stop/no-orphan, rc pause/seek/position, non-zero exit/start failure, chooser/settings rendering and persistence, movie browser playback with resume and restored terminal/selection, failure/missing-display/synthetic fallback, live CH 34–37 vs CH 47/synthetic, Spotlight return, CLI/env/state resolution and renderer suspend/restore. Existing Midnight/theme/cinema/CLI suites remain green. Full suite after M3: **506 tests OK** (see validation log).
- Environment/validation limits: this worktree shell exports no `DISPLAY`/Wayland display; installed VLC snap currently exits with `missing profile snap-update-ns.vlc` because `snapd.apparmor` is disabled, so real VLC could not be launched. Real `/usr/bin/chromium` kiosk was smoke-tested in an isolated `xvfb-run` with synthetic HTML: availability true, launched, stayed alive >2 s, stopped with code 0 and no process remained. Physical display/Spotlight fullscreen VLC/Chromium, real movie/live playback on an owner-approved session, VLC snap repair and physical `tty4` deployment remain owner checks. Exact owner-approved setup instructions (existing session, optional minimal Xorg+xfwm4+xterm session, optional VLC snap repair, environment overrides) are in `README.md`; roadmap updated in `DEVELOPMENT-ROADMAP.md`.

### Midnight Entertainment OS Milestone 2 — Midnight Home and Program Guide (2026-12-28)

- Added `home.py` with the ten-entry Midnight Home launcher (Watch TV, Live TV, Movies, TV Series, YouTube, Aviation, Ambient, Bible & Classics, My Day, Settings), featured animated preview, Continue Watching/Recently Watched/Favorites counts from existing Cinema state without scans, What’s On Now, network status, clock and battery. TV Series and YouTube are honestly marked `SOON` with an unavailable slate; Settings currently exposes startup preference only and says the full hub is planned.
- Added startup choice: `--startup home|guide|last` (env `CATFLIX_STARTUP`, saved in `state.json` via Home → Settings), default `home`. Explicit `--channel`, `--open-guide`, `--resume-last` and `--ambient-mode` keep prior behaviour. `G`/`KEY_HOME` opens Home from guide/playback.
- Upgraded the classic guide with category cycling (`C`: All, Live TV, Movies, Story, Utility, Ambient; existing `A` ambient toggle preserved), category titles, per-slot progress bar, animated preview and responsive 80×30/larger layouts. All guide/Home surfaces remain Obsidian black with amber selection bars; no blue base.
- Found and fixed a live-render defect from Milestone 1: `SELECT_BAR`/`INFO_HIGHLIGHT` were emitting amber foreground on amber background (invisible selected text). Added `theme.style_foreground_token()` (Obsidian text for amber bars), updated `engine.py`, and added a renderer pair regression test.
- Tests: added `tests/test_home_midnight.py` and `tests/test_midnight_theme.py` regression; updated `tests/test_cli.py` default-startup PTY flow. Full suite: **489 tests OK**. Live `TERM=linux` black/amber audits for all registered channels, CH 97/98/99/18 and guide-to-playback transitions remain in `tests/test_black_background_pty.py` and pass.
- Captures: `scripts/capture_midnight_screens.py` generated live tmux/PTY PNGs in `assets/midnight/` (`home-midnight-80x30.png`, `home-midnight-120x40.png`, `guide-midnight-80x30.png`, `guide-midnight-120x40.png`, `home-unavailable-80x30.png`, `home-settings-80x30.png`, `guide-live-80x30.png`) and animated GIFs `assets/gifs/home-midnight.gif`, `assets/gifs/guide-midnight.gif`.
- Native interactive VulnWatch and R510 were not modified. Physical `tty4` still runs the old checkout; deployment remains pending owner approval.

### Midnight Entertainment OS Milestone 1 — Global Midnight theme (2026-12-28)

- Added centralized `theme.py` with Obsidian `#000000`, Graphite `#181818`, Ivory `#E8E8E8`, Amber `#E7AD58`, Glacier `#83B5DE`, Sage `#83C9A0`, RGB helpers, 8/16-colour ANSI fallbacks (Obsidian/Graphite always black; blue is never a background fallback) and the full `STYLE_SPECS` contract.
- Migrated `sprites.py`/`engine.py` style IDs/specs to `theme.py`; all channel, utility, guide, menu, banner, preview and transition styles use Obsidian black with Midnight accents. The historical guide style names (`GUIDE*`) now paint Obsidian black instead of blue, preserving the classic guide layout. Only `SELECT_BAR` and `INFO_HIGHLIGHT` use amber selection backgrounds.
- `CursesRenderer` no longer substitutes blue for unsupported backgrounds and accepts only black/amber background attributes. `scripts/record_gifs.py` now renders captures/GIFs using Midnight RGB values.
- Added `tests/test_midnight_theme.py`; updated `tests/test_black_background.py` and `tests/test_black_background_pty.py` to audit actual `TERM=linux` 80×30 attributes for every registered channel, cold start, guide open/close, transitions, resize and offline/loading slates with no blue base background and amber selection bars present.
- Native interactive VulnWatch was not changed. Physical `tty4` verification remains pending owner-approved deployment.

### Midnight Entertainment OS Milestone 0 checkpoint (2026-12-27/28)

- Added `DEVELOPMENT-ROADMAP.md`, consolidating the actual repository/runtime inventory, completed V2.4.1/V2.5 work, registered channels, existing video engine/media catalog/aviation, tests, blockers, owner approvals and the Milestone 0–12 implementation sequence. No new milestone implementation started.
- Worktree `/home/matt/CatFlix-consolidation` is on `feature/catflix-v2.5-live-tv` at `88f8dd4`, clean, version `2.5.0`; it tracks `origin/feature/catflix-v2.5-live-tv`. Old `/home/matt/CatFlix` remains on `feature/catflix-v2.2-broadcast-update` at `d0e72a5` (`2.2.0`), `.local/bin/MattFlix` still points there, `/home/matt/CatFlix-release` is absent, and physical `tty4` PID `3369116` still runs that old build. Another worktree `/home/matt/CatFlix-muse-audit` is detached at `006ecab`. No production files/processes were changed.
- Inventory: 43 registered/tunable channels plus shuffle mode (VulnWatch CH 00; core CH 01–18; extra CH 19; ambient CH 20–24 and 27–33; story CH 25–26; live CH 34–37; cinema CH 38; aviation CH 47; utility CH 97–99). Existing `live_video.py` ASCII engine and verified live resolvers; `cinema.py` private SQLite catalog/state/scheduler/subtitles/Whisper and CH 38 browser; CH 47 AviationWX still camera; 31 test files / 469 tests last full pass. No Midnight theme/home/guide redesign, VLC/Chromium handoff, TMDB/artwork, YouTube app/URL handler, aviation video, settings hub or tuner support yet. Local VLC/Chromium/Xorg/startx exist but this environment has no graphical session and no `ffmpeg`/`ffprobe`; no `/dev/dvb` observed.
- Planned next milestone: **Milestone 1 — Global Midnight theme** with centralized Obsidian/Graphite/Ivory/Amber/Glacier/Sage tokens and ANSI fallbacks, removing blue base from all channels, menus and guides (new prompt supersedes the earlier preserve-blue guide requirement). Native interactive VulnWatch remains untouched. Pending owner approvals: restart/deploy an approved build on `tty4`, read-only R510/library verification, graphical handoff testing, optional TMDB/YouTube credentials, USB tuner inspection, physical hardware checks.

### Global black background audit (2026-12-27/28)

- **Root cause of the physical CH 97 blue report:** the running physical `tty4` process is stale. Observed PID `3369116` (started `Sun Dec 27 22:46:02 2026`, `TERM=linux`) runs `python3 /home/matt/.local/bin/MattFlix`, which symlinks to `/home/matt/CatFlix/catflix.py`. That checkout is at old commit `d0e72a5` (`VERSION = "2.2.0"`), has no CH 97/98/47, and still paints old `NAVY*` styles blue. It was not restarted or modified; deployment/restart needs owner approval. Physical monitor appearance remains pending owner confirmation.
- **Hardening on this branch:** `engine.py` now declares an explicit `curses.COLOR_BLACK` fifth tuple for every playback style, keeps blue only on `GUIDE*` styles and gold on selection/highlight bars, adds `style_background()` / `GUIDE_BACKGROUND_STYLES` / `PLAYBACK_STYLE_FALLBACK`, makes `CursesRenderer` apply an explicit black `bkgd()` on first present/resizes/playback (and blue only for guide frames) with guide-blue remapping outside the guide, and makes `_blend()` force `bg_style=None` and sanitise any guide styles in old/new cached frames. `draw_guide()` sets `frame.bg_style = GUIDE`; `Frame.clear()` resets `bg_style=None`; `channels/tasks.py` docstring corrected to true-black field. Native interactive VulnWatch, Spotlight mappings and existing features were not changed.
- **Verification:** new `tests/test_black_background.py` coverage (explicit palette, fallback mapping, transition sanitisation, all channels at sizes/modes, CH 97 all segments, story bubbles) and new `tests/test_black_background_pty.py` real 80×30 `TERM=linux` PTY attribute audit (all 43 channels cold startup + blue guide enter/escape, forward/backward transitions, CH 00↔CH 99 wraparound, shuffle, 24×100/40×132/30×80 resize, ASCII/Unicode, CH 97 all four segments via real `CursesRenderer`, CH 47/CH 38 offline/loading slates). Full suite: **469 tests OK** in 110.27 s. Channel-by-channel acceptance table and physical pending checklist are in `V2.5-BLACK-BACKGROUND-AUDIT.md`.
- **Not done:** no deploy, restart of `tty4`, merge to `main`, R510 access, or physical monitor check. Owner must approve installing/restarting the branch build on `tty4`, then confirm the physical CH 97 black background, blue-and-gold guide, Spotlight and VulnWatch appearance.

### Midnight Entertainment OS Milestone 4 — Personal Media Library (2026-12-28)

- Added `media_catalog.py`: private incremental SQLite catalog (`~/.config/catflix/cinema/library.sqlite3`, directory 0700, database 0600) for movies, series, seasons, episodes, episode ordering, recently added, continue watching, favorites, recently watched, search, genres, resume positions, autoplay next episode, duplicate detection and missing/incomplete detection. Path fields are omitted from object reprs; no paths, catalog or watch history were added to Git.
- Parsing follows the owner's approved R510 structure: movies outside series folders; TV shows grouped in `Show/Season NN` (plus `S#`/`Series N`) folders, with `SxxExx`, `NxNN`, `Season N Episode N` and bare-number-in-season fallbacks. Migration/backup/recycle/hidden folders and backup-suffixed files are ignored. Partial downloads (`.part`, `.tmp`, `.crdownload`, etc.) and zero-byte files are marked incomplete; files absent from a later rescan are marked missing, not deleted.
- Incremental rescans reuse unchanged rows by size/mtime and only probe new/changed media. Probes use bounded concurrency (`CATFLIX_MEDIA_SCAN_WORKERS`, default 2, clamped 1–4) and low-priority `nice -n 10` FFprobe. Local media is read-only.
- Integrated with `cinema.py`: `CinemaService` syncs existing read-only library entries without re-probing, exposes catalog queries and mirrors progress/favorites; `next_episode()` provides season/episode autoplay. `cinema_browser.py` preserves tabs 1–5 and adds `6:ADDED`, `7:SERIES`, `8:GENRES`, `G` genre cycling and `D` detail action. Existing catalog scans also skip backup/migration folders. `channels/cinema.py` and external playback autoplay the next episode.
- **R510 live inspection blocked:** `ssh r510` required an interactive Tailscale browser check and timed out. The real `/srv/storage/MBMovies/MBDownload` tree was not scanned or modified. Parsing was verified with anonymized fixtures matching the approved description; real layout acceptance remains pending network authentication.
- Added `tests/test_media_catalog.py` (10 tests) for parsing, backup exclusion, ordering, incremental cache/missing detection, concurrency bound/read-only originals, sync integration, browser sections/details action, genre browsing and autoplay. Full suite run and commit recorded below; existing 43 channels, Midnight UI, playback modes, Aviation CH 47, Cinema CH 38, CH 39–46 reservations, VulnWatch, Bluetooth, SSH isolation and Eco mode were preserved. No system packages, AppArmor, graphical sessions, deployment or main merge were changed.

### Midnight Entertainment OS Milestone 5 — Movie Metadata and Artwork (2026-12-28)

- Added optional `metadata.py` TMDB v3 integration. Credentials come from `CATFLIX_TMDB_API_KEY`, `CATFLIX_TMDB_READ_ACCESS_TOKEN` or private `~/.config/catflix/tmdb.json` (`metadata.example.json` shows placeholders). Credentials are redacted from repr/str and never written to cache, logs or Git.
- Retrieves and normalizes titles, descriptions, release years, runtime, genres, cast, directors, ratings, season descriptions, episode descriptions and official trailer links. Auto-matching is conservative: ambiguous results are reported as `AMBIGUOUS MATCH` and require manual selection. Manual corrections persist privately in `~/.config/catflix/cinema/metadata_matches.json` (0600) and can be cleared.
- Private cache: `~/.cache/catflix/metadata` (0700 directory, 0600 files) with TTL; artwork downloaded separately and cached with 0600 files. Offline/unconfigured behavior makes no network request: local titles show local information plus a clear TMDB-key message, and synthetic titles use clearly labelled fictional sample metadata.
- Added `artwork.py`: pure-stdlib PNG decoder, optional Pillow for JPEG when already installed, true-colour ANSI half-block previews, ASCII fallback, and Midnight-palette poster cells for the curses UI.
- Added `media_detail.py`: Midnight true-black detail page opened from the CH 38 browser with `D`/`I`. Shows ANSI poster preview, title, synopsis, metadata, genres, director/cast, watch/resume/from-beginning, trailer, favorite, player selection, subtitles, season/episode selection for TV, graphical artwork viewer (`V`) and manual match flow (`M`). Official trailers open only as their official YouTube viewing page in fullscreen Chromium; nothing is downloaded or rehosted. Missing Chromium/display produces a clear notification instead of a crash.
- Wired `catflix.py`: detail page action routing, key/Spotlight handling, playback chooser context, render/tick lifecycle, trailer and artwork handling. `cinema.py` stores metadata genres in the private catalog. All three playback modes, 43 channels, CH 47 Aviation, CH 38 Cinema, CH 39–46 reservations, VulnWatch, Bluetooth, SSH isolation and Eco mode remain unchanged.
- Generated fictional sample artwork (`assets/midnight/sample-poster.png`, `sample-backdrop.png`) with `scripts/generate_sample_artwork.py`; captured live 80×30 and 120×40 detail screens via `scripts/capture_media_detail.py` using only synthetic media. No real private movie data, real posters or copyrighted frames are included.
- Validation: `tests/test_metadata.py` (9 tests) covers credential/redaction, offline/unconfigured, movie cache/artwork privacy, bearer tokens, ambiguous/manual match persistence, TV season/episode metadata and trailers, artwork decoding/ANSI, detail rendering/actions/TV selection, and trailer/artwork no-display fallback. Full regression suite: **525 tests OK** in 113.657 s. Real TMDB credential/network, physical display and R510 live library checks remain pending owner-approved conditions; R510 SSH was blocked by Tailscale's interactive check. No system packages, AppArmor, graphical session, deployment or main merge were performed.

### R510 Library Validation and TMDB Credential Check (2026-12-28)

- R510 read-only SSH succeeded using the owner's existing Tailscale authentication. Approved directory: `/srv/storage/MBMovies/MBDownload`. No R510 files, permissions, services or configuration were changed.
- Bounded read-only listing and path-only catalog sync (`MediaCatalog.sync_entries`, mode `ssh`, no FFprobe/media queries) stored the private catalog in `~/.config/catflix/cinema/library.sqlite3` (0600, directory 0700). Private filenames and viewing history were not printed or committed.
- Aggregate counts only:
  - Movies: **68**
  - TV series: **11**
  - Seasons: **65**
  - Episodes: **692**
  - Duplicates: **0** by catalog fingerprint (size/fingerprint); note 1 episode-number collision exists with different file sizes (two versions of the same episode number, treated as separate files by the current duplicate rule)
  - Incomplete files: **0**
  - Hidden AppleDouble metadata entries ignored: **749** (not media)
- Parser/shape validation: 68 top-level movies classified as movies; all 692 episodes classified in `Series/Season NN/filename` shape; seasons and episodes sort ascending with 0 ordering inversions. Two series have non-contiguous season number sets (for example a missing season), which is data shape rather than a sorting error. No private titles or paths were exposed.
- TMDB private configuration `~/.config/catflix/tmdb.json` exists with mode `0600`; credential object repr shows only `configured=True`. A direct TMDB `/configuration` check returned a valid images configuration (credential valid; no secret printed). A small authorized-library sample used a temporary private state/cache so no sample matches were persisted:
  - Movie sample: 20 tested; 1 exact auto-match, 19 no exact match, 0 ambiguous, 0 unavailable. The matched movie returned overview, poster (downloaded successfully), official YouTube trailer, genres and cast. Strict exact-title auto-matching is conservative; the existing manual `M` correction flow is the intended path for unmatched/ambiguous titles.
  - Series sample: 11 tested; 1 exact auto-match, 1 ambiguous, 9 no exact match, 0 unavailable. The matched series returned overview, poster, official trailer, 8 seasons, season description and matched episode metadata with overview and still image.
  - No full-library TMDB expansion was performed at this checkpoint.

### Midnight Entertainment OS Milestone 6 — YouTube App (2026-12-28)

- Added `youtube_official.py` universal official URL handler and normalizer (watch, youtu.be, Shorts, embed/nocookie, live, playlist, channels/@handles, search and official feeds). Rejects non-YouTube hosts, lookalikes, unsafe schemes, malformed IDs and unsupported paths. Shared by the YouTube app, movie trailers, Aviation (`Y` on CH 47 → official Flightradar24 streams listing via handler only), News (`Y` on CH 18 → validated official YouTube link from snapshot or official search) and public-broadcast provider links. No extraction, proxying, download/rehosting, mirrors or ad skipping.
- Added `youtube_service.py`: guest mode with no credential/network; optional YouTube Data API v3 public search, channel browsing, official provider channels, live broadcasts, video details; optional official Google OAuth (PKCE/state, localhost loopback, official Google auth/token endpoints, minimum `youtube.readonly` scope) for subscriptions, account playlists and Watch Later where supported. No Google password collection, no Chromium cookie/session access. Private token/bookmark files are 0600 and redacted; sign-out removes only MattFlix's token file.
- Added `youtube_app.py`: true-black Midnight tabbed interface (SEARCH, LIVE, CHANNELS, SUBSCRIPTIONS, PLAYLISTS, WATCH LATER, BOOKMARKS), adaptive 80×30/120×40/compact rendering, ASCII/glyph modes, query input, details view, bookmark toggle, Spotlight navigation and reliable Esc/Q return to MattFlix. App open is offline-safe; network requests happen only on explicit user action when configured.
- Integrated Home (YouTube marked READY), `catflix.py` app/action/tick/render routing, shared trailer handler, Aviation/News `Y` actions and fullscreen Chromium playback using the existing isolated private profile (`~/.config`/`~/.cache` private; kiosk/fullscreen; standard YouTube controls, ads and restrictions preserved). Missing Chromium/display reports the real reason and official page URL without crashing.
- Generated fictional live captures with `scripts/capture_youtube.py` using `CATFLIX_YOUTUBE_TEST_FIXTURE=1`: `assets/midnight/youtube-80x30.png`, `youtube-120x40.png`, `youtube-live-80x30.png`, `youtube-channels-80x30.png`. Added `youtube.example.json` placeholders. No real Google data, credentials, cookies, private bookmarks or private library names in assets/docs/Git.
- Validation: `tests/test_youtube.py` (15 tests) covers URL handler normalization/rejections, provider/news extraction, guest offline mode, fake API calls, OAuth PKCE URL/exchange/token privacy/sign-out, local bookmark privacy, Chromium profile/command isolation, app rendering and controls/Spotlight, Home launch, no-display honest messages, trailer canonicalization and Aviation/News integrations. Full regression suite: **540 tests OK** in 113.867 s. Real Google OAuth/API and physical display remain unverified; no deployment, `main` merge, R510 service change or system security change was performed.

### Cast / Multi-Device & Settings (Milestone 7, 2026-12-28)

- Added `casting.py`, `cast_screen.py`, `jellyfin.py` and `tests/test_cast_jellyfin.py`; added Play On from movie/episode detail (`O`) and Settings pages 2–3 (default destination, quality, direct play, transcoding limit, Discover, discovery, paired devices, forget/disconnect, clear history). Verified-only availability; optional read-only Jellyfin helpers; no R510 changes or deployment. Tests: `tests/test_cast_jellyfin.py` (8 OK).

### Traditional Numeric Channel Tuning (Milestone 8, 2026-12-28)

- Added `channel_entry.py` and `tests/test_numeric_tuning.py` (10 tests OK). Numeric entry collects 3 digits for CH 00–999 with leading zeros, configurable 1.2 s timeout (`CATFLIX_CHANNEL_ENTRY_TIMEOUT` / `MATTFLIX_CHANNEL_ENTRY_TIMEOUT`), Enter/keypad Enter confirmation, Backspace, Escape cancel, upper-right Midnight overlay with channel name or `Channel unavailable`, no intermediate tuning, guide selection jump without tuning, CH 00 direct read-only vs explicit guide interactive VulnWatch, input isolation in settings/search/interactive apps, and Last Channel toggle on `Z` with persisted `previous_channel`.
- Updated README keyboard controls/env docs, CH 99 Customer Information Network instructions/announcements and legacy digit tests to the new timeout/Enter contract. Full regression suite: **583 tests OK** in 117.198 s. Virtual Linear TV was still unimplemented at this checkpoint; it is implemented in Phase 3 below. No deployment, R510 change or merge performed.

### Generic Remote Support (Phase 1, 2026-12-28)

- Added `remotes.py` (`RemoteManager`, `RemoteProfile`, `RemoteDevice`, read-only sysfs discovery, key-name mapping, default profiles, private `~/.config/catflix/remotes.json` mode 0600 with `MATTFLIX_REMOTES_CONFIG` precedence, duplicate suppression, connection/reconnection tracking) and `remote_wizard.py` (Settings > Remotes wizard: profiles, discovery, button testing, custom assignments, identity bind, restore defaults).
- Supports Logitech Spotlight (legacy contextual behavior and Bluetooth>USB policy preserved), G60S Pro, M5Stack Cardputer ADV protocol (`mattflix-remote-v1`), standard keyboard and numeric keypad. G60S Pro and Cardputer defaults contain no guessed vendor/product/identity; binding uses only an observed discovery identity. Keyboard shortcut audit found F1/F6/F7 unused; the protocol uses those new aliases for Guide/Channel Up/Channel Down and reuses G/Z/Space/arrows/Enter/Esc/digits without conflict.
- Wizard wired into Home Settings page 1 (`REMOTES - DISCOVER, TEST & ASSIGN`) and modal app routing; custom assignments and Cardputer aliases pass through `_handle_remote_action`. Spotlight manager overrides are empty by default. Duplicate actions within 100 ms (configurable 0–1000 ms) are suppressed across remotes.
- Added `REMOTE-CALIBRATION.md` with the owner-run physical `evtest` procedure, no-guess G60S Pro rules, shortcut conflict audit, Cardputer firmware URL (`https://github.com/Mattjhagen/MattFlix-Remote`) and HID table. No udev, permission, security, R510 or production changes.
- Validation: `python3 -m unittest tests.test_remotes -q` 13 OK; full suite **596 tests OK** in 116.714 s.

### Media Metadata Normalization and Bulk Review (Phase 2, 2026-12-28)

- Added `metadata_matching.py` (pure filename normalization/parsing and confidence decision) and `metadata_review.py` (bulk `MetadataReviewService` + `MetadataReviewScreen`), plus `tests/test_metadata_matching.py` (13 tests). `media_catalog.parse_movie_filename` / `parse_episode_filename` now use the shared normalizer.
- Normalization removes resolution/source/codec/audio/HDR/release-group tags, handles underscores/punctuation, detects release years without eating title numbers (`2001`, `1917`, `Blade Runner 2049`), detects `S01E02`, `1x02`, `Season 1 Episode 2`, `Episode N`, and strips/records numeric provider IDs (`tmdb`, `tvdb`, `imdb tt...`, trailing numeric bracket IDs). Original media files are never renamed.
- `metadata.py`: `MatchCandidate` now carries `original_title`, `confidence`, `match_type`, `year_delta`; added `MetadataService.suggest()` (scores search results with no auto-save); `lookup()` auto-saves only exact title/original-title matches with confidence >= 0.88, margin >= 0.12 and compatible year. Fuzzy, weak-year, low-confidence or multiple same-title candidates return `review`/`ambiguous` and are not saved. Detail page shows `REVIEW` badge, suggestion confidence and candidate percentages; existing manual `M` flow unchanged.
- Settings page 1 now has **METADATA REVIEW - CONFIRM SUGGESTIONS** opening a modal grouped by movie/series (episodes grouped by series). Keys: Up/Down, Enter fetch/confirm, Left/Right candidate, S suggest selected, A fetch batch of 10, X reset confirmation, F filter (ALL/NEEDS REVIEW/CONFIRMED), R refresh list, Esc close; Spotlight supported. Fetching suggestions never saves; only owner `confirm()` calls `set_manual_match`. Private files stay 0700/0600; no real titles/filenames/credentials are printed or committed.
- Validation: focused metadata/media-catalog/home/numeric/remote/cast tests 67 OK; full suite **609 tests OK** in 116.756 s. Real TMDB/R510 batch review remains an owner-run physical check; no network call was made by tests and no R510 change occurred.


### Virtual Linear Television (Phase 3, 2026-12-28)

- Added `virtual_tv.py` and `tests/test_virtual_tv.py` (12 tests). Virtual Linear TV channels CH 40–CH 46 (Comedy, Sci-Fi, Classics, Documentary, Late Night, Series, Shorts) and CH 48–CH 52 (Action, Drama, Thriller, Family, Animation) are enabled; CH 39 remains reserved and CH 47 Aviation Live remains in its original place between the two groups. Shuffle still excludes all cinema/virtual channels.
- Genre channels select only media with explicit verified genre metadata; CH 45 Series uses verified series episodes. File names are never used to infer a genre; empty/unverified channels report unavailable and are not scheduled. Availability is checked before scheduling/playback, missing scheduled files are shown honestly and never silently replaced, and only the tuned virtual channel starts a decoder.
- `VirtualTVStore` persists a deterministic seven-day wall-clock schedule in private state (`virtual_tv_schedule.json`, 0700 directory/0600 file) with exact slot start/end times, continuation slates and auto transitions. Existing non-empty schedules are preserved across restarts; empty channels rebuild when verified media appears. Guide listings and previews stay decoder-free and show actual titles, descriptions, start/end times and `LINEAR TV PREVIEW`.
- `channels/cinema.py` + `cinema.py`: Start Over (`R`/`B`) is an independent session inside the channel and never edits the schedule; Watch Live (`V`) resyncs to the broadcast clock; Go Live returns from Start Over; Watch Later (`W`) uses the existing private cinema watchlist; Program Info (`I`) shows verified description, genres and poster with honest no-metadata fallback; the `O` options menu exposes all actions; Cast opens the existing verified-only Play On chooser. Interim phase names during implementation were “Start Over / Watch Live / Watch Later / Info / Cast”.
- Tests cover registry/CH47 order, persistence/privacy/restart, no-invented-genre and missing-file handling, guide times/upcoming lists/episode transitions, Start Over/Go Live independence, key/menu/watchlist flow, broadcast boundary auto transition and ended slate, metadata/info/poster/unavailable slates, verified cast screen, no-decode for unwatched channels and switch cleanup.
- Validation: focused `tests.test_virtual_tv tests.test_cinema tests.test_live_video tests.test_v2 tests.test_navigation_v24` → 100 tests OK; full suite `python3 -m unittest discover -s tests -q` → **621 tests OK** in 125.984 s. No network, R510, TMDB, physical console/cast/remote or production change was performed.


### Final Integratover -s tests -q` → **621 tests OK** in 125.984 s. No network, R510, TMDB, physical console/cast/remote or production change was performed.


### Final Integration Audit and Launcher Handoff (Phase 4, 2026-12-28)

- Added `V2.5-INTEGRATION-AUDIT.md` with the phase 1–4 commit map, preserved-channel/feature audit, validation evidence, remaining owner-run checks, and owner-approved launcher installation/rollback instructions. README V2.5 section links to it.
- Audit: 55 unique tunable/guide/menu rows; CH 39 remains reserved; CH 47 Aviation Live remains between CH 46 Shorts and CH 48 Action; all 12 Virtual Linear TV channels have aliases and are excluded from shuffle; no previously registered channels were removed. Launcher scripts are unchanged on this branch and existing `catflix` / `CatFlix` names and production launchers are preserved.
- Launcher verification: `tests/test_release_launcher.py` 3 OK (temporary fixture install/rollback only), `bash -n` syntax checks passed, and both installer dry-runs passed. No launcher was installed or modified in production. For owner-approved V2.5 installation, use a dedicated `/home/matt/CatFlix-release-v2.5` checkout with `--ref feature/catflix-v2.5-live-tv`, verify with the documented commands, and roll back with `scripts/rollback-production-launcher.sh` (latest backup or explicit backup directory).
- Validation: full suite **621 tests OK** in 125.984 s; focused virtual/cinema/live/navigation 100 OK; release launcher 3 OK. No network, R510, TMDB, physical console/cast/remote, production launcher, security or deployment change occurred. Only `feature/catflix-v2.5-live-tv` is pushed to origin; `main` is untouched.
