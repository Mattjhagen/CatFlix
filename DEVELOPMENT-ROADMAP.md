# MattFlix — Midnight Entertainment OS Development Roadmap

Checkpoint date: 2026-12-27/28
Roadmap status: **Milestone 0 checkpoint approved; Milestones 1–6 implemented**
Branch: `feature/catflix-v2.5-live-tv`
Current worktree: `/home/matt/CatFlix-consolidation`
Current commit at inventory: `88f8dd4` (`feat: add Aviation Live CH 47 and enforce true-black playback backgrounds`)

This roadmap consolidates the current repository state, completed work, pending work, blockers and the planned implementation sequence for the Midnight Entertainment OS. It is the single planning document for the next milestones. Existing completed V2.4.1 and V2.5 work is preserved and must not be overwritten.

The previous prompt's “preserve the blue-and-gold TV guide” instruction is superseded for the new Midnight phase by Milestone 1: blue base backgrounds must be removed from channels, menus and guides, using the centralized Midnight design system. The classic guide layout and nostalgic structure remain; its blue base is replaced.

## Milestone 0 — Checkpoint and inventory

### Repository and runtime inventory

| Item | Observed state |
| --- | --- |
| Development worktree | `/home/matt/CatFlix-consolidation`; linked Git worktree attached to `/home/matt/CatFlix/.git/worktrees/MattFlix-consolidation` |
| Current branch / commit | `feature/catflix-v2.5-live-tv` at `88f8dd4`; clean working tree (no pending changes before this roadmap file) |
| Upstream branch | `origin/feature/catflix-v2.5-live-tv`; current branch tracks it |
| Current application version | `VERSION = "2.5.0"` in `catflix.py` |
| Production checkout | `/home/matt/CatFlix`; branch `feature/catflix-v2.2-broadcast-update` at `d0e72a5`; `VERSION = "2.2.0"`; untracked `story.py`; old channel set and old palette |
| Production launcher | `/home/matt/.local/bin/MattFlix` is a symlink to `/home/matt/CatFlix/catflix.py`; `catflix` launcher is absent; `/home/matt/CatFlix-release` does not exist |
| Running physical console | `tty4` PID `3369116` runs `python3 /home/matt/.local/bin/MattFlix` (old v2.2.0 checkout); observed on 2026-12-27/28; left untouched |
| Other worktrees | `/home/matt/CatFlix-muse-audit` at detached `006ecab`; not modified by this checkpoint |
| Private config/state | `/home/matt/.config/catflix/` contains `news_cache.json`, `preferences.json`, `state.json`, and `cinema/state.json`; file names only were inspected, contents were not read or changed |
| Media/graphical tools on this build machine | `vlc` (`/snap/bin/vlc`), `chromium` (`/usr/bin/chromium`), `google-chrome` (`/usr/bin/google-chrome`), `Xorg`, `startx`, `xrandr`, `sqlite3`, Python 3 present; `ffmpeg`, `ffprobe`, `cvlc`, `mpv` absent locally |
| Graphical session on current environment | `XDG_SESSION_TYPE=tty`, `DISPLAY` empty, `WAYLAND_DISPLAY` empty; `tty4` is not a graphical environment |
| USB TV tuner | No `/dev/dvb` or `/dev/video*` nodes observed; USB ATSC support not yet investigated |
| Existing GitHub visibility | Private development branch only; do not publish catalog, private paths, viewing history or credentials |

### Registered channels (43 manual/tunable plus shuffle)

The registry is data-driven in `channels/__init__.py`. Guide order and manual circular surfing order contain **43** keys; `shuffle` is a separate non-numbered mode.

| Group | Count | Channels and keys |
| --- | ---: | --- |
| VulnWatch | 1 | CH 00 VulnWatch (`vulnwatch`) — read-only broadcast while surfing; explicit guide selection requests native interactive VulnWatch |
| Core entertainment/news | 18 | CH 01 Mouse Hunt (`mice`), 02 Fish Tank (`aquarium`), 03 Bird Watch (`birds`), 04 Bug Invasion (`bugs`), 05 Space Cats (`space`), 06 Cozy Fireplace (`fireplace`), 07 Laser Chase (`laser`), 08 Winter Wonderland (`winter`), 09 Cat City (`city`), 10 Rainforest (`rainforest`), 11 Deep Sea (`deepsea`), 12 Farm Life (`farm`), 13 Mouse Maze (`maze`), 14 Haunted House (`haunted`), 15 Dinosaur World (`dinosaur`), 16 Duck Pond (`duckpond`), 17 MattFlix Arcade (`arcade`), 18 MattFlix News Network (`news`) |
| Extra | 1 | CH 19 Fireplace 24/7 (`fireplace247`) |
| Ambient Collection | 12 | CH 20 Rainy Night (`rainy_night`), 21 The Old Library (`old_library`), 22 Midnight Express (`midnight_express`), 23 Mountain Retreat (`mountain_retreat`), 24 Late Night Cafe (`late_night_cafe`), 27 Lighthouse (`lighthouse`), 28 Zen Garden (`zen_garden`), 29 Northern Lights (`northern_lights`), 30 Orbital Observatory (`orbital_observatory`), 31 Back to 2002 (`back_to_2002`), 32 Quiet Sanctuary (`quiet_sanctuary`), 33 Ocean Sunset (`ocean_sunset`) |
| Story channels | 2 | CH 25 Bible Stories TV (`bible`), CH 26 The Classics (`classics`) |
| Live Television | 4 | CH 34 Capitol Live (`capitol_live`), CH 35 Earth from Space (`earth_from_space`), CH 36 Wildlife Live (`wildlife_live`), CH 37 Omaha Live (`omaha_live`) |
| Personal Cinema | 1 | CH 38 MattFlix Cinema (`cinema`); CH 39–CH 46 are reserved and not registered |
| Aviation | 1 | CH 47 Aviation Live (`aviation_live`) |
| Utility/personal | 3 | CH 97 Daily Briefing Broadcast (`dailybrief`), CH 98 Interactive Daily Dashboard (`tasks`), CH 99 Customer Information Network (`customerinfo`) |

Shuffle (`S`) is a non-numbered mode. Automatic shuffle currently uses CH 01–CH 18 by default, with optional CH 18 and CH 99 configuration; CH 00, extra/story/ambient/live/cinema/aviation and CH 97–98 are excluded.

### Completed functionality to preserve

**V2.4.1 and earlier completed work**
- Retro satellite program guide, channel banner, responsive layout, 80×30 physical target, Eco/Balanced/Smooth profiles, ASCII mode and Unicode mode.
- Spotlight USB/Bluetooth input, ownership lock, reversed physical mapping (Middle = up/previous, Bottom = down/next, Top = contextual select/guide, double Top, triple Top QuickLaunch), battery/Bluetooth indicators and diagnostics, SSH input isolation.
- VulnWatch dual mode: CH 00 read-only broadcast while surfing; explicit guide Enter/Spotlight requests native interactive VulnWatch; controller/tmux/SSH isolation.
- Fireplace 24/7, Bible Stories TV, The Classics, Ambient Collection and Ambient Mode, News Network, CH 97 Daily Briefing, CH 98 Interactive Daily Dashboard, CH 99 Customer Information Network.
- Story/ambient engines, saved channel/state preferences, black playback background work, production launcher candidate design (not installed), release acceptance and rollback documentation.
- Last recorded full regression suite at the Milestone 0 checkpoint: **469 tests OK** in 115.23 s on `88f8dd4` with this roadmap update, including the black-background PTY audit.

**V2.5 completed work**
- **ASCII video engine (`live_video.py`)**: `AsciiFrame`, `AsciiRenderer`, `CaptionManager`, `LiveRenderSettings`, `SyntheticVideoSource`, `BaseDecoder`, `FfmpegDecoder`, `SyntheticDecoder`, remote/local movie decode helpers, `AdaptiveFrameRate`, `LiveVideoPlayer`, optional `WhisperCaptionWorker`, caption parsing (SRT/VTT/ASS), letterboxing, high-contrast/grayscale/colour controls.
- **Live Television CH 34–CH 37 (`live_sources.py`, `channels/live_tv.py`)**: verified official public sources for US House/Senate, NASA, HDOnTap wildlife cams and KETV Skycam; official-only resolvers; honest statuses and offline slates; optional live captions; synthetic test source; no invented stream URLs or bypassed DRM/auth gates.
- **CH 38 MattFlix Cinema (`cinema.py`, `channels/cinema.py`, `cinema_browser.py`)**: private local SQLite catalog at `~/.config/catflix/cinema/cinema.sqlite3` with `media` and `library_meta` tables; incremental scan keyed by size/mtime; local, read-only R510 SSH and synthetic modes; `MovieEntry` with movie/episode/clip/incomplete classification, series/season/episode fields; sidecar and embedded subtitle discovery/extraction; optional one-movie Whisper transcript; private `CinemaState` (resume, recent, favorites, subtitle choice); deterministic `CinemaScheduler` and `CinemaScheduleProvider` with original ident/intro/intermission bumpers; decoder-free `CinemaBrowser`; remote R510 FFmpeg ASCII decode preferred with read-only path restriction and bounded workers; reserved CH 39–CH 46 metadata.
- **CH 47 Aviation Live (`aviation.py`, `channels/aviation.py`)**: default AviationWX.org KSPB public still camera; optional config via `CATFLIX_AVIATION_FEED_URL` or `~/.config/catflix/aviation_feeds.json`; optional Pillow decoder with black letterboxing; memory-only current image, 60–900 s refresh; explicit no Flightradar24/YouTube automated extraction; synthetic/offline handling; guide, menu, banner, schedule and manual navigation integration.
- **True-black audit (`V2.5-BLACK-BACKGROUND-AUDIT.md`)**: explicit black `STYLE_SPECS` backgrounds, `CursesRenderer` explicit black `bkgd()`, guide-blue fallback sanitisation, transition `bg_style` reset, real 80×30 `TERM=linux` PTY tests for all 43 channels and guide/return/transitions/resize/ASCII/CH 97 segments/offline slates. The blue-and-gold guide was preserved in that audit; Milestone 1 now supersedes that guide colour requirement with the Midnight system.
- **Tests**: 31 test files, including `test_live_engine.py`, `test_live_video.py`, `test_cinema.py`, `test_aviation.py`, `test_black_background.py`, `test_black_background_pty.py`, `test_spotlight*.py`, `test_vulnwatch*.py`, `test_briefing.py`, `test_tasks_info.py`, `test_release_launcher.py`, and existing channel/guide/V2.x suites.

### Existing gaps to address in later milestones

- No centralized Midnight design system or token module; historical palette names remain. The guide still uses a blue base from V2.5; new Milestone 1 removes blue from all base backgrounds including guides.
- No Midnight Home screen, app sections, continue/recent/favorites dashboard, network status panel or settings hub; current app opens into channel/guide experience.
- VLC/Chromium fullscreen playback and safe graphical-session handoff/return are implemented in Milestone 3 with automatic ASCII fallback; real VLC launch on this build machine remains blocked by the broken snap/apparmor service, and physical-session acceptance remains an owner check.
- No normalized movie/series/season/episode UI or verified R510 structure inspection; no TMDB metadata/artwork/detail pages; no YouTube app or official URL handler; no graphical companion.
- Aviation currently has still-image CH 47 only; official aviation video/livestream viewing through Chromium and public data/radar programming are not implemented.
- Local/public live channel coverage is limited to the existing verified CH 34–37 sources; KETV/WOWT/KMTV/Nebraska Public Media and additional permitted sources still need official inspection, status handling, and USB tuner assessment.
- No screensaver, Bluetooth pairing/settings UI, system diagnostics/update/rollback/settings hub, per-channel speed/brightness settings, or guest-mode/media-account privacy controls.
- Physical `tty4` is still running the old v2.2.0 checkout; deployment/restart remains an owner-approved action.

### Blockers and owner approvals

1. **Physical console build:** `/home/matt/.local/bin/MattFlix` still points to stale `/home/matt/CatFlix` (`d0e72a5`, v2.2.0), and `tty4` PID `3369116` runs that old build. Owner approval is needed to install/restart an approved branch/release build. Do not kill the old process or change launchers without approval.
2. **R510 and media library:** `/srv/storage/MBMovies/MBDownload` and the reported 1509 files / ~169 GB are owner-provided candidates, not verified from this worktree. No real R510 SSH connection, catalog scan, path verification or media access was performed. Owner approval is required for read-only inspection and canonical path confirmation; never rename, move, delete, duplicate or expose media.
3. **Graphical playback session:** `tty4` is not graphical and the worktree shell exports no `DISPLAY`/Wayland session. Milestone 3 safely detects installed players and displays, falls back to ASCII Theater when unavailable, and restores terminal/menu/selection on return. Real VLC is currently unusable because `snapd.apparmor` is disabled (`missing profile snap-update-ns.vlc`); repairing that service requires owner approval. Real Chromium kiosk was smoke-tested under an isolated Xvfb only. Owner approval is needed for any display/session launch or boot/display-manager/VLC-snap change; never launch graphical players as root. Exact optional setup commands are in `README.md`.
4. **Optional accounts:** No TMDB credentials or Google/YouTube OAuth credentials are configured for this work. Guest operation must work without credentials. Use owner-provided credentials only, store them privately, request minimum scopes, and never collect Google passwords.
5. **USB television tuner:** No `/dev/dvb` device was observed in this environment. Investigate the actual tuner and ATSC support later without changing server configuration.
6. **Hardware checks:** Physical monitor, Bluetooth adapter recovery, Spotlight battery/charging, double/triple Top, no-long-press assumptions, and native interactive VulnWatch on R510 remain owner/physical checks.
7. **Release policy:** Commit each milestone separately, push only `feature/catflix-v2.5-live-tv` (or the approved development branch), and never merge `main` or deploy without approval. Do not modify R510 services/configuration/media or private repositories without approval. Do not publish actual catalog, private paths, credentials or viewing history.
8. **Performance/safety:** Keep Eco mode default, decode only the currently watched channel, protect R510 workloads, terminate only MattFlix-owned processes, and avoid orphaned VLC/Chromium/FFmpeg/SSH processes.

## Implementation sequence (after Milestone 0)

Each milestone will be implemented in order, with focused tests and a separate commit. If a milestone needs owner hardware/R510 approval, complete all safe code/tests with fixtures first and record pending owner checks without performing the privileged action.

### Milestone 1 — Global Midnight theme (completed)
- Added centralized `theme.py`: Obsidian `#000000`, Graphite `#181818`, Ivory `#E8E8E8`, Amber `#E7AD58`, Glacier `#83B5DE`, Sage `#83C9A0`, warning red, RGB helpers, 8/16-colour ANSI fallbacks (Obsidian/Graphite always fall back to black; blue is never a background fallback) and `STYLE_SPECS` for all styles.
- Migrated `sprites.py`/`engine.py` style IDs and specs to `theme.py`; all playback, utility, guide, menu, banner and preview styles now use Obsidian black backgrounds with Ivory/Amber/Glacier/Sage accents. Only the two amber selection/highlight bars use generated amber backgrounds with black text.
- Removed the blue base from the classic guide (`GUIDE*` styles now use Obsidian black) while preserving the classic guide layout and structure. `CursesRenderer` never maps a non-black background to blue, and `_background_attr` accepts only black/amber.
- Updated `scripts/record_gifs.py` to render screenshots/GIFs with the Midnight RGB palette.
- Added `tests/test_midnight_theme.py` (token/ANSI fallback/style contract) and updated `tests/test_black_background.py` and `tests/test_black_background_pty.py` to require no blue base on every registered channel, menu, guide and transition at 80×30 `TERM=linux`, with amber selection bars retained.
- Native interactive VulnWatch was not modified. Physical `tty4` deployment remains pending owner approval.

### Milestone 2 — Midnight home and guide (completed)
- Added `home.py` with the original Home launcher: Watch TV, Live TV, Movies, TV Series, YouTube, Aviation, Ambient, Bible & Classics, My Day and Settings. TV Series and YouTube are marked `SOON` and show an honest unavailable slate; never presented as operational.
- Home includes a featured animated preview, compact app rail, Continue Watching / Recently Watched / Favorites counts read from Cinema state without forcing catalog scans, What’s On Now, clock, network status and battery indicator. Layouts adapt to 80×30 and larger terminals with ASCII fallbacks.
- Startup preference: `--startup home|guide|last` (env `CATFLIX_STARTUP`) with `home` default; Home → Settings → Startup screen applies and persists the choice in `state.json`. Explicit `--channel`, `--open-guide`, `--resume-last` and `--ambient-mode` keep their existing behaviour.
- Upgraded full EPG: category cycling with `C` (All, Live TV, Movies, Story, Utility, Ambient), existing `A` ambient toggle preserved, category titles, current-slot progress bar (`NOW [...] %` / `UPCOMING [...]`), animated preview, progress detail and circular navigation. `G` or `KEY_HOME` opens Home from guide/playback; `Esc` returns to playback.
- Fixed a Milestone 1 integration defect found during live capture: amber selection bars now emit Obsidian text on Amber (the amber accent had been reused as foreground, making selected rows invisible). `theme.style_foreground_token()` now owns this and `tests/test_midnight_theme.py` covers it.
- Added `tests/test_home_midnight.py` (model, rendering 80×30/120×40/tiny, ASCII, honest unavailable apps, navigation/Spotlight, activation mapping, shelves, startup persistence/CLI, guide categories/progress/no-blue) and updated the default-startup PTY test. Full suite: **489 tests OK**.
- Added live Midnight capture script `scripts/capture_midnight_screens.py` and generated `assets/midnight/*.png` plus `assets/gifs/home-midnight.gif` and `assets/gifs/guide-midnight.gif` (80×30 and 120×40, real tmux/PTY captures).
- Native interactive VulnWatch and R510 were not touched; physical `tty4` deployment remains pending owner approval.

### Milestone 3 — Shared playback engine (completed)
- Added shared `playback.py` abstraction for the three modes **ASCII Theater** (default, built-in terminal engine), **Fullscreen VLC** and **Fullscreen Chromium**, with labels, descriptions, availability detection, argv construction, session lifecycle, result/position reporting, live-media gating and the Midnight playback chooser.
- Added `--playback-mode ascii|vlc|chromium` and `CATFLIX_PLAYBACK_MODE`; the saved preference is stored in `state.json` and changed in **Home → Settings** (three playback rows alongside the three startup rows; modal remains 80×30 safe) or from the Cinema browser / live chooser with `P`.
- Availability is checked before launch: non-root user, executable found, and an existing X socket (`X<n>` under `/tmp/.X11-unix`, override `CATFLIX_X11_SOCKET_DIR`) or Wayland socket. `CATFLIX_PLAYER_DISPLAY` overrides `DISPLAY`; `CATFLIX_VLC_BIN`, `CATFLIX_CHROMIUM_BIN` and `CATFLIX_CHROMIUM_PROFILE_DIR` are optional overrides. Root launch is blocked at detection and at `PlaybackSession.start()`.
- VLC launches fullscreen with `--play-and-exit --extraintf=rc --rc-fake-tty`, optional `--start-time`, and network caching for live URLs. Chromium launches kiosk/fullscreen with `--app=<uri>` and a private profile (`~/.cache/catflix/chromium-player`), without `--no-sandbox`. No shell is used and no display manager, Xorg permission, boot service or system configuration is changed.
- Handoff suspends MattFlix rendering/controller, suspends the physical terminal, monitors the player, and restores terminal + previous browser/guide/Home selection in `finally`. Spotlight double-Top returns to MattFlix; VLC supports Spotlight Top pause/resume and Next/Back ±10 s seek plus keyboard Space/Left/Right/`q`/Esc. Chromium supports return and `q`/Esc; pause/seek are honestly unsupported there.
- Movie resume positions are tracked across pause/resume and saved to private Cinema state; VLC uses `--start-time` and Chromium uses `#t=`. Failed starts/exits, missing files, missing graphical sessions and unavailable players fall back to ASCII Theater with the real reason; synthetic test movies and live test sources stay in ASCII Theater.
- External live playback is limited to the verified public channels CH 34–37; **CH 47 remains Aviation Live** and is never overwritten or remapped. No new local television channel number was allocated; future local channels must use unused numbers.
- Processes run in their own session/process group; `PlaybackSession.stop()` terminates the group, escalates to SIGKILL if needed, reaps it and closes the VLC rc stdin. Tests cover launch/exit, recovery, no orphan, terminal restore, resume, Spotlight return, chooser/settings, availability and existing channels; an isolated Xvfb/Chromium smoke test with synthetic HTML launched, stayed alive, stopped with code 0 and left no process.
- Not validated here: real VLC launch (snap/apparmor blocked), physical monitor/Spotlight fullscreen VLC/Chromium, and real movie/live URL playback on an owner-approved display. VLC snap repair and optional minimal X session instructions are documented in `README.md`; physical `tty4` deployment remains pending owner approval.

### Milestone 4 — R510 movie and TV library (completed)
- Added private incremental SQLite catalog in `media_catalog.py` (`library.sqlite3`, directory 0700/file 0600): Movies, Series, Seasons, Episodes, season/episode ordering, episode titles, Recently Added, Continue Watching, Favorites, Recently Watched, search, genres, resume positions, autoplay next episode, duplicate detection and missing/incomplete detection.
- Parsing is derived from the approved library layout: movies outside series folders; television in `Show/Season NN` (or `S#`/`Series N`) folders with `SxxExx`, `NxNN`, `Season N Episode N` and bare-number-in-season fallbacks; year and release tags are stripped from movie titles. Migration/backup/recycle/hidden folders and backup-suffixed files are skipped; partial downloads and zero-byte files are marked incomplete; files missing after a rescan are marked missing rather than deleted.
- Incremental scans reuse unchanged rows by size/mtime, probe only new/changed files with bounded concurrency (`CATFLIX_MEDIA_SCAN_WORKERS`, clamped 1–4; default 2) and low-priority `nice -n 10` FFprobe. Original media is only read, never renamed/moved/deleted.
- `CinemaService` syncs the existing read-only library entries into the catalog without double probing, exposes series/seasons/episodes/recently-added/genres/duplicates/issues, mirrors progress/favorites, browses genres, and supplies `next_episode()` for autoplay. `CinemaBrowser` preserves tabs 1–5 (`1:ALL`, `2:RESUME`, `3:RECENT`, `4:FAVORITES`, `5:SEARCH`) and adds `6:ADDED`, `7:SERIES`, `8:GENRES` plus `G` genre cycling and `D` detail-page action. Existing library scanning now ignores backup/migration folders too. `CinemaChannel` and external playback autoplay the next episode in season order.
- **Live R510 inspection was blocked:** `ssh r510` returned Tailscale SSH's interactive browser-check message and timed out; no read-only scan of `/srv/storage/MBMovies/MBDownload` could be performed in this session. Parsing rules were derived from the owner's approved description and verified with anonymized fixture layouts; no R510 configuration, services, permissions or media were modified.
- Validation: new `tests/test_media_catalog.py` (10 tests) covers fixture parsing, backup/migration exclusion, series/season/episode ordering, incremental cache reuse and missing detection, concurrency bound/read-only originals, sync mapping, service/browser integration, genre browsing and external autoplay. Full regression run recorded in the handoff.

### Milestone 5 — Movie metadata and artwork (completed)
- Added optional `metadata.py` TMDB v3 integration using an owner-provided credential from `CATFLIX_TMDB_API_KEY`, `CATFLIX_TMDB_READ_ACCESS_TOKEN` or the private `~/.config/catflix/tmdb.json` (example: `metadata.example.json`). Credentials are redacted and never logged, cached or committed. Titles, descriptions, release years, runtime, genres, cast, directors, ratings, season descriptions, episode descriptions and official trailer links are normalized into `MetadataRecord`; `MetadataService` supports exact auto-matching, honest ambiguous/no-match/unavailable states and persistent manual correction (`set_manual_match` / `clear_manual_match`).
- Metadata and artwork are cached privately (`~/.cache/catflix/metadata`, directory 0700/files 0600; match file `~/.config/catflix/cinema/metadata_matches.json`, 0600). TMDB attribution is stored and displayed. Without credentials, or for synthetic test footage, no network request is made; synthetic titles use clearly labelled fictional sample metadata and the generated original sample poster.
- Added `artwork.py`: pure-standard-library PNG decoding (optional Pillow for JPEG when already installed), private artwork download, true-colour ANSI half-block previews (`render_ansi_poster`), ASCII fallback and Midnight-palette poster cells for the curses UI.
- Added `media_detail.py` and wired it into `catflix.py` from the CH 38 browser (`D`/`I`). The true-black Midnight detail page includes an ANSI poster preview, title, synopsis, year/runtime/rating, genres, director/cast, watch/resume/from-beginning, official trailer (opened as the official YouTube viewing page in fullscreen Chromium only; no download/rehost), favorite, playback-mode chooser (`P`), subtitles, graphical artwork viewer (`V`), manual match flow (`M` → query → choose → save), and TV season/episode selection (`Left/Right` season, `Up/Down` episode). All three playback modes remain integrated through `_play_cinema_movie`; missing graphical sessions or missing Chromium fall back honestly to ASCII Theater or a clear notification.
- Added fictional sample artwork (`assets/midnight/sample-poster.png`, `sample-backdrop.png`) generated by `scripts/generate_sample_artwork.py`, and live 80×30/120×40 detail captures (`assets/midnight/media-detail-80x30.png`, `media-detail-120x40.png`) via `scripts/capture_media_detail.py` using only synthetic media.
- Validation: `tests/test_metadata.py` (9 tests) covers credential loading/redaction, unconfigured offline behavior, movie lookup/cache/artwork privacy, bearer-token handling, ambiguous match and manual correction persistence, TV season/episode metadata and trailer links, PNG/ANSI artwork, detail page rendering/actions/TV selection/manual-match flow and no-display trailer/artwork fallback. Full suite: **525 tests OK** (113.657 s). No real TMDB credential/network check, graphical display or R510 live scan was available; those remain owner-approved pending items. No system packages, AppArmor, graphical session, deployment or main merge were changed.

### Milestone 6 — YouTube app (completed)
- Added `youtube_official.py`: reusable official YouTube URL handler/normalizer for watch, youtu.be, Shorts, embed/nocookie embed, live, playlist, channel (@handle, /channel/UC…, /c/, /user/, official subpages), search and official feed pages. Rejects non-YouTube hosts, lookalikes, userinfo/ports, unsafe schemes, malformed ids and unsupported paths. Returns canonical official viewing/embedded URLs. Shared by movie trailers, the YouTube app, Aviation (`Y` on CH 47 opens the official Flightradar24 streams listing via the handler only), News (`Y` on CH 18 uses validated official YouTube links from the news snapshot or an official search page) and public-broadcast provider pages. No manifests are extracted, proxied, downloaded or rehosted.
- Added `youtube_service.py`: optional YouTube Data API v3 client with injectable transport; guest mode works offline with no credential/network. Supports public search, channel browsing, official provider channels, live broadcasts (`eventType=live`), video details, and — only when signed in — subscriptions, account playlists and Watch Later where supported. OAuth uses official Google `accounts.google.com` authorization with PKCE/state and a localhost loopback callback, then `oauth2.googleapis.com/token`; minimum read-only scope `https://www.googleapis.com/auth/youtube.readonly`. MattFlix never collects a Google password and never reads Chromium cookies/session storage. Tokens are private (0600), redacted from repr/str and removed by sign-out without touching browser cookies. Local bookmarks are private JSON (0600), restricted to validated official YouTube URLs and limited to 100.
- Added `youtube_app.py`: true-black Midnight interface with tabs SEARCH, LIVE, CHANNELS, SUBSCRIPTIONS, PLAYLISTS, WATCH LATER and BOOKMARKS; adaptive 80×30/120×40 and compact layouts; guest/account badge; private bookmark toggle; details view; search/query input; provider quick links; Spotlight navigation (`next`/`back`/`pointer_single` open/`pointer_double` close); Esc/`Q` close returns reliably to MattFlix. Open does not trigger network requests; only explicit search/refresh/account actions do.
- Integrated Home (YouTube is now READY and opens the dedicated app), trailer routing (`_open_trailer_url` now validates through the shared handler), Aviation/News `Y` actions and `scripts/capture_youtube.py` fictional fixture screenshots (`assets/midnight/youtube-80x30.png`, `youtube-120x40.png`, `youtube-live-80x30.png`, `youtube-channels-80x30.png`). `youtube.example.json` provides placeholder API/OAuth settings.
- Playback uses the existing isolated fullscreen Chromium kiosk profile (`~/.cache/catflix/chromium-player`, 0700, `--password-store=basic`) with the canonical official URL. Standard YouTube controls, ads and provider restrictions are preserved; no mirrors, proxies, ad skipping or undocumented workarounds exist. Missing Chromium/display produces an honest message with the official page URL. MattFlix and the YouTube app remain usable offline.
- Validation: `tests/test_youtube.py` (15 tests) covers URL handler normalization/rejections, provider/news extraction, guest offline behavior, API fake transport, live/channels/details, official OAuth PKCE URL and code exchange, token file privacy/redaction/sign-out, local bookmarks privacy, browser launch/profile isolation, app rendering at four sizes in ASCII/glyph modes, query/bookmark/details/tab/Spotlight actions, Home launch, trailer validation and Aviation/News integrations. Full regression suite: **540 tests OK** (113.867 s). No real Google OAuth/API credential or physical display was available; R510 library validation and TMDB sample validation are recorded in `CHATGPT-HANDOFF-LATEST.md`. No deployment, `main` merge, R510 service change or system security change was performed.

### Milestone 7 — Aviation
- Continue CH 47 Aviation Live and investigate official aviation viewing sources, including the official Flightradar24 YouTube streams page through the approved official URL/Chromium handler. Do not assume that page is a directly playable or continuous livestream.
- Plan official airport webcams, plane spotting, aviation news, public flight-tracking maps, airport departures/arrivals, flight activity displays and educational aviation content.
- Use official/authorized sources and viewing methods; for native ASCII flight radar visualization use only independently licensed or owner-authorized data. Do not scrape or recreate proprietary flight-tracking apps.
- Integrate aviation into Home and guide; distinguish LIVE, REPLAY, OFFLINE, SCHEDULED and EXTERNAL PLAYER.
- Acceptance: source metadata/authorization tests, synthetic/offline slates, URL handoff tests, existing CH 47 tests preserved; no proprietary scraping.

### Milestone 8 — Local and public live TV
- Investigate official viewing sources: KETV nowcast, WOWT livestream, KMTV/3 News Now, Nebraska Public Media live, and permitted government proceedings, NASA, wildlife webcams, local weather cameras and educational broadcasts.
- Use official Chromium playback where direct stream integration is unsupported; convert only authorized video sources to ASCII; preserve provider access restrictions; never invent stream URLs or schedules.
- Clearly distinguish LIVE, REPLAY, OFFLINE, SCHEDULED and EXTERNAL PLAYER in UI/guide/banners.
- Investigate the existing USB television tuner without changing server configuration; determine ATSC over-the-air capability and document possible future antenna integration.
- Acceptance: resolver fixtures/status tests, offline/external-player tests, no invented URLs/schedules, tuner report only without system changes.

### Milestone 9 — System settings
- Build complete remote-navigable Settings hub with APPEARANCE (Midnight theme, brightness/palette intensity, reduced motion, display diagnostics), SCREENSAVER (idle timeout, Fireplace, Aquarium, Northern Lights, random ambient, black screen, enable/disable; suspend during movies), BLUETOOTH (adapter/connected/paired devices, pairing workflow, reconnect Spotlight, battery/charging where supported, diagnostics), PLAYBACK (preferred player, animation speed, FPS, Eco/Balanced/Smooth, subtitles, audio, episode autoplay), NETWORK (R510, Tailscale, Internet, media availability), MEDIA LIBRARY (scan, refresh, metadata corrections, artwork cache), ACCOUNTS (optional YouTube, TMDB configuration, sign out, remove local credentials), PRIVACY (viewing history, delete history, personalization, approved insights, guest mode), SYSTEM (version, CPU/RAM, diagnostics, update checks, restart, rollback, startup preferences).
- No unrestricted system privileges; privileged operations require explicit approval.
- Acceptance: settings persistence/privacy tests, fake backends for network/Bluetooth/system, no secrets in output, reduced-motion/screensaver tests, no regressions.

### Milestone 10 — Original programming
- Preserve all existing channels and improve Bible Stories TV, The Classics, Cozy channels, MattFlix News Network, Daily Briefing, Interactive Daily Dashboard and Customer Information Network.
- Retain approved private Muse/ChatGPT insights integration and privacy controls; never fabricate news, weather or appointments.
- Integrate local media with deterministic broadcast schedules; decode only the currently watched channel; preserve virtual broadcast progression while channels are unwatched.
- Acceptance: deterministic schedule tests, privacy/insight fail-closed tests, all channel rendering/guide tests, no fabricated data.

### Milestone 11 — Remote and performance
- Preserve approved Spotlight mapping: Middle = up/previous; Bottom = down/next; Top = contextual select/guide; double Top = return to guide where supported; triple Top = QuickLaunch where enabled. Do not assume long-press gestures unless verified with actual hardware events.
- Support navigation through all apps/settings without keyboard where practical; Bluetooth reconnect and USB fallback; preserve SSH input isolation.
- Keep Eco default; add per-channel speed and brightness settings; protect R510 workloads; never automatically reset Bluetooth drivers; terminate only MattFlix-owned processes; no orphaned VLC, Chromium, FFmpeg or SSH processes.
- Acceptance: Spotlight/navigation tests, process-lifecycle/orphan tests, performance benchmarks, simulated Bluetooth/network recovery, SSH isolation; physical hardware checks remain owner checks.

### Milestone 12 — Acceptance and release
- Run regression after every milestone; final acceptance covers all registered channels, true black/Midnight backgrounds, terminal layouts, Spotlight navigation, graphical playback return, movie resume, episode ordering, search/metadata matching, optional YouTube auth/guest mode, screensaver, Bluetooth recovery, network outages, offline mode, CPU/memory use and existing VulnWatch integration.
- Use synthetic or appropriately licensed media for public documentation/demos; create updated screenshots and animated GIF previews.
- Update README, `DEVELOPMENT-ROADMAP.md` and `CHATGPT-HANDOFF-LATEST.md`.
- Commit milestones separately; push only the relevant development branch; no merge into `main` or deployment without approval; no R510 service/configuration/media changes and no private-repository changes without approval.

## Immediate next step

After owner review of this Milestone 0 checkpoint, start **Milestone 1 — Global Midnight theme** in a fresh implementation pass. Do not begin Milestone 1 or deploy any build until that review/approval is recorded.

## Milestone 7 — Cast, Multi-Device Media Ecosystem & Settings (2026-12-28)

- `casting.py`, `cast_screen.py`, `tests/test_cast_jellyfin.py`: verified-only destination registry (never reports a device available unless locally detected, explicitly configured and verified, or discovered by SSDP), distinct native casting, companion-app playback, DLNA browsing and screen mirroring capabilities, Play On menu on movie/episode detail (`O`), destination routing with `auto`/local/remote, and preserved auto-advance destination.
- `jellyfin.py`: optional read-only Jellyfin config/client helpers for catalogs, seasons/episodes, resume state, artwork, sessions and direct-play URLs; no R510 setup or library changes. `JELLYFIN_FIT_ASSESSMENT` remains a proposal only.
- Settings pages 0–3: startup/playback/autoplay/sleep, default destination, streaming quality, direct play preference, transcode limit, Discover, device discovery, paired devices, forget device, disconnect playback and clear watch history (confirm).
- Validation: `tests/test_cast_jellyfin.py` (8 tests) plus existing Home/playback/rebrand suites pass. No R510 installation, firewall change, MiniDLNA change or deployment was performed; real casting devices and a live Jellyfin server were not available for physical verification.

## Milestone 8 — Traditional Numeric Channel Tuning (2026-12-28)

- `channel_entry.py`: collects up to three digits (CH 00–CH 999), preserves leading zeros, auto-tunes after a configurable timeout (default 1.2 s, env `CATFLIX_CHANNEL_ENTRY_TIMEOUT` / `MATTFLIX_CHANNEL_ENTRY_TIMEOUT`, legacy precedence documented in `brand_compat.py`), Enter/keypad Enter confirms, Backspace deletes the last digit, and Escape cancels.
- Numeric keypad input supports ASCII digits (Num Lock on), VT100/xterm SS3 and CSI keypad sequences and keypad Enter (Num Lock off), without changing Spotlight or arrow navigation. Raw escape sequences are normalized in the main input loop with `ungetch` fallback.
- Upper-right Midnight black/amber overlay shows the entered digits live with the channel name when valid or `Channel unavailable` when invalid. Invalid confirmation or timeout leaves the current channel unchanged and shows a toast. No intermediate channel switches occur while typing.
- Guide number entry moves the guide selection to the matching channel (clearing a category filter only if needed) without tuning until Enter. CH 00 direct entry remains read-only; interactive VulnWatch requires explicit guide selection. Numeric typing is not intercepted in Home/Settings, search fields, media detail, YouTube, Cinema browser, Discover, Play On or Up Next overlays.
- `Z` toggles Last Channel between the two most recently watched tunable channels, persists `previous_channel` with existing state migration compatibility, and restores across restart.
- Validation: `tests/test_numeric_tuning.py` (10 tests) covers leading zeros, 00–999 availability, timeout env precedence, keypad sequences/Enter, no intermediate tuning, invalid overlay/current channel, guide selection, CH 00 read-only vs guide interactive, last channel, persistence and input isolation; updated legacy digit tests to the new Enter/timeout contract. Existing Spotlight, circular surfing, Eco, 80x30 and VulnWatch behavior is preserved.


## Virtual Linear Television (Phase 3, 2026-12-28)

- `virtual_tv.py`: persistent seven-day Virtual Linear TV schedule store (`virtual_tv_schedule.json`, owner-only 0700/0600), deterministic wall-clock slots with exact start/end times, explicit availability checks and status reasons, verified-genre/verified-episode eligibility, no filename genre inference, and preservation of existing schedules across restarts.
- `cinema.py`, `channels/__init__.py`, `channels/cinema.py`, `catflix.py`: enabled CH 40–CH 46 and CH 48–CH 52 (Comedy, Sci-Fi, Classics, Documentary, Late Night, Series, Shorts, Action, Drama, Thriller, Family, Animation); CH 39 remains reserved and CH 47 Aviation Live stays in its original place. Virtual channels are tunable, appear in guide/menu/surfing, stay out of shuffle, build listings without decoding, and decode only while watched.
- Playback: Start Over (`R`/`B`) is an independent in-channel session that never alters the persisted schedule; Watch Live/Go Live (`V`) resyncs to wall clock; Watch Later (`W`) uses the existing private watchlist; Program Info (`I`) shows verified descriptions/genres and posters with honest unavailable/no-metadata states; `O` opens the virtual options menu; Cast opens the existing verified-only Play On screen. Auto transitions occur at broadcast boundaries, and missing scheduled files show an honest unavailable/ended state without silent substitution.
- `tests/test_virtual_tv.py` (12 tests) plus updated registry/order expectations in existing tests cover persistence/privacy/restart, boundaries and auto transitions, Start Over/Go Live, episode transitions, missing scheduled files, guide times/upcoming, metadata/info/poster, verified casting, and no-decode/unwatched resource behavior.
- Validation: focused virtual/cinema/live/navigation tests 100 OK; full suite **621 tests OK** in 125.984 s. Real R510 media, TMDB metadata, physical console, cast destinations and remotes remain owner-run checks; no deployment, R510, security or production change occurred.


## Final Integration Audit and Launcher Handoff (Phase 4, 2026-12-28)

- `V2.5-INTEGRATION-AUDIT.md`: phase 1–4 commit map, preserved channel/behavior audit, validation results, owner-run acceptance checks and launcher install/rollback instructions. Confirmed 55 unique tunable/guide/menu rows, CH 39 reserved, CH 47 in its original position between CH 46 and CH 48, and all virtual channels excluded from shuffle.
- Preserved repository and production launcher names: existing `catflix` / `CatFlix` production commands are untouched; `scripts/install-mattflix-launchers.sh` only manages optional repo-checkout `mattflix` / `MattFlix` symlinks; `scripts/install-production-launcher.sh` supports a dedicated release root and pinned `--ref feature/catflix-v2.5-live-tv`; `scripts/rollback-production-launcher.sh` restores the recorded backup manifest. Dry-runs and shell syntax checks passed; no production install was performed.
- Validation: release launcher tests 3 OK; full suite **621 tests OK** in 125.984 s. Only the development branch is pushed; no merge, deployment, R510, production launcher, firewall/security or authentication change occurred.

## MattFlix 2.7 Midnight Elite workstream checkpoint (2026-12-29)

This workstream follows the owner's new eight-milestone brief and starts from the newer remote `feature/catflix-v2.7-unified` line, not `main`. Its separate development branch is `feature/mattflix-v2.7-midnight-elite`; implementation base: `65c1ae0`.

### Milestone 1 — Program Guide Engine (implemented)

- Guide `Program` values can carry exact wall-clock start/end boundaries. Cinema's provider now includes the scheduled feature interval, and the guide consolidates adjacent provider samples into one continuous duration-scaled program block.
- The selected details area includes verified/estimated provenance, full title marquee, progress, start/end and remaining time. The guide's shared timeline scrolls left/right through seven days in either direction and retains original channel numbers/names.
- The guide palette now uses the owner's requested Midnight Elite tokens and has no cyan/blue styles in the default guide. Placeholder boilerplate and repeated schedule-status labels are hidden from normal presentation.
- Actual interface screenshots were generated at 80×30 and 120×40 in `assets/midnight/guide-engine-80x30-80x30.png` and `assets/midnight/guide-engine-120x40-120x40.png`.
- Validation: focused schedule/guide/theme/virtual-TV/continuous-playback set **48 tests passed**; compile and diff checks passed. The full suite is reserved for the final validation milestone.

### Live guide preview follow-up (implemented for terminal guide)

- The terminal guide defaults to a real selected-channel preview, with an 800 ms highlight debounce, a single preview channel owner and immediate close on selection change, guide exit or app exit. Live TV uses the existing `LiveTVChannel`/`LiveVideoPlayer`; native ASCII channel engines draw their actual animation. The playback controller is suspended while the guide is open so it does not keep a second live decoder running.
- Cinema/Virtual TV preview follows the selected schedule interval. Future and ended selections show an honest slate instead of starting the feature early, for verified and estimated schedule entries alike.
- Settings now persist Off, Live Preview (muted), and Live Preview with Audio. **The terminal renderer has no audio output**, so audio mode is a persisted preference for the future graphical backend and does not produce sound in this implementation. The graphical frontend and embedded native video path remain Milestone 7 work.
- Validation: `py_compile` and focused preview/guide/playback/home/compact-layout tests passed (**46 tests**). The synthetic live source reached the real `LiveVideoPlayer` live state, delivered a frame, and closed on guide exit. Full regression: **674 tests; 7 failures, 5 errors, 3 skipped**. Pillow is absent (3 aviation failures/errors) and `zsh` is absent (4 errors); remaining failures are listed in the latest handoff. No owner-provided local media or physical Kali hardware was available in this cloud workspace; no such validation is claimed.

### Remaining user milestones

Proceed in order: 2 premium visual design and artwork/one optional preview; 3 metadata-backed remote filters; 4 Classic Grid/Cinema/Discovery modes; 5 remote-first navigation and playback return focus; 6 adaptive display calibration without privileged system changes; 7 evaluate a lightweight native graphical frontend; 8 full regression and actual screenshots for all guide modes at supported sizes. Physical Kali, display, Bluetooth and R510 acceptance stays separate. Each milestone gets its own tested commit and handoff update; no merge, deploy, production/system change, or R510 service modification without owner approval.
