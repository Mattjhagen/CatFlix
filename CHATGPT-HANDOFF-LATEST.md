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
- QuickLaunch implementation commit: **`204fda6 Add CatFlix QuickLaunch for Spotlight Top triple-click`** (6 files changed, 1952 insertions, 6 deletions).
- Spotlight battery implementation commit: **`e641ac1 Add Roku-style Spotlight battery notifications via BlueZ D-Bus`** (4 files changed, 1854 insertions, 9 deletions).
- Classic satellite guide implementation commit: **`6b5cafd Add classic satellite guide with extensible half-hour schedule`** (17 files changed, 1346 insertions).
- CH 99 Customer Information Network implementation commit: **`b7c3818 Add CH 99 Customer Information Network`** (23 files changed, 1920 insertions, 73 deletions).
- This handoff update is added in the follow-up commit on the same feature branch; after that commit the working tree is clean.
- **Not merged into `main`, not pushed, not released/published.** Merge and release wait for Matty's physical monitor acceptance.
- No destructive Git operations were performed; existing v2.1 work was preserved.
- Recovery checkpoint created before development:

```text
/home/matt/CatFlix-Recovery-20261224-141820-v22-preflight.tar.gz
SHA256: aba780419aec5594970ac5fb8fa320e5e7d80a26dafc3cd84d7b915bf1711db7
```

The existing `CATFLIX-HANDOFF-LATEST.md` (v2.1) is preserved as historical handoff material. This file is the current v2.2 + Bluetooth Spotlight + QuickLaunch + Spotlight battery notifications + classic satellite guide + CH 99 Customer Information Network handoff.

## Latest update: CH 99 Customer Information Network

Implementation commit: **`b7c3818 Add CH 99 Customer Information Network`** (23 files changed, 1920 insertions, 73 deletions).

### Design, programming and behavior

- **Reserved CH 99:** `channels/__init__.py` adds `{"key":"customerinfo", "number":"99", "name":"Customer Information Network", "station":"INFO"}` after CH 18, aliases (`99`, `ch99`, `channel99`, `customerinfo`, `customer info`, `ci`, `cin`, `info`, etc.), module mapping, and `SHUFFLE_KEYS` (CH 01–18 only). `schedule.py` maps station ID `INFO` and gives CH 99 honest placeholder titles. `catflix.py` handles aliases, menu entries, guide row/info/preview, banner/HUD, digit input, and CLI flags.
- **Original early-2000s satellite look:** deep navy/royal-blue backgrounds, golden headings, white text, retro gold-framed title cards (`SEGMENT NN/10` / `OFFLINE INSTRUCTIONAL TELEVISION`), TV-style end-of-chapter wipes, classic lower-third captions with `MR. WHISKERS` host badge, gold `BUTTON: TOP/NEXT/BACK` indicator, scrolling `ANNOUNCEMENTS` ticker, loop progress bar with next-chapter label, and CatFlix branding. Drawing uses only the navy/gold/cyan/dim/red guide palette and leaves HUD rows 0 and last clear for the app overlay.
- **Mr. Whiskers:** animated ASCII feline customer-service host with blinking eyes `( o.o )`/`( -.- )`, talking mouth, tie, pulsing buttons and waving paw. The Spotlight is an animated ASCII three-button remote; during the Spotlight chapter the active button is shown as a gold `SELECT_BAR` block while its function is explained (`Top`, `Next`, `Back`, `Top`, `Top`, then no button). All three button labels stay visible in full and compact views.
- **10 chapters / 300 seconds:** welcome (12 s), Spotlight remote controls (48 s), navigating the classic guide (30 s), changing channels and selecting programming (30 s), pause/shuffle/performance modes (30 s), Bluetooth pairing and remote battery information (30 s), QuickLaunch triple-click (30 s), troubleshooting (30 s), promotional channel previews (30 s), upcoming features (30 s). Chapter starts: 0, 12, 60, 90, 120, 150, 180, 210, 240, 270; loops at 300 s. All instructions are taken from implemented/verified features (Eco/Balanced/Smooth, shuffle 30–90 s, speed 0.25×–4.0×, read-only BlueZ battery thresholds and explicit charging only, QuickLaunch disabled by default with 1000 ms tty4 gesture, troubleshooting flags).
- **Honest roadmap:** the upcoming chapter and `ROADMAP_ITEMS` say `PLANNED ONLY - NOT AVAILABLE YET`, `ROADMAP ONLY - NOT IN THIS BUILD` and `PLANNED - NOT AVAILABLE YET`; planned items are CatFlix Studio AI schedule feed / ready `ScheduleProvider` API, real `actual=True` schedule data, and expandable CH 99 chapters. No unfinished feature is advertised as available.
- **Guide, previews and tuning:** CH 99 appears at the end of the guide with station `INFO`, selected info `OFFLINE INSTRUCTIONAL LOOP - 5 MIN`, placeholder `~` schedule entries, and an animated clipped live preview (`CH 99 CUSTOMER INFO`, Mr. Whiskers, compact `[TOP] [NEXT] [BACK]` remote, captions, scrolling ticker). The preview is also used in the retro TV menu and is safe at tiny sizes. `9` followed by `9` tunes CH 99 in playback and guide; a single `9` still tunes CH 09 immediately and a timeout never retunes it. CH 99 tuning shows the classic channel banner (`CH 99`, `INFO`, placeholder program) and HUD `CH 99 · Customer Information Network` / `ECO · INFO MODE ENABLED`.
- **Shuffle:** `ShowController` gained `ci_in_shuffle=False`; `_next_shuffle_key()` rotates `SHUFFLE_KEYS` (CH 01–18) and appends `customerinfo` only when opted in. `CatFlixApp` accepts/passes `ci_in_shuffle`; CLI adds `--ci-in-shuffle` / `--no-ci-in-shuffle` and env `CATFLIX_CI_IN_SHUFFLE=1|0`. CH 00 remains always excluded; CH 18 options are unchanged. Cat Mode uses the same default exclusion.
- **Offline, time-based, extensible:** no network imports/calls, no AI model and no external feed are used by CH 99; smoke test patches `socket.socket` to fail during rendering. Animation and chapter timing use elapsed time only, compatible with Eco 12 FPS. `InstructionSegment`, `SEGMENTS`, `loop_seconds()`, `segment_at()`, `beat_at()`, `promo_channels()`, `CustomerInformationChannel(..., segments=...)` support adding/reordering chapters offline. CH 18 news activation remains off while CH 99 plays or is previewed.
- **Preserved behavior:** existing v2.2 guide/news/CH 00, Bluetooth/USB Spotlight, QuickLaunch, battery notifications, VulnWatch integration, Eco/Balanced/Smooth, Cat Mode, terminal restore, plus all 18 prior channels. No R510 production services, display/console viewport settings, Bluetooth settings, shell startup files or nested `/home/matt/CatFlix/CatFlix` were modified. No push/merge was done.

### CH 99 files and assets

- New: `channels/customer_info.py` (data-driven 10-chapter loop, layouts, Mr. Whiskers, full/compact remote, promo/roadmap cards, preview, `CustomerInformationChannel`), `tests/test_customer_info.py` (16 tests).
- Modified: `channels/__init__.py` (CH 99 registry/aliases/`SHUFFLE_KEYS`/module mapping), `schedule.py` (INFO station ID, CH 99 placeholders), `engine.py` (`ci_in_shuffle`, shuffle keys), `catflix.py` (preview/guide/menu/input/CLI/banner integration), `tests/test_v2.py`, `tests/test_cli.py`, `tests/test_v22.py`, `tests/test_guide_satellite.py` (updated for 19 entries, new wrap ordering and CH 99 name/row behavior), `scripts/recordings/channels.json` (`customer-info` GIF spec), `scripts/capture_v22_screens.py` (live CH 99 and guide CH 99 captures), `scripts/recordings/README.md`, `README.md`.
- Added live assets: `assets/v22/customer-info-80x30.png`, `assets/v22/guide-ch99-80x30.png`, `assets/gifs/customer-info.gif` (26 s, 120×36, 15 FPS capture, 390 frames captured / 375 optimized, 1.50 MB). Existing v2.2 screenshots were recaptured with the current app to include CH 99 guide/menu behavior. Visual inspection of the PNGs and GIF frames (title card, welcome, NEXT highlight) confirmed the blue background, Mr. Whiskers, three-button remote, lower third, progress bar, announcements ticker and 80×30 fit. No private/real calendar or task data is present.

### CH 99 checks and results

- `python3 -m py_compile` passed for `battery.py catflix.py engine.py news.py quicklaunch.py schedule.py spotlight.py sprites.py channels/*.py tests/*.py scripts/record_gifs.py scripts/benchmark_profiles.py scripts/render_v21_screenshots.py scripts/capture_v22_screens.py`; `git diff --check` clean.
- Full suite: `python3 -m unittest discover -s tests -q` → **Ran 233 tests in 48.753s — OK** (exit 0). `tests/test_customer_info.py` alone: **16 tests OK**; CH 99 + guide satellite subset: **31 tests OK**.
- Real PTY Eco 80×30 CH 99 benchmark (`scripts.benchmark_profiles.run_profile('eco', '99', 15.0, cols=80, rows=30)`): target/actual **12 / 11.99 FPS**, **0 of 178 dropped**, external CPU **3.52%**, internal CPU **2.56%**, peak RSS **38,956 KB (~38.9 MB)**, max frame gap **85 ms**, exit 0. Single run on this machine; not a general guarantee.
- GIF generation: `scripts/generate-previews.sh --only customer-info` recorded live CH 99 at 120×36 and wrote `assets/gifs/customer-info.gif` (1.50 MB). Live PNGs captured through private tmux PTY via `scripts/capture_v22_screens.py --out assets/v22`.

### CH 99 limitations and unverified physical items

- **No physical 80×30 console acceptance was performed in this session.** The 80×30 layout, HUD-safe rows, palette, ASCII fallback, responsive sizes, animated preview clipping, remote highlights and guide row were verified by unit/headless tests, live tmux PNGs and GIF frames, not by viewing the physical Kali monitor. Final spacing/readability on the physical console remains for Matty to confirm.
- `CustomerInformationChannel` uses a text-layout renderer verified at 120×36 for the GIF; the GIF is not a physical-monitor recording. Existing tty4 CatFlix process (if still running from an earlier session) was not killed; no display/framebuffer/kernel console settings or R510 services were changed.
- The roadmap remains honest placeholder content: no real AI schedule feed, no live external provider and no real `actual=True` guide data exist yet. No AI/network is required for CH 99.
- No push, merge to `main`, deployment or release was done.

### CH 99 physical acceptance commands

```sh
cd /home/matt/CatFlix
git branch --show-current     # feature/catflix-v2.2-broadcast-update
git log --oneline -3          # b7c3818 CH 99 implementation + handoff commit
./catflix.py --no-logo --mode eco --channel 99
./catflix.py --ascii --no-logo --mode eco --channel 99
./catflix.py --no-logo --mode eco --open-guide   # select 99, check preview/info
python3 -m unittest tests.test_customer_info tests.test_guide_satellite tests.test_v22 tests.test_cli -q
python3 -m unittest discover -s tests -q
```

Manual checks: CH 99 opens with the retro title card, then Mr. Whiskers, the three-button remote, lower third, progress bar, scrolling announcements and offline footer at 80×30; watchdog/visual checks confirm the title card lasts about 1.8 s and chapters advance at 0 s, 12 s, 60 s, 90 s, 120 s, 150 s, 180 s, 210 s, 240 s, 270 s and loop at 300 s; during Spotlight (12–60 s) Top highlights 12–20 s, Next 20–28 s, Back 28–36 s, Top 36–44 s, Top 44–52 s, and no button 52–60 s; press `9` then `9` during playback (single `9` stays CH 09 after timeout) and verify guide `9` then `9` jump, selected info `OFFLINE INSTRUCTIONAL LOOP - 5 MIN`, live preview and Enter watch; verify `S` shuffle never shows CH 99 by default and `--ci-in-shuffle` can include it; verify `↑`/`↓` wraps through CH 99 and CH 18/17; check HUD rows 0/last are not overwritten by channel text, ASCII mode uses ASCII glyphs, and the console restores on exit. Do not modify display/console viewport services, Bluetooth settings, R510 production services or nested `/home/matt/CatFlix/CatFlix` during acceptance.

The older classic-guide, battery, QuickLaunch and Bluetooth sections below are preserved as historical handoff material; their test counts and physical acceptance items remain as recorded at those times.

## Latest update: Classic satellite-receiver program guide

Implementation commit: **`6b5cafd Add classic satellite guide with extensible half-hour schedule`** (17 files changed, 1346 insertions).

### Design and behavior

- **Late-1990s / early-2000s satellite receiver look:** deep navy/royal-blue backgrounds (`NAVY`, `NAVY_PANEL`), gold branding and selected cells (`NAVY_GOLD`, `SELECT_BAR` black-on-yellow), white/pale-cyan text, single rectangular box borders, tight rows, no rounded cards. Original CatFlix branding only.
- **Header:** `▶ CATFLIX` brand and `CHANNEL GUIDE` across the top; local date/time, Eco/profile status, playback state, and Spotlight battery indicator (`BAT ...`) when available. Legend `~ PLACEHOLDER  * ACTUAL` fits where space permits.
- **Upper-left preview:** clipped live/animated preview in its own inner `Frame`, blitted cell-by-cell. CH 00 remains a safe information preview only (`SAFE PREVIEW - NO SESSION`); CH 18 keeps its real-news/fictional-anchor preview.
- **Upper-right selected program panel:** channel title, selected program title, description, `30 MIN` duration, and status (`NOW`/`UPCOMING`, `PLACEHOLDER PROGRAMMING` or `ACTUAL SCHEDULE`, optional provider status). Selected channel/program follows guide row and half-hour column navigation.
- **Full-width channel/program grid:** left column shows channel number and abbreviated station ID (`01 MICE`, `02 FISH`, ..., `18 NEWS`, `00 VULN`); remaining columns are current and upcoming half-hour slots (`6:30 AM NOW`, `7:00 AM`, ...). Channel/program cells are tightly arranged; selected program cell and selected channel cell use gold `SELECT_BAR`; selected column and time header are gold; current time header includes `NOW`. `~` marks placeholder programming and `*` marks actual scheduled entries. Larger terminals use 4/6/8/10 half-hour columns and adaptive 2/3-line grid rows; 80×30 keeps 4 columns, 15 visible rows, 1-line rows, and preserves the verified console metrics.
- **Navigation:** `↑`/`↓`/`j`/`k` select channel rows with automatic smooth scrolling; `←`/`→` move the selected half-hour program column inside the guide; `PageUp`/`PageDown`/`Home`/`End`, digits including two-digit `18`, `Enter`, `Esc`, `S`, `Space`, `H`, `Q` keep their existing behavior. Spotlight Next/Back/Top mappings are preserved. In playback, `←`/`→` still open the guide; Left/Right now select guide time columns while the guide is open.
- **Classic channel banner:** `draw_channel_banner()` shows a compact receiver banner for 4 seconds after manual channel changes (`CatFlixApp._tune()`, including digit entry, guide `Enter`, Spotlight Next/Back): gold channel-number/station badge, channel name, local time, and current program title/duration/placeholder-or-actual status. Existing `toast_text` behavior is preserved for compatibility; Cat Mode suppresses the banner with the rest of the UI. Banner timer uses raw monotonic elapsed time and is independent of frame rate.
- **Extensible schedule (`schedule.py`, standard library only):** `Program` dataclass (`actual`, `marker`, `kind_label`, duration/status/source), `ScheduleProvider.programs_for(items, slot_starts, now_ts)` interface returning `Program` objects or dicts per channel/slot, `build_guide_schedule()`, `current_program()`, `half_hour_slots()`, `slot_start()`, `format_slot_time()`, `station_id()`, and `program_status_text()`. Only explicit `actual=True` entries display as `ACTUAL SCHEDULE`/`*`; missing, malformed, or raising provider entries fall back to deterministic placeholder programming. Default placeholders are cached with `lru_cache`; default grid builds are cached per channel set/column count/half-hour base.
- **Preserved behavior:** all 18 channels, CH 00 reservation, CH 18 news, Spotlight input/QuickLaunch/Bluetooth/battery, Eco/Balanced/Smooth profiles, Cat Mode, terminal restore, VulnWatch guide return, and existing tests. No display/framebuffer/kernel console settings, R510 production services, Bluetooth settings, or shell startup files were changed.

### Guide files and assets

- New: `schedule.py`, `tests/test_guide_satellite.py` (15 tests covering schedule boundaries, station IDs, deterministic placeholders, actual provider + fallback, 80×30 layout, selected style/navigation, responsive sizes/ASCII, horizontal guide navigation, Spotlight, auto scrolling, channel banner show/dismiss/ASCII/Cat Mode/guide-Enter).
- Modified: `catflix.py` (guide rewrite, grid/time navigation, channel banner, schedule provider plumbing, app state/timer), `channels/__init__.py` (station IDs), `tests/test_v22.py` (updated selected-cell assertion), `scripts/record_gifs.py` (timed `key_events`), `scripts/recordings/channels.json` (`retro-guide` navigation timeline), `scripts/capture_v22_screens.py` (key support + banner capture), `scripts/recordings/README.md`, `README.md`.
- Regenerated live assets: `assets/v22/guide-80x30.png`, `assets/v22/guide-120x40.png`, `assets/v22/guide-news-80x30.png`, `assets/v22/news-80x30.png`, `assets/v22/news-120x40.png`; added `assets/v22/banner-80x30.png`; regenerated `assets/gifs/retro-guide.gif` (9.0 s, 135 captured frames, 0.37 MB, real Down/Right/Left key events). Visual inspection of the PNGs and a guide GIF frame confirmed the classic grid, gold selection cells, banners, CH 18 preview and larger-screen row layout.

### Guide checks and results

- `python3 -m py_compile ... schedule.py ...` and script checks passed; `git diff --check` clean.
- Full suite: `python3 -m unittest discover -s tests -q` → **Ran 217 tests in 48.457s — OK** (exit 0).
- Real PTY Eco 80×30 guide benchmark (`scripts/benchmark_profiles.py`, 15 s, `--open-guide`): **12 / 11.99 FPS, 0 of 179 dropped, external CPU 10.31%, internal CPU 9.70%, peak RSS 39.1 MB, max frame gap 84.8 ms, max key→present 15.4 ms**, exit 0. This includes the Right-arrow open action and full grid/preview rendering; no frame drops.
- Live PNG/GIF captures were generated through real tmux/PTY runs; screenshots are not physical-monitor photographs.

### Guide limitations and unverified physical items

- **No physical 80×30 console acceptance was performed in this session.** The classic grid, 80×30 geometry, gold selection, banner (Unicode and ASCII), CH 18 preview and scrolling were verified by unit tests, headless row inspection, live tmux PNGs and a GIF frame, not by viewing the physical monitor. Final spacing/readability on the physical console remains for Matty to confirm.
- **No real schedule/AI feed exists yet.** Actual scheduled programming (`actual=True`, `*`, gold/cyan status) is proven with fake providers and unit tests only; the shipped guide shows clearly marked placeholder programming. Future CatFlix Studio AI can implement `ScheduleProvider.programs_for()` and pass `CatFlixApp(..., schedule_provider=...)`; no network or AI service is contacted by the current guide.
- The 15 s guide run measured higher CPU than the earlier 202-test handoff's old guide because the new grid draws many tightly arranged channel/program cells; it still holds Eco 12 FPS with zero drops and placeholder/grid caching. Single-run measurements are not a universal guarantee.
- Existing tty4 CatFlix PID `3416699` from the earlier handoff was not killed; no system display, Bluetooth, shell startup or R510 changes were made.

### Guide physical acceptance commands

```sh
cd /home/matt/CatFlix
git branch --show-current     # feature/catflix-v2.2-broadcast-update
git log --oneline -3          # 6b5cafd guide implementation + handoff commit
./catflix.py --channel fireplace --no-logo --mode eco --open-guide
./catflix.py --ascii --channel fireplace --no-logo --mode eco --open-guide
./catflix.py --channel fireplace --no-logo --mode eco   # press Down/Up to see banner
python3 -m unittest tests.test_guide_satellite tests.test_v22 tests.test_battery -q
```

Manual checks: header brand/date/time/battery; gold selected program cell and selected channel cell; clipped preview upper-left; selected title/description/duration/status upper-right; channel number + station ID column and half-hour columns; `↑/↓` row scrolling and `←/→` half-hour selection; Enter watches; Esc returns; `~ PLACEHOLDER * ACTUAL` legend; CH 00 safe preview and CH 18 live preview; `Down/Up` channel changes show the classic banner for 4 seconds; ASCII borders/markers at 80×30; no clipping; terminal restores on exit. Do not edit display/framebuffer/service settings or R510 during acceptance.

## Latest update: Roku-style Spotlight battery notifications (BlueZ D-Bus)

Implementation commit: **`e641ac1 Add Roku-style Spotlight battery notifications via BlueZ D-Bus`** (4 files changed, 1854 insertions, 9 deletions).

### Live read-only BlueZ findings

- Selected connected Spotlight object: `/org/bluez/hci0/dev_F1_37_2F_5C_39_D2` (`F1:37:2F:5C:39:D2`), `org.bluez.Device1.Connected = true`, `org.bluez.Battery1.Percentage = 100`, `org.bluez.Battery1.Source = "GATT Battery Service"`.
- No `org.bluez.Battery1.Charging` or `Status` property is exposed on this hardware/profile, so the feature reports `charging=unknown (not exposed by BlueZ Battery1)` and never infers charging from percentage. `Charging`/`Status` are read only if an OS/hardware profile exposes them explicitly.
- Stale bonded `dev_F1_37_2F_5C_39_D0` is disconnected and has no `Battery1` interface; `busctl --system tree --list org.bluez` also lists unrelated devices. The backend selects the sysfs-discovered/connected Bluetooth Spotlight (`.D2`) and refreshes from BlueZ device property signals globally so a reconnect under another object path is not missed; snapshot matching keeps notifications Spotlight-only.
- `busctl --system get-property` works unprivileged; `busctl monitor` was access-denied (`BecomeMonitor failed: Access denied`), while `gdbus monitor --system --dest org.bluez` works read-only. The feature uses one-shot `busctl --system tree --list`/`get-property` plus one `gdbus monitor` event stream with no periodic polling.
- No system Bluetooth settings, pairing, udev, permissions, services, controller files or R510 production services were modified. No existing process was killed.

### Implementation decisions

- **Read-only event-driven backend:** `battery.py` (`BlueZBatteryBackend`, `BatteryMonitor`) reads `org.bluez.Device1.Connected`, `org.bluez.Battery1.Percentage`, `Source`, and optional explicit `Charging`/`Status` through `busctl --system get-property` with bounded timeouts. The initial snapshot runs on a background `catflix-battery` thread; updates come from `gdbus monitor --system --dest org.bluez` lines for BlueZ `Battery1`/`Device1` `PropertiesChanged`, `InterfacesAdded` or `InterfacesRemoved` signals. On monitor exit it refreshes once and reconnects with bounded exponential backoff (no polling loop).
- **Explicit charging only:** charging is `True`/`False` only from an exposed `org.bluez.Battery1.Charging` boolean or a charging `org.bluez.Battery1.Status`; absent properties mean `None`/unknown. Increasing percentage alone never sets charging. Charging memory resets on disconnection.
- **Event state machine:** `BatteryStateMachine` emits connection (`Connected - N%`), disconnection, percentage change, low (`<= 20%`), critical (`<= 10%`), and verified charging events. Thresholds emit once per crossing and reset after rising; duplicate/identical snapshots and transient unavailable/D-Bus failure states do not fake disconnects or spam events. The first connected sample emits the connection event with percentage and updates thresholds without duplicating them.
- **Roku-style notifications:** compact upper-right bordered cards (`draw_battery_notification` in `catflix.py`), max width 30, wrapped body, ASCII-safe text and `+---+` borders under ASCII frames. `CatFlixApp` queues notifications (active + up to 3 pending, duplicate-suppressed) and displays each for **5.0 seconds** using raw monotonic elapsed time; notifications overlay playback and the guide without clearing state. Cat Mode skips the battery monitor and suppresses notifications; `--no-spotlight` / `CATFLIX_DISABLE_SPOTLIGHT=1` disables battery monitoring with Spotlight input.
- **Guide indicator:** the guide header includes `BAT [####] 100%` in ASCII or `BAT ▰▰▰▰ 100%` in Unicode, `CHG ...` only for verified charging, `BAT OFF` when disconnected and `BAT --` when unavailable, with low/critical warning styling; compact fallback on narrow layouts. It fits before the clock at the physical 80×30 viewport.
- **Diagnostics:** `./catflix.py --diagnostics` adds the read-only `Spotlight battery (BlueZ D-Bus)` section (enabled, interface, event monitor/`busctl` availability, `battery_available`, percentage, connected, charging/source, `Source`, `device_path`, `address`, error). `BatteryMonitor.diagnostics_lines()` reports runtime monitor state, refreshes, restarts, events, last event, percentage/connected/charging and device path. Diagnostics never writes Bluetooth properties.
- **Preserved behaviour:** Eco/Balanced/Smooth profiles, Spotlight input/QuickLaunch, v2.2 guide/CH 18/CH 00, Cat Mode, terminal restore and VulnWatch handoff are unchanged. Bluetooth work runs off the UI thread; no Bluetooth settings or R510 controller code were changed.

### Battery files

- New: `battery.py` (787 lines: BlueZ backend, snapshot/notification types, state machine, event monitor, indicator/diagnostic helpers), `tests/test_battery.py` (809 lines, 24 tests).
- Modified: `catflix.py` (guide battery indicator, upper-right notification drawing, app monitor/queue/5-second timer/lifecycle, diagnostics), `README.md` (battery docs, tests, live verification and physical acceptance), `CHATGPT-HANDOFF-LATEST.md` (this update, follow-up commit).

### Battery tests and checks

- Full suite: `python3 -m unittest discover -s tests -q` → **Ran 202 tests in 48.091s — OK** (exit 0).
- Battery suite: `python3 -m unittest tests.test_battery -q` → **Ran 24 tests in 0.232s — OK** (exit 0).
- `python3 -m py_compile battery.py catflix.py engine.py news.py quicklaunch.py spotlight.py sprites.py channels/*.py tests/*.py scripts/record_gifs.py scripts/benchmark_profiles.py scripts/render_v21_screenshots.py scripts/capture_v22_screens.py` passed; entry-point scripts compiled; `git diff --check` clean; `./catflix.py --diagnostics` live section verified (`battery_available=yes percentage=100%`, `connected=yes`, `charging=unknown (not exposed by BlueZ Battery1)`, `source=GATT Battery Service`, `device_path=/org/bluez/hci0/dev_F1_37_2F_5C_39_D2`, `address=F1:37:2F:5C:39:D2`).
- `tests/test_battery.py` covers: BlueZ `Battery1` percentage/source and `Device1` connection parsing; read-only `busctl` calls only (no writes/connect); live Spotlight object selection over stale/dev-disconnected objects and modalias/connected fallback; explicit `Charging`/`Status` only and no charging inference from rising percentage; charging reset across disconnect; connection/disconnection/percentage/low/critical/charging dedupe and threshold reset; transient unknown/unavailable handling; `gdbus monitor` signal filtering and refresh count; monitor lifecycle/start-stop/missing command/restart backoff; 5-second sequential queue/dismissal and duplicate suppression; guide indicator full/compact Unicode/ASCII layouts at 80×30 and narrow sizes; upper-right card rendering/border/wrapping/ASCII; app monitor start/poll/Cat Mode suppression; guide rendering with battery snapshot; diagnostics.

### Battery limitations and unverified physical items

- **No physical battery-change event was observed in this session.** The live hardware was at 100% and exposed no charging property. Disconnect/reconnect, percentage-drop, low, critical and verified-charging notifications are covered by automated tests with fake snapshots/backend/monitor only. Charging cannot be physically verified until hardware/BlueZ exposes an explicit charging property; it must remain `unknown` otherwise and never be inferred.
- **Physical console UI was not viewed.** 80×30 and narrow layouts, ASCII fallback, card sizing and guide header placement were verified headlessly/unit tests and via rendered row text, not on the physical monitor. Physical acceptance should confirm the card, 5-second dismissal, guide indicator and no clipping at 80×30.
- Live event monitor startup/state (`monitoring`) and one-shot snapshot were verified read-only; a real BlueZ `PropertiesChanged` cycle was not triggered. No Bluetooth setting, pairing, R510 service, udev, systemd or shell file was modified.

### Battery physical acceptance commands

```sh
cd /home/matt/CatFlix
git branch --show-current     # feature/catflix-v2.2-broadcast-update
./catflix.py --diagnostics    # check Spotlight battery section: 100%, connected=yes, charging unknown
python3 -m unittest tests.test_battery tests.test_v22 tests.test_quicklaunch tests.test_spotlight -q
./catflix.py --channel fireplace --no-logo --mode eco
./catflix.py --channel fireplace --no-logo --mode eco --open-guide
./catflix.py --ascii --channel fireplace --no-logo --mode eco --open-guide
```

Manual checks: startup shows `SPOTLIGHT Connected - ...%` upper-right and dismisses after 5 seconds; guide header shows `BAT [####] 100%` (ASCII) or `BAT ▰▰▰▰ 100%` (Unicode) without clipping at 80×30; letting the Spotlight sleep/power off shows `Disconnected`/`BAT OFF`, reconnecting shows a new connection event; existing remote controls work and Eco stays 12 FPS; quitting restores the console. Do not expect a charging card on current hardware because BlueZ does not expose charging. No Bluetooth or R510 settings should be changed.

## Latest update: CatFlix QuickLaunch — Spotlight Top triple-click

Implementation commit: **`204fda6 Add CatFlix QuickLaunch for Spotlight Top triple-click`** (6 files changed, 1952 insertions, 6 deletions).

### Verified hardware and existing shell findings

- User-verified hardware: direct Bluetooth Spotlight `046d:b503` (bus `0005`); Top button `EV_KEY BTN_LEFT (272)`; long holds enter motion-pointer mode instead of producing sustained button events; two physical triple-click tests succeeded at **520 ms** and **632 ms**.
- Existing physical shell inspected **read-only**: `/usr/bin/zsh` interactive login shell on tty4, PID `3299934`; `~/.zshrc` has a custom `precmd()` and zsh-syntax-highlighting/autosuggestions hooks, with no QuickLaunch integration; `~/.zprofile` sources `~/.profile`. No shell startup file was modified.
- No permissions, udev rules, systemd units, Bluetooth pairing, R510 services, display/framebuffer configuration or `catflix-viewport.service` were modified. No existing process was killed.
- At handoff time the physical tty4 had CatFlix PID `3416699` (`python3 /home/matt/.local/bin/CatFlix --eco`) running; it still owned tty4 foreground and the Spotlight pointer grab. It must exit normally (`q`) before physical QuickLaunch acceptance. A tmux development session also existed in this tool environment. Our tool session itself has `TMUX` set, so QuickLaunch status/diagnostics run here report `env_block=TMUX is set`; the physical tty4 shell must be checked from its own console environment.
- QuickLaunch state at handoff: **disabled** (`~/.config/catflix/quicklaunch.enabled` absent); shell integration **not installed/sourced** in `~/.zshrc`; no QuickLaunch listener running.

### Implementation decisions and safety model

- **Shell integration instead of a privileged daemon:** `scripts/catflix-quicklaunch.zsh` uses zsh `precmd`, `preexec`, `zshexit` and `add-zsh-hook`. `precmd` starts a background `scripts/catflix-quicklaunch listen` process through a process-substitution pipe (`exec {fd}< <(...)`) and registers `zle -F $fd`; `preexec` stops the listener and releases its grab before **any** foreground command; `zshexit` cleans up. `catflix-quicklaunch-unload` removes hooks and stops the listener.
- **No terminal injection:** the listener writes only `LAUNCH\n` to its internal pipe. A `zle -F` handler reads that notification, calls `zle -I`, verifies the ZLE buffer, runs `run.sh --eco` (or `CATFLIX_QUICKLAUNCH_BIN` for tests) directly in the foreground, then restarts the listener and redraws the prompt via `zle reset-prompt`. No xdotool, TIOCSTI, `print -z`, shell `eval` or synthetic keystrokes are used.
- **Partial input protection:** private PTY testing showed zsh does not expose `BUFFER`/`LBUFFER` directly inside a `zle -F` handler. The integration registers a ZLE widget (`_catflix_quicklaunch_capture_buffer`) and invokes it from the handler to read the current buffer. If the buffer is non-empty, CatFlix is not launched and the user's line is preserved. If the widget cannot be invoked, the handler fails safe and does not launch.
- **Only while idle:** `preexec` stops the listener before every command, so it never interrupts active commands, VulnWatch, SSH, tmux or Freebuff. Target defaults to `/dev/tty4` (`CATFLIX_QUICKLAUNCH_TTY` overrides for tests only). `TMUX`, `SSH_CONNECTION`, `SSH_TTY`, `FREEBUFF`, `CODEBUFF` and `STY` are rejected by both shell integration and listener.
- **Foreground/ownership check:** `quicklaunch.shell_is_idle()` verifies the owner shell is alive, its `/proc/<pid>/fd/0` resolves to the target TTY, and `/proc/<pid>/stat` field `tpgid` equals the shell process group. This reliably detects a busy terminal in real tty4 and private PTYs without opening the TTY for ioctl (the local PTY harness returned `ENOTTY` from `tcgetpgrp`). The main listener loop also checks this at most once per second while idle and exits if the shell is no longer idle.
- **Gesture:** `TripleClickGesture` uses monotonic timestamps. Only pointer-role `BTN_LEFT` (272) keys are observed; three presses within **1000 ms** from the first trigger; duplicate press events within **25 ms** are ignored; presses after timeout/trigger reset silently. Movement, releases, key repeats, unrelated roles/codes and incomplete gestures do not launch.
- **Device ownership:** `spotlight.py` gained optional `roles`, `press_observer` and `emit_actions` hooks. QuickLaunch passes `roles=("pointer",)`, `emit_actions=False`, and a press observer, so it owns only the validated Spotlight pointer interface and never opens the keyboard/buttons role or unrelated devices. Discovery, Bluetooth `046d:b503` preference, USB `046d:c53e` fallback, validation and sleep/disconnect/reconnect recovery are inherited unchanged. On trigger the input reader is stopped (release/close) **before** `LAUNCH` is written; while CatFlix runs there is no QuickLaunch listener competing for input.
- **Duplicate prevention:** a per-user non-blocking `flock` listener lock (`~/.cache` or `$XDG_RUNTIME_DIR` `catflix-quicklaunch.lock`, override `CATFLIX_QUICKLAUNCH_LOCK_FILE`) blocks a second listener; `find_catflix_processes()` scans `/proc` for this user's `python3 .../catflix.py`, `CatFlix`, and `scripts/vulnwatch-catflix` processes (never matching `catflix-quicklaunch`) and blocks launch while any exist. Listener `start()` also verifies the pointer grab is held at trigger time before launching.
- **Explicit enable/disable and diagnostics:** `scripts/catflix-quicklaunch enable` creates `~/.config/catflix/quicklaunch.enabled` atomically; `disable` removes it and sends `SIGTERM` to an active listener PID only after verifying its `/proc/<pid>/cmdline` is a QuickLaunch `listen` process. `status` and `diagnostics` report enable state, target/current TTY, environment block, shell integration detection (read-only `~/.zshrc` scan), shell idle reason, listener lock/PID, running CatFlix/VulnWatch instances, gesture settings and Spotlight diagnostics. Diagnostics never grab devices.

### QuickLaunch files

- New: `quicklaunch.py` (gesture, state, lock, process scan, idle/TTY checks, listener, diagnostics), `scripts/catflix-quicklaunch` (CLI: enable/disable/status/diagnostics/listen), `scripts/catflix-quicklaunch.zsh` (optional zsh integration), `tests/test_quicklaunch.py` (13 tests).
- Modified: `spotlight.py` (optional role filter, press observer, emit-actions switch), `README.md` (QuickLaunch docs, tests, acceptance, measurements), `CHATGPT-HANDOFF-LATEST.md` (this update).
- No changes to `catflix.py`, `engine.py`, channels, R510 controller behavior, system files or shell startup files.

### QuickLaunch tests and checks

- Full suite: `python3 -m unittest discover -s tests -q` → **Ran 178 tests in 47.587s — OK** (exit 0).
- QuickLaunch + Spotlight suite: `python3 -m unittest tests.test_quicklaunch tests.test_spotlight -q` → **Ran 42 tests in 10.035s — OK** (exit 0).
- `python3 -m py_compile` passed for `catflix.py`, `engine.py`, `news.py`, `quicklaunch.py`, `spotlight.py`, `sprites.py`, `channels/*.py`, `tests/*.py`, `scripts/record_gifs.py`, `scripts/benchmark_profiles.py`, `scripts/render_v21_screenshots.py`, `scripts/capture_v22_screens.py`, `scripts/vulnwatch-catflix`, `scripts/catflix-quicklaunch`.
- `zsh -n scripts/catflix-quicklaunch.zsh`, `bash -n run.sh scripts/generate-previews.sh scripts/vulnwatch-catflix`, and `git diff --check` passed.
- `tests/test_quicklaunch.py` covers: verified 520 ms / 632 ms timings; single/double/slow/incomplete clicks; duplicate press events; ignored pointer movement, unrelated roles and non-BTN_LEFT codes; environment and target-TTY checks; real PTY idle vs busy foreground detection; real `SpotlightInput` with fake devices showing only the pointer role is opened (buttons/keyboard role never opened), Bluetooth disconnect/reconnect, grab release before `LAUNCH`; duplicate listener lock and existing CatFlix/VulnWatch blocking launch; disabled and environment-blocked listener start; CLI enable/status/diagnostics/disable and `disable` stopping a locked dummy listener; zsh PTY lifecycle (listener start, `preexec` stop, direct `--eco` stub launch, return to prompt and listener restart, partial-buffer preservation via the ZLE widget, unload cleanup, tmux block).
- The zsh PTY lifecycle test uses a fake listener CLI and stub CatFlix command to simulate `LAUNCH` and foreground execution; the real listener test uses fake Spotlight device pipes. Physical hardware/Pty acceptance remains pending.

### Measured idle resource usage

- Method: isolated private-PTY zsh prompt with a clean environment, running the real `scripts/catflix-quicklaunch listen` with real Spotlight discovery/`SpotlightInput`, reading `/proc/<pid>/stat` and `/proc/<pid>/status` over 10 s.
- Result: **3 CPU ticks over 10 s** (30 ms at `SC_CLK_TCK=100`) = **0.30% of one core**; **RSS 18,308 KB → 18,328 KB (~18.3 MB)**.
- The existing tty4 CatFlix PID `3416699` held the pointer grab during the measurement, so the listener's grab was unavailable (`EBUSY`); this is a single-run harness measurement, not a physical grab-held measurement. The idle loop is event-driven `select` with a 1 s rescan and 1 s liveness check. Re-measure on physical tty4 after closing other CatFlix instances if desired.

### Physical QuickLaunch acceptance commands

The integration can be sourced temporarily into the existing tty4 zsh **without editing `~/.zshrc`**, so physical acceptance requires no startup-file approval. Permanent installation after approval is adding `source /home/matt/CatFlix/scripts/catflix-quicklaunch.zsh` to `~/.zshrc`.

```sh
cd /home/matt/CatFlix

# 1. Confirm branch/clean tree/git log (follow-up handoff commit is newest)
git branch --show-current     # feature/catflix-v2.2-broadcast-update
git status --short            # expected: no output
git log --oneline -3          # QuickLaunch implementation + handoff commit

# 2. On the physical tty4: exit the existing CatFlix normally with q so the
#    original zsh prompt returns. Do not kill unrelated processes.
ps -eo pid,tty,args | grep -E 'CatFlix|catflix.py|vulnwatch-catflix' | grep -v grep || true

# 3. At the tty4 zsh prompt, enable QuickLaunch and source the integration
#    temporarily in this shell (this does NOT edit ~/.zshrc):
scripts/catflix-quicklaunch enable
source /home/matt/CatFlix/scripts/catflix-quicklaunch.zsh

# 4. From another terminal, inspect the live tty4 listener if desired
#    (replace <TTY4_SHELL_PID>; env -u removes tmux/SSH variables from this
#    diagnostic process only):
# env -u TMUX -u SSH_CONNECTION -u SSH_TTY scripts/catflix-quicklaunch \
#   diagnostics --owner-pid <TTY4_SHELL_PID> --tty /dev/tty4 --no-spotlight

# 5. Automated checks
python3 -m unittest tests.test_quicklaunch tests.test_spotlight -q
python3 -m unittest discover -s tests -q

# 6. After acceptance cleanup on tty4 (leaves QuickLaunch disabled and
#    startup files unchanged):
catflix-quicklaunch-unload
scripts/catflix-quicklaunch disable
```

Physical manual checks:

1. **Incomplete gestures:** single Top click, double Top click, and slow triple click (total > 1000 ms) do not launch or type anything. The shell prompt stays usable.
2. **Triple-click launch:** three quick Top clicks within 1000 ms launch CatFlix in **Eco** mode in the same tty4 terminal. Press `q`: CatFlix exits, the original zsh prompt returns, and the listener restarts. Repeat a single click (nothing) and another triple click (launches again).
3. **Running controls:** while CatFlix runs, Top/Middle/Bottom, guide navigation and double-click pause/resume work as before; there is no competing listener or second CatFlix instance.
4. **Busy terminal:** run `sleep 5` at the tty4 prompt; triple-click Top during `sleep` — no launch, no interruption. After `sleep` exits, triple-click launches.
5. **Blocked environments / duplicates:** from SSH/tmux, status/diagnostics report `env_block` and the integration does not start a listener; with another CatFlix already running, triple-clicking at tty4 must not start a second instance.
6. **Bluetooth sleep/disconnect:** let the Spotlight sleep/disconnect and reconnect; triple-click must still launch and existing buttons must keep working.
7. **Live listener inspection:** typing any command at the integrated prompt (including `scripts/catflix-quicklaunch status`) stops the listener in `preexec` and restarts it when the prompt returns; inspect the live lock/PID from another terminal as shown in step 4.

### QuickLaunch limitations and unverified physical items

- **Physical QuickLaunch triple-click launch has not been performed on the physical tty4 console.** It is verified by automated tests and private-PTY integration tests with a fake listener/stub CatFlix. The physical zsh `zle -F` + registered-widget buffer check, `TERM=linux` 80×30 screen transition into CatFlix, and real Spotlight triple-click handoff remain for physical acceptance.
- **No shell startup file was modified**; `~/.zshrc` does not source the integration, QuickLaunch is disabled, and the existing tty4 CatFlix (PID `3416699` at handoff) was left running. The user must exit it normally (`q`) and either source the integration temporarily or approve adding the `~/.zshrc` line.
- The pointer grab was unavailable during the idle-resource measurement because existing CatFlix owned it; measure idle CPU/RSS again at the physical prompt if a grab-held figure is needed. Measurement is a single run on this machine.
- USB `046d:c53e` fallback and Bluetooth sleep/disconnect/reconnect are covered by existing Spotlight/QuickLaunch automated tests and fake-device listener tests, not by a physical QuickLaunch hardware test in this session.
- The `zle -F` buffer capture depends on interactive zsh ZLE widget support; it fails safe (no launch) if the widget cannot be invoked. No root, udev, systemd, permissions, Bluetooth pairing or R510 changes were made.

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

### Battery files (commit `e641ac1`)

- New: `battery.py`, `tests/test_battery.py`.
- Modified: `catflix.py` (guide header indicator, notification overlay/queue/lifecycle, diagnostics), `README.md` (battery docs/tests/acceptance), `CHATGPT-HANDOFF-LATEST.md` (this follow-up handoff commit).

### QuickLaunch files (commit `204fda6`)

- New: `quicklaunch.py`, `scripts/catflix-quicklaunch`, `scripts/catflix-quicklaunch.zsh`, `tests/test_quicklaunch.py`.
- Modified: `spotlight.py` (optional `roles`, `press_observer`, `emit_actions`), `README.md` (QuickLaunch docs/tests/acceptance/measurements), `CHATGPT-HANDOFF-LATEST.md` (QuickLaunch handoff, this follow-up commit).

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
| Classic satellite guide (CH 06 preview) | Eco | 12 / 11.99 | 10.31% | 9.70% | 39.1 MB | 179 / 0 | 84.8 ms | 15.4 ms (Right opens guide) |

All runs exited 0. The earlier pre-guide CH 18 optimization reduced Eco from 13.82% external CPU to 5.76%; the classic satellite guide adds tight grid rendering and measures 10.31% external CPU with zero dropped frames. The guide run passes `--news-offline` and previews CH 06; CH 18 preview activation is covered by tests.

## Known limitations

- **Physical monitor acceptance of v2.2 and the classic satellite guide is pending.** The physical Kali console findings from the user are: `/dev/tty4`, `TERM=linux`, framebuffer 1024×768, monitor signal 640×480, font 8×16, corrected 80×30; Fireplace, Spotlight and Eco 12 FPS passed on the physical display in v2.1, and `catflix-viewport.service` is installed. Post-reboot verification of that service and physical v2.2 guide/classic-grid/CH 18/Spotlight acceptance have not been performed here and must not be claimed. The guide's 80×30 layout, gold cells, channel banner and ASCII fallback were verified only in tests/headless captures/tmux PNGs/GIF frames.
- **Physical Spotlight battery acceptance is pending.** The live BlueZ snapshot (100%, `GATT Battery Service`, connected, device `.D2`) and event monitor startup were verified read-only, but no physical battery change, disconnect/reconnect cycle, low/critical drain, or explicit charging event was observed and the physical console UI was not viewed. Current hardware exposes no charging property; `charging=unknown` is the honest state and no charging notification is expected. 80×30 clipping, 5-second dismissal, card appearance and guide indicator remain for physical acceptance.
- **Physical QuickLaunch acceptance is pending.** Automated and private-PTY tests pass, but no physical triple-click launch was performed in this session. `~/.zshrc` was not edited, QuickLaunch is disabled, and the existing tty4 CatFlix PID `3416699` was left running at handoff; exit it normally (`q`) before acceptance. The idle measurement was taken without a pointer grab because existing CatFlix owned the pointer; grab-held idle usage and physical Bluetooth sleep/reconnect while idle await acceptance.
- No changes were made to `catflix-viewport.service`, systemd, graphics drivers, framebuffer, GRUB, display configuration, udev, Bluetooth pairing, system permissions, or R510 production services. No physical Spotlight button press or Bluetooth sleep/reconnect cycle was performed during the Bluetooth implementation session; raw button events were verified separately by the user with `evtest`. Bluetooth CatFlix integration/auto-reconnect await physical acceptance, and the existing CatFlix process owning `event10` must be closed before checking both grabs.
- News depends on third-party public feeds. Availability, XML format, rate limits and headline content can change. One feed per category is enabled; there is no full-article view, search or real-time push. Local Omaha/Nebraska news is optional and may be disabled. Long headlines are truncated in narrow lower thirds and bubble text wraps within the bubble limits.
- Offline mode can still show fresh cached headlines labelled `LIVE NEWS` until the 15-minute cache window ages; older cache is labelled `STALE CACHED NEWS`; no cache/network shows an honest offline label.
- The v2.2/guide screenshots and GIFs were captured with live network data at capture time; regenerating `catflix-news.gif` or the news guide capture later may show different headlines. The classic `retro-guide.gif` now uses real timed key events and the new 0.37 MB recording; the other 17-channel GIF gallery was not regenerated in this update. The guide's real scheduled-program mode is tested with fake providers only; there is no live AI schedule feed yet.
- CPU measurements are single-run PTY results on this machine; Smooth CH 18 (30 FPS) uses more CPU than Eco and may vary on other hardware. Physical 80×30 rendering appearance was verified only from captured PNG/GIF frames and prior physical console findings, not by viewing the physical monitor in this session.
- R510/VulnWatch deployment and SSH connection details remain outside this workspace and were not verified here. CH 00 remains a safe guide/return gateway with no monitoring session started by CatFlix.

## Exact physical acceptance commands

Run these **on the physical Kali console** (`/dev/tty4`, `TERM=linux`, 80×30 viewport). Do not edit or reload `catflix-viewport.service`, GRUB, framebuffer, graphics drivers or display configuration during acceptance.

```sh
cd /home/matt/CatFlix

# 1. Confirm branch, clean tree, version and diagnostics
git branch --show-current          # feature/catflix-v2.2-broadcast-update
git status --short                 # expected: no output
git log --oneline -4               # classic guide, battery, handoff commits
./catflix.py --version             # CatFlix 2.2.0
./catflix.py --diagnostics         # TERM, kernel/curses size, profile, Spotlight, SSH/tmux

# 2. CH 18 live acceptance (wait for LIVE NEWS / real headline)
./catflix.py --channel news --no-logo --mode eco

# 3. Offline/no-cache honesty check (temporary empty cache path)
CATFLIX_NEWS_OFFLINE=1 CATFLIX_NEWS_CACHE=/tmp/catflix-accept-empty-cache.json \
  ./catflix.py --channel news --no-logo --mode eco

# 4. Classic satellite guide acceptance (open the guide on CH 06)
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
3. **Classic satellite guide:** full-screen navy/royal-blue guide, gold `CATFLIX` brand, gold selected program and channel cells, clipped animated preview upper-left, selected program title/description/duration/status upper-right, local date/time and battery indicator, channel number + station ID column, current/upcoming half-hour columns, `~ PLACEHOLDER * ACTUAL` legend, automatic row scrolling and half-hour column selection; `↑/↓/j/k`, `←/→`, `PageUp/PageDown/Home/End`, digits including `18`, `Enter`, `Esc` (returns to previous channel), `S`, `Space`, `H`, `q`; check the 4-second classic channel banner after channel changes; CH 00 preview shows only safe informational text (`SAFE PREVIEW - NO SESSION`), and selecting CH 00 with `--vulnwatch` exits as the gateway rather than starting a monitoring session.
4. **Spotlight on physical display:** Top opens guide (and selects in guide), Next/Back move channels/selection, Top double-click pauses/resumes during playback; verify no duplicate arrow movement. (Physical Spotlight was accepted on v2.1 per user; confirm v2.2 specifically.)
5. **Post-reboot display:** confirm `catflix-viewport.service` is active (read-only) and the console remains 80×30 with `TERM=linux`, with no clipping.

## Approval gate

Do **not** merge `feature/catflix-v2.2-broadcast-update` into `main`, push it to a shared remote, or publish a release until Matty explicitly approves physical monitor acceptance of v2.2/classic satellite guide (80×30 layout, gold cells, channel banner, ASCII), physical Bluetooth Spotlight integration/acceptance, physical QuickLaunch acceptance, and physical Spotlight battery notification acceptance. Do not add the QuickLaunch source line to `~/.zshrc` without approval. After approval, review `git status`, commit/merge intentionally, and only then publish or deploy.
