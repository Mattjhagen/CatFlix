# MattFlix

**MattFlix Midnight Edition** · *Your television. Your world.*

### All the entertainment. None of the subscription fees. Just paws.

MattFlix turns a terminal into a full-screen television for cats: fifty-five numbered channels, a classic early-2000s satellite-receiver program guide, a golden TV overlay, bright moving objects, layered ASCII scenery, relaxing Ambient Collection programming for humans, live ASCII television on CH 34–CH 37, Personal Cinema on CH 38, a silent Aviation Live airport camera on CH 47, and smooth, gentle animation. It is built for a real cat watching from across the room — and for the humans who enjoy the show too.

- Python 3 and `curses`; **no required runtime dependencies beyond the standard library**. Live television and Personal Cinema use **optional** external FFmpeg/FFprobe (and optionally local Whisper for live TV or an explicit one-movie cinema transcript); CH 47 Aviation Live uses optional Pillow (`python3-pil`) for still-image JPEG/PNG/WebP camera feeds and does not need FFmpeg; all other channels plus the synthetic live/aviation/cinema test sources work without them.
- Works on Linux and macOS. No accounts, paid services, API keys, root access, or extra packages. Entertainment channels stay offline; CH 18 optionally fetches public RSS/Atom headlines asynchronously and works offline from a local cache. Live channels (CH 34–CH 37) resolve verified public sources only while watched and show an offline slate when unavailable. CH 47 Aviation Live fetches one authorized public airport camera image at a time into memory (default AviationWX.org, 60-second refresh) and shows a clear offline slate when unavailable. CH 38 MattFlix Cinema reads authorized local movies from the owner's R510 over the existing passwordless SSH connection, read-only, preferring remote FFmpeg decode with private local state.
- Fifty-five numbered channels: CH 01–CH 18 entertainment and news, **CH 19 Fireplace 24/7**, story channels **CH 25 Bible Stories TV** and **CH 26 The Classics**, the 14-channel **Ambient Collection** (CH 06, CH 19–CH 24, CH 27–CH 33), **Live Television CH 34 Capitol Live**, **CH 35 Earth from Space**, **CH 36 Wildlife Live**, **CH 37 Omaha Live**, **CH 38 MattFlix Cinema**, **Virtual Linear TV CH 40–CH 46 and CH 48–CH 52** (Comedy, Sci-Fi, Classics, Documentary, Late Night, Series, Shorts, Action, Drama, Thriller, Family, Animation), **CH 47 Aviation Live** (silent authorized camera image in ASCII), plus utility channels **CH 97 Daily Briefing Broadcast**, **CH 98 Interactive Daily Dashboard**, and **CH 99 Customer Information Network**. CH 39 remains reserved; CH 47 keeps its original number and behavior between the two Virtual Linear TV groups.
- Shuffle is a non-numbered mode (`S` key) and never occupies a numbered channel. Automatic shuffle rotates CH 01–CH 18 by default; CH 18 is optional with `--no-news-in-shuffle`. CH 97, CH 98, live channels CH 34–CH 37, CH 38 Cinema, Virtual Linear TV CH 40–CH 46/CH 48–CH 52, CH 47 Aviation Live, reserved CH 39, and ambient/story channels are never part of shuffle; CH 99 is excluded by default and can be opted in with `--ci-in-shuffle`.
- **CH 00 is reserved** for the remote VulnWatch dashboard and is never included in standalone shuffle.
- **v2.2 CH 99:** a looping, five-minute, completely offline Customer Information Network with Mr. Whiskers, an animated three-button Spotlight remote, retro title cards, scrolling announcements, TV-style transitions, lower-third captions and an animated guide preview. It fits 80×30, works in ASCII mode, and tunes with `9` then `9`.
- A full-screen, navy-and-royal-blue **classic satellite program guide** with a tightly arranged channel/program grid, half-hour columns, gold selected program cells, a clipped live preview, selected-program title/description/duration/status, channel number and station ID column, automatic scrolling, a classic remote-hint footer, and local date/time.
- Every channel has a complete animated ASCII environment and the same golden television interface.
- Unattended **Cat Mode** for 15 minutes by default, or any length you choose.
- ASCII-only mode for basic Linux consoles.
- Terminal state is restored after `Q`, `Esc`, or `Ctrl+C`.
- **v2.1:** Eco (12 FPS), Balanced (20 FPS), and Smooth (30 FPS) performance profiles; `E` cycles modes. Eco is the default.
- **Daily Briefing CH 97:** a four-segment TV-style morning broadcast with animated presenters Mittens and Barometer Bea, readable speech bubbles, today's priorities, appointments, departure reminders, a five-day weather outlook, and sourced headlines. Tune with `9` then `7`; `R` refreshes.
- **Interactive Dashboard CH 98:** task checkboxes with persistent local/private-repo state, UP NEXT with departure reminders, verified travel details, weather, appointments on taller screens, and a sourced news panel. Tune with `9` then `8`.
- **Private insights reader:** optional local, read-only `insights.py` consumes approved private editorial topics and ranks already-retrieved public news locally with a strict 50% personalization ceiling. It fails closed to unpersonalized news and never sends private profiles to AI or external searches.
- **v2.1 / v2.2:** one responsive terminal viewport shared by the logo, menu, guide, HUD, and all 19 numbered channels, including the physical 80×30 Kali console. Layouts recalculate on resize and stay inside the visible terminal.
- **v2.2:** CH 18 MattFlix News Network uses real headlines from verified public feeds, fictional cat anchors Walter Catkite and Katie Purric, animated speech bubbles, lower thirds, ticker, world map, and honest stale/offline labels.
- **v2.2:** guide previews render in-process and are clipped to their own viewport; CH 00 shows a safe informational preview only (never a monitoring session).
- **v2.1:** `MattFlix --diagnostics` reports TTY, kernel/curses sizes, viewport, encoding, profile, Spotlight devices, and SSH/tmux status; `--hud-diagnostics` shows measured FPS and estimated CPU use in the HUD.
- **v2.1 / v2.2 Spotlight input:** the Logitech Spotlight works over the USB receiver (`046d:c53e`, bus `0003`) or direct Bluetooth (`046d:b503`, bus `0005`) as Middle/Bottom/Top buttons during playback and in the guide, with configurable double-click pause/resume. V2.4.1 uses the owner-confirmed mapping: Middle = up/previous and Bottom = down/next. Bluetooth is preferred when both transports are present. Devices are detected by bus/ID, identity and capabilities, never by fixed event numbers, and recover automatically after USB/Bluetooth disconnect or sleep/reconnect. No root is needed.
- **v2.2 Spotlight battery:** read-only BlueZ D-Bus battery percentage, compact Roku-style upper-right notifications (connection, disconnection, percentage, low, critical, verified charging) that dismiss after 5 seconds, and a guide battery indicator. Event-driven, non-blocking, ASCII fallback, and honest charging state only when explicitly exposed by hardware/OS.
- **v2.2 QuickLaunch (physical `tty4`):** at an idle zsh prompt, triple-clicking the Spotlight Top button within 1000 ms launches MattFlix in Eco mode in that terminal; exiting returns to the original shell and listening resumes. Single/double/slow clicks, movement, repeats, busy terminals, SSH/tmux/Freebuff, and existing MattFlix instances never launch. Explicit enable/disable and diagnostics; no root, startup files, udev, systemd or permissions are changed by the repository.

- **v2.4 — Cozy Fireplace, Fireplace 24/7 and storytelling:** CH 06 is now the year-round **Cozy Fireplace** (cabin hearth, sleeping cat, seasonal window themes; optional Christmas theme via `T` manual selection or `CATFLIX_FIREPLACE_THEME=christmas`). **CH 19 Fireplace 24/7** fills the whole terminal with a layered procedural fire and fades its tune-in brand. Circular channel navigation now wraps in both directions across the actual enabled registered channel list. **CH 25 Bible Stories TV** and **CH 26 The Classics** launch the shared animated graphic-novel storytelling engine with character movement and gestures, cinematic transitions, character-coloured speech bubbles, typewriter dialogue, narration boxes, adjustable reading speed, pause/replay/advance controls, and clearly labelled scripture and literary references.
- **v2.4 story controls (CH 25/26):** `Space` pauses/resumes, `N` or `Enter` advances, `B` replays the previous beat, `R` restarts the scene, `[`/`]` adjust reading speed (or set `CATFLIX_STORY_WPM`), and `Left`/`Right` opens the guide. Dial `25`/`26` or use `--channel bible` / `--channel classics`. Both channels use 80×30 ASCII, Eco mode, Spotlight navigation, offline playback and animated guide previews.
- **v2.4 — Ambient Collection and Ambient Mode:** a shared deterministic ambient engine (`ambient.py`) drives rain and snow particles, water ripples and reflections, flickering light, drifting clouds and stars, parallax scenery, slow sunrise/sunset arcs and seasonal variations. Fourteen ambient channels live in a dedicated **Ambient** guide category: **CH 06 Cozy Fireplace**, **CH 19 Fireplace 24/7**, **CH 20 Rainy Night**, **CH 21 The Old Library**, **CH 22 Midnight Express**, **CH 23 Mountain Retreat**, **CH 24 Late Night Cafe**, **CH 27 Lighthouse**, **CH 28 Zen Garden**, **CH 29 Northern Lights**, **CH 30 Orbital Observatory**, **CH 31 Back to 2002**, **CH 32 Quiet Sanctuary** and **CH 33 Ocean Sunset**. In the live view, `A` toggles Ambient Mode and `I` cycles rotation (15 min / 30 min / 60 min / never). In the guide, `A` toggles the Ambient category and `M` starts Ambient Mode on the selected ambient channel. Ambient Mode hides the HUD and branding after the short tuning indicator and keeps guide access, remote navigation and circular channel wrap; CLI options are `--ambient-mode`, `--ambient-rotate {15,30,60,never}`. All scenes work offline in Eco mode and 80×30 ASCII.

## V2.4.1 release acceptance (2026-12-27)

V2.4.1 is a release-acceptance audit of all 37 tunable channels (CH 00 and CH 01–CH 33, CH 97–CH 99). It fixes numeric tuning for CH 20–CH 24 and CH 27–CH 33, adds a guard so SSH preview/testing sessions never open or grab the physical Spotlight, adds `--no-spotlight` to the VulnWatch controller, and sets the verified `vulnwatch-tui` remote tmux session as the default. It also reverses the physical Spotlight navigation mapping to the owner-confirmed layout: Middle (`KEY_RIGHT`) = up/previous and Bottom (`KEY_LEFT`) = down/next across playback, guide, startup menu and interactive dashboards, while keyboard arrows remain unchanged. Playback keeps a true black background with bright foreground colours; only the classic satellite guide stays blue-and-gold. The full audit, channel results, launcher installation/rollback commands and remaining physical checks are in [`V2.4.1-RELEASE-ACCEPTANCE.md`](V2.4.1-RELEASE-ACCEPTANCE.md).

The new launch commands are `mattflix` and `MattFlix` (repo wrappers and the optional `scripts/install-mattflix-launchers.sh --apply`). The existing production launchers `catflix` and `CatFlix` in `~/.local/bin` are preserved unchanged; their existing installed wrappers start the integrated VulnWatch controller with the verified session when called with no arguments, and pass explicit arguments to MattFlix's own CLI. The original cat entertainment channels are retained as the branded **CatFlix Collection** inside MattFlix. No production launcher, service, directory or repository is renamed, migrated or installed by this branch.

### MattFlix brand compatibility, `MATTFLIX_*` precedence and migration

- **Visible brand:** MattFlix Midnight Edition · *Your television. Your world.* Pure black backgrounds, warm amber accents, white primary type, premium television layout.
- **Environment variables:** any `MATTFLIX_*` name is accepted as the new form of the corresponding legacy `CATFLIX_*` name. `MATTFLIX_*` takes precedence; if it is absent, `CATFLIX_*` is still read exactly as before. At startup the app bridges configured `MATTFLIX_*` values onto their legacy `CATFLIX_*` equivalents (without overriding a present `MATTFLIX_*` value).
- **Migration:** set the new `MATTFLIX_*` names when convenient; keep or remove legacy `CATFLIX_*` names at your own pace. No environment migration is required for existing installations.
- **State and configuration:** existing `~/.config/catflix`, `~/.cache/catflix` and `~/.local/share/catflix` locations remain in use, so watch history, favorites, playback progress, QuickLaunch, Spotlight settings, TMDB credentials and private catalog state are preserved. They are not renamed or copied.
- **Unchanged names:** existing `catflix` / `CatFlix` launchers, `/home/matt/CatFlix` and `/home/matt/CatFlix-release` paths, `mattflix` / `MattFlix` new wrappers, `catflix.py`, `catflix-tasks`, `catflix-insights`, systemd units and GitHub repository names are not renamed. `catflix-tasks` and `catflix-insights` are untouched.

## V2.5 — Live Television, Personal Cinema and ASCII Video (feature branch)

V2.5 adds a reusable live ASCII video engine, four live channels (CH 34–CH 37), **CH 47 Aviation Live** (one silent authorized camera image feed), the **Personal Cinema Network** on CH 38, and **Virtual Linear TV** on CH 40–CH 46 and CH 48–CH 52 (with CH 39 reserved) on the separate branch `feature/catflix-v2.5-live-tv` (created from approved V2.4.1). It does not modify R510 or VulnWatch. This branch is not merged into `main`; it is deployed on the owner's physical `tty4` from `/home/matt/CatFlix-release-v2.5` as of 2026-12-28, with physical acceptance items still open. See [`V2.5-PRODUCTION-ACCEPTANCE.md`](V2.5-PRODUCTION-ACCEPTANCE.md) for the deployment status, verification results and exact remaining owner actions, and [`V2.5-INTEGRATION-AUDIT.md`](V2.5-INTEGRATION-AUDIT.md) for the phase 1–4 integration audit.

### Live channels and verified public sources

| Channel | Name | Station | Verified source approach (checked 2026-12-27) |
| --- | --- | --- | --- |
| CH 34 | Capitol Live | CAPTL | Official US House Clerk HouseLive API (`liveproxy-.../broadcastevents/YYYYMMDD`) played only when `isLiveBroadcast` is true, with official HLS plus broadcaster WebVTT captions; official US Senate floor webcast `stv` HLS built from `senate.gov/.../floor_schedule.json`. Archives are never played as live. At verification neither chamber was in a live session, so a slate is shown until one is live. |
| CH 35 | Earth from Space | NASA | Official NASA+ public API live HLS entries, preferring an ISS/spacewalk event and falling back to verified NASA+ live HLS. At verification the official Spacewalk 103 ISS HLS event and NASA+ live HLS were reachable. NASA's current YouTube-only ISS camera is **not** extracted or proxied. |
| CH 36 | Wildlife Live | WILD | Authorized public HDOnTap stream pages expose the HLS `streamSrc` for the Blackwater Wildlife Refuge Ospreys and Leesburg deer-feeder cams. The osprey HLS was verified reachable at check time; the deer feeder is a fallback when the first cam is offline. |
| CH 37 | Omaha Live | OMAH | Authorized KETV NewsWatch 7 Skycam public page and verified ChristmasLand Skycam HLS (`content.uplynk.com/channel/81bd8c4f6fe84af29e87a0ae0c9acc08.m3u8`). |

No resolver invents a URL, bypasses DRM/authentication/subscriptions/provider restrictions, extracts YouTube manifests, or labels a recording as live. When a source is unavailable, the channel shows a true-black **OFFLINE BROADCAST SLATE** with channel identity, status, source summary, automatic-retry hint and a static signal strip. Live streams are excluded from automatic shuffle by default.

### Aviation Live — CH 47 (silent authorized camera image)

| Channel | Name | Station | Default source |
| --- | --- | --- | --- |
| CH 47 | Aviation Live | AVIA | **AviationWX.org public API** camera: Scappoose Airport (KSPB) North Runway, operator `aviationwx`, `access_type: public`, `permission_required: false`, camera `refresh_seconds: 60` |

**Flightradar24 / YouTube research result:** the page `https://www.youtube.com/@Flightradar24DotCom/streams` is a YouTube channel streams listing, not a playable stream URL; individual feeds are YouTube live videos and may be offline. Flightradar24's Terms of Service restrict automated access/retrieval/display to a human-operated browser/app (and prohibit unauthorized scraping/copying), while YouTube's embed terms require the YouTube player and prohibit extracting the underlying media. MattFlix therefore does **not** fetch, scrape, extract, proxy or transcode Flightradar24 or YouTube feeds. No claim is made that any particular Flightradar24 feed is live or accessible.

**Why AviationWX.org:** it publishes a documented public API intended for programmatic weather-camera access, with anonymous limits of 50 requests/minute, 500/hour and 2,000/day; the KSPB camera is listed as a public airport camera with no permission requirement and an explicit attribution string. MattFlix fetches only the current still image (`?size=360`, a 640×360 JPEG, about 29.6 KB at verification) into memory, converts it to aspect-preserving ASCII on a true black background with black letterbox bars, and keeps no file, recording, proxy or redistribution. Default polling is **60 seconds** (clamped 60–900 seconds), which is at most 1 request/minute, 60/hour and 1,440/day even if watched continuously for 24 hours; the decoder is active only while CH 47 is watched. The bottom footer shows `Weather data from AviationWX.org`, the camera label and `SILENT CAMERA`; there is no audio or caption path. Live images need Pillow; if Pillow is absent the channel shows an offline slate explaining that instead of crashing. Image fetch/decode failure ends the decoder and the channel shows its offline slate with the error and automatic retry.

**Access, playback and licensing limitations (report):** AviationWX.org data is provided as-is, is not for life-safety use and should be verified against official sources; abusive use can lead to blocking. Its API attribution is required when using the data, and the camera image remains subject to the camera operator's rights: MattFlix displays the current image locally only and does not record, store or redistribute it (tests and README previews use synthetic generated images only, never real camera frames). Because these are still images, updates are typically once per minute rather than continuous video, and ASCII loses fine detail, especially at night or in poor weather. FAA WeatherCams (`https://weathercams.faa.gov`) was also investigated: it is an official FAA supplementary product with images generally updated about every 10 minutes, includes FAA-owned and third-party cameras, and states images may only be used to improve situational awareness and not for regulatory flight decisions. It is not enabled by default; an owner may add an authorized camera image feed only after confirming that feed's permission and attribution terms. Additional feeds are configurable (below); the channel tries configured feeds in order and uses the first with fresh metadata and no recent fetch error.

**Configuration:**

| Variable | Default | Purpose |
| --- | --- | --- |
| `CATFLIX_AVIATION_FEED_URL` | unset | Single authorized direct HTTP(S) image URL; overrides the feeds file and built-in default |
| `CATFLIX_AVIATION_FEED_LABEL` | `Authorized aviation camera` | Camera label shown in the footer |
| `CATFLIX_AVIATION_FEED_PAGE` | unset | Source page URL for the configured feed |
| `CATFLIX_AVIATION_ATTRIBUTION` | `Authorized aviation camera feed` | Required attribution text for a custom feed |
| `CATFLIX_AVIATION_METADATA_URL` | unset | Optional JSON metadata endpoint checked for `captured_at` freshness |
| `CATFLIX_AVIATION_REFRESH_SECONDS` | `60` | Image refresh interval, clamped to `60`–`900` seconds |
| `CATFLIX_AVIATION_FEEDS_FILE` | `~/.config/catflix/aviation_feeds.json` | JSON feed list for additional authorized cameras |
| `CATFLIX_AVIATION_OFFLINE` | `0` | `1` forces the aviation offline slate without network access |
| `CATFLIX_LIVE_TEST_SOURCE` | `0` | `1` uses the local synthetic video source for CH 47 (no network/Pillow) |

Example feeds file (`~/.config/catflix/aviation_feeds.json`); add only feeds you are authorized to retrieve and display, keep their required attribution, and list the camera's refresh interval:

```json
{
  "feeds": [
    {
      "url": "https://api.aviationwx.org/v1/airports/kspb/webcams/0/image?size=360",
      "label": "Scappoose Airport - North Runway",
      "source_page": "https://kspb.aviationwx.org/",
      "attribution": "Weather data from AviationWX.org",
      "refresh_seconds": 60,
      "metadata_url": "https://api.aviationwx.org/v1/airports/kspb/webcams",
      "metadata_index": 0,
      "max_age_seconds": 7200
    }
  ]
}
```

Optional Pillow (`python3-pil`; Pillow 12.3.0 was present on the build machine) is required for real camera images; CH 47 does not require FFmpeg. No footage is downloaded to disk or added to the repository.

### Architecture

- `live_video.py` is the reusable, curses-independent engine: `ResolvedSource`/`SourceResolution`, WebVTT/SRT parsers, `CaptionManager`, `AsciiRenderer`/`AsciiFrame`, `SyntheticVideoSource`, `SyntheticDecoder`, `FfmpegDecoder`, `LiveVideoPlayer`, `AdaptiveFrameRate`, optional `WhisperCaptionWorker` and decoder-free `draw_live_preview`.
- `live_sources.py` holds channel metadata and the source resolvers described above. `channels/live_tv.py` is the MattFlix adapter (`LiveTVChannel`) and offline slate.
- FFmpeg is an optional external process with no X11, Wayland, desktop or graphical player requirement. It decodes authorized HLS or direct video to raw RGB at `cols × (content_rows × 2)` with aspect-preserving scale and black letterbox; the renderer downsamples vertical pixel pairs into terminal cells (`cell_aspect = 0.5`).
- Rendering supports grayscale and ANSI coloured ASCII (default; 24-bit `to_ansi()` foreground on true black `\x1b[40m`; the curses adapter maps cells to the existing foreground palette), luminance ramp ` .:-=+*#%@` (dark cells stay blank), brightness/contrast adjustment, automatic aspect correction and bounded frame buffers (3 frames by default).
- Adaptive live rendering targets 8–12 FPS (based on measured work), separate from MattFlix's Eco/Balanced/Smooth screen FPS profiles. Only the live channel currently being watched starts one decoder; construction/`update()` do not.
- `LiveVideoPlayer` reconnects with bounded exponential backoff, rotates to the next verified source when a candidate fails, refreshes resolution after an offline period, and runs its decoder in a daemon thread. `close()` terminates the process group (SIGTERM then SIGKILL) and joins the reader; Whisper worker processes and temp files are stopped on channel change, guide open and exit.
- Opening the guide suspends the live decoder; guide/menu previews use `draw_live_preview` (animated status/TV frame, no FFmpeg, no network, no decoder). Rapid channel switching stops the previous decoder immediately and closes it when the wipe completes.

### Captions and subtitles

- The bottom 3–4 terminal rows are reserved for captions (label row plus up to 3 wrapped lines; 4 rows at 80×30, 3 on medium terminals, 0 on very short terminals). Live TV's HUD leaves the bottom rows free so subtitles remain readable; the classic channel banner is positioned above the live caption area.
- The label row always distinguishes **`CC BROADCASTER`** (preferred; official WebVTT/SRT and matching cues synchronized to the video frame clock), **`AI CAPTIONS (WHISPER)`** (optional local Whisper CLI when no broadcaster captions are available) and **`CAPTIONS UNAVAILABLE`**. The local synthetic test source uses a separate clearly labelled **`CC SYNTHETIC TEST`** track.
- Whisper is **off by default**. Enable with `CATFLIX_LIVE_WHISPER=1`; MattFlix looks for `whisper`, `whisper-cli` or `whisper.cpp`, or `CATFLIX_WHISPER_CMD`. A locally installed FFmpeg captures short audio chunks; the worker never invents dialogue, and no speech-to-text service is contacted. Whisper latency/accuracy has not been measured on the physical console here.
- Broadcaster VTT/SRT cues are synchronized against the live playback clock since joining the stream. If a broadcaster's caption timestamps are relative to the event start instead of the HLS join point, cues may be offset until that broadcaster supplies aligned timestamps; no dialogue is fabricated to fill gaps.

### Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `CATFLIX_LIVE_COLOR` | `1` | `1` coloured ANSI palette mapping, `0` grayscale |
| `CATFLIX_LIVE_BRIGHTNESS` | `0` | `-100` to `100` brightness adjustment |
| `CATFLIX_LIVE_CONTRAST` | `0` | `-100` to `100` contrast adjustment |
| `CATFLIX_LIVE_SUBTITLE_ROWS` | `0` | `0` automatic (4/3/0), or fixed `1`–`4` |
| `CATFLIX_LIVE_RAMP` | ` .:-=+*#%@` | custom luminance ramp (must start with a space) |
| `CATFLIX_FFMPEG` | auto-detect | explicit FFmpeg executable path/name |
| `CATFLIX_LIVE_WHISPER` | `0` | `1` enables optional local Whisper captions when broadcaster CC is unavailable |
| `CATFLIX_WHISPER_CMD` / `CATFLIX_WHISPER_ARGS` | auto-detect / SRT defaults | local Whisper command and arguments |
| `CATFLIX_LIVE_TEST_SOURCE` | `0` | `1` replaces every live resolver with the local synthetic video test source (no network/FFmpeg) |
| `CATFLIX_LIVE_TEST_CAPTIONS` | `0` | `1` with the synthetic source adds the clearly labelled synthetic test captions |
| `CATFLIX_REMOTES_CONFIG` / `MATTFLIX_REMOTES_CONFIG` | `~/.config/catflix/remotes.json` | Private remote profile file; `MATTFLIX_*` wins |
| `CATFLIX_REMOTE_DEDUPE_MS` / `MATTFLIX_REMOTE_DEDUPE_MS` | `100` | Duplicate remote action suppression window (0–1000 ms); `MATTFLIX_*` wins |

If FFmpeg is not installed, a real live channel shows its offline slate with **`FFMPEG NOT INSTALLED`** and starts no subprocess; install FFmpeg yourself to receive real streams. FFmpeg and Whisper were not installed on the build machine, so real FFmpeg/Whisper runtime and physical 80×30 CPU/memory/FPS acceptance remain owner checks.

### Remote configuration (Spotlight, G60S Pro, Cardputer, keyboard/keypad)

**Settings > Remotes** opens the remote configuration wizard. It supports read-only device discovery, button testing, custom button assignments, persistent per-device profiles, simultaneous remotes, duplicate-event suppression, connection/reconnection status and restore defaults. Standard keyboard and numeric keypad profiles stay connected through terminal input. The G60S Pro and M5Stack Cardputer ADV profiles never guess hardware IDs: bind an identity actually observed in discovery or by `evtest`. Spotlight keeps its verified contextual behavior and Bluetooth-over-USB policy. See [`REMOTE-CALIBRATION.md`](REMOTE-CALIBRATION.md) for the physical evtest procedure, the audited keyboard-shortcut conflict table and the `mattflix-remote-v1` Cardputer firmware contract (`https://github.com/Mattjhagen/MattFlix-Remote`). No udev, permission or R510 change is made.

### Integration

- CH 34–CH 37 are tunable with two digits (`34`, `35`, `36`, `37`) and aliases, appear in the classic satellite guide with lightweight status previews and placeholder schedule entries (`~`), appear in the retro channel menu, and participate in circular channel surfing and Spotlight navigation with the approved V2.4.1 mapping unchanged (Middle = up/previous, Bottom = down/next, Top = guide/select/double-click pause).
- CH 99 Customer Information Network now mentions CH 34–CH 37, their shuffle exclusion, offline slate, caption labels and guide status-only previews in its existing chapters/announcements without changing its 300-second loop structure.
- CH 97/98 and all existing channels are preserved. No R510 or VulnWatch code is changed.

### Personal Cinema Network — CH 38 MattFlix Cinema and Virtual Linear TV (CH 40–CH 46, CH 48–CH 52)

CH 38 turns the shared ASCII video engine into a private, owner-only movie channel. The movie library stays on the owner's Dell R510. By default MattFlix **prefers decoding on the R510 with its existing FFmpeg/FFprobe** and receives only small RGB frames (via SSH stdout) for Kali to convert to ASCII; Kali still runs the UI, ASCII conversion, subtitle rendering, scheduling and private catalog/state. Local decoding (`CATFLIX_CINEMA_DECODE_MODE=local`) remains available as a fallback. Access uses the existing passwordless SSH connection to the `r510` alias, batch mode, read-only; it never disables host-key checking and never weakens authentication. If Tailscale SSH asks for owner authentication, MattFlix reports that clearly and asks the owner to run `ssh r510` once. No R510 software is installed, no R510 configuration or media is changed, and no new externally accessible service is created. The library is never exposed publicly, no movie is downloaded from the internet and no DRM is bypassed.

| Channel | Name | Station | Status |
| --- | --- | --- | --- |
| CH 38 | MattFlix Cinema | CINE | **Enabled working proof of concept** |
| CH 39 | MattFlix Action | ACTN | Reserved, not tunable/registered yet |
| CH 40 | MattFlix Comedy | COM | **Virtual Linear TV — enabled** |
| CH 41 | MattFlix Sci-Fi | SCFI | **Virtual Linear TV — enabled** |
| CH 42 | MattFlix Classics | CLSC | **Virtual Linear TV — enabled** |
| CH 43 | MattFlix Documentary | DOC | **Virtual Linear TV — enabled** |
| CH 44 | MattFlix Late Night | LATE | **Virtual Linear TV — enabled** |
| CH 45 | MattFlix Series | SERI | **Virtual Linear TV — enabled** |
| CH 46 | MattFlix Shorts | SHOR | **Virtual Linear TV — enabled** |
| CH 47 | Aviation Live | AVIA | Preserved silent authorized camera channel (see above) |
| CH 48 | MattFlix Action | ACTN | **Virtual Linear TV — enabled** |
| CH 49 | MattFlix Drama | DRAM | **Virtual Linear TV — enabled** |
| CH 50 | MattFlix Thriller | THRL | **Virtual Linear TV — enabled** |
| CH 51 | MattFlix Family | FAM | **Virtual Linear TV — enabled** |
| CH 52 | MattFlix Animation | ANIM | **Virtual Linear TV — enabled** |

**Media catalog:** read-only discovery walks the configured library root (max depth 6) and indexes MP4, MKV, AVI, MOV and WebM files into a private local SQLite database on Kali (`~/.config/catflix/cinema/cinema.sqlite3`, owner-only permissions, untracked). It records FFprobe metadata when available: duration, video codec, resolution, audio tracks, embedded subtitle tracks, title tags and episode identifiers. New or changed files (by size/mtime) are probed incrementally with bounded concurrency (`CATFLIX_CINEMA_PROBE_WORKERS`, default 4); unchanged files reuse the SQLite row without another FFprobe or SSH call. Files are classified as movie, episode, clip or incomplete without assuming every video is a unique movie. Series/episode fields are searchable and sorted by series, season and episode. When FFprobe is unavailable or has no metadata, a conservative 90-minute fallback duration is used and playback still works with FFmpeg; no metadata is guessed beyond the filename classification rules.

**Media support:** authorized unencrypted local MP4, MKV, AVI, MOV and WebM. Embedded text subtitle tracks and sidecar SRT, VTT, ASS/SSA files are supported; embedded text subtitles are extracted on the R510 over SSH in remote mode, and sidecars are read read-only. Bitmap subtitle streams are skipped honestly. Audio is always disabled by default (`-an`); there is no audio output path. Rendering supports grayscale or coloured ASCII, high-contrast mode, aspect-ratio correction, letterboxing, true black backgrounds, readable synchronized subtitles labelled **`CC MOVIE SUBTITLES`**, resume positions, favorites, recently watched, and seeking where supported.

**Broadcast scheduler and continuity:** each cinema channel has a deterministic wall-clock schedule anchored at 2024-01-01 UTC, cycling through the sorted authorized movie list. Each movie slot includes a 30-second original continuity block after the feature: first a **station identification bumper** (`ORIGINAL STATION IDENT`), then an **upcoming-movie introduction** (`MOVIE INTRODUCTION` / `UP NEXT`), then an **intermission** countdown with `UP NEXT`. These are original MattFlix slates; no decoder runs during them, and they are included in the guide description. Movies logically progress when the user is watching something else because the scheduler is a pure function of wall-clock time; no decoder or SSH fetch runs for an unwatched channel. Tuning back calculates the current movie and its exact playback timestamp and starts at that offset. The classic guide shows actual movie titles (`*`), start/end times, durations and upcoming programming through the cinema schedule provider; guide/menu previews are decoder-free status previews (`CINEMA PREVIEW`).

**On-demand mode:** with CH 38 highlighted in the guide, press `O` to open the on-demand browser (or press `O` while watching CH 38). The browser browses the local catalog, searches titles, resumes playback, shows recently watched and favorites, plays from the beginning, and selects subtitle tracks. Keyboard: `↑`/`↓` move, `PageUp`/`PageDown`/`Home`/`End` jump, `1`–`5` or `Tab`/`←`/`→` choose ALL/RESUME/RECENT/FAVORITES/SEARCH, `/` searches, `Enter`/`Space` plays or resumes, `B` plays from the beginning, `F` toggles favorite, `S` cycles subtitles, `W` explicitly transcribes one selected movie with local Whisper when enabled, `R` refreshes the library, `Esc` closes. Spotlight: Next/Back move, Top single selects/plays, Top double toggles favorite. During CH 38 playback: `T` cycles subtitles, `,`/`.` (or `<`/`>`) seek back/forward 10 seconds, `B` restarts from the beginning in on-demand mode, `R` retries after a fetch error, and `O` opens the library browser. Seeking or playing from the beginning switches that playback to on-demand mode so wall-clock scheduling does not snap the movie back.

**Virtual Linear TV (CH 40–CH 46, CH 48–CH 52):** each enabled genre/series channel selects only titles whose genre metadata is verified (or verified series episodes on CH 45), checks that the media is available first, and schedules nothing when the channel has no verified titles. Filenames are never used to invent a genre. Each channel has a deterministic **persistent seven-day schedule** in private local state (`virtual_tv_schedule.json`, 0700 directory/0600 file) with exact start/end times and a wall-clock broadcast clock; schedules survive restart and progress while unwatched. Opening the guide builds listings/descriptions without starting a decoder, and only the tuned channel starts a decoder. Broadcast boundaries auto-transition to the next scheduled program; missing/deleted scheduled files are shown as unavailable rather than silently replaced.

While watching a virtual channel: `R` (or `B`) starts the current live program from the beginning as an independent **Start Over** session; `V` returns to **Watch Live / Go Live** at the wall-clock position; `W` toggles **Watch Later** in the private watchlist; `I` opens the program info card with verified description, genres and poster (or an honest “no verified metadata” message); `O` opens the **Virtual TV options** menu (Watch Live/Go Live, Start Over, Watch Later, Program Info, Cast Current Program, Close). Start Over and Go Live never edit the persisted schedule. The Cast option opens the existing Play On chooser, which lists only verified local/discovered destinations; DLNA remains browse-only. Virtual channels are excluded from shuffle and keep CH 47 in its original position. The classic guide shows actual movie titles (`*`) with start/end times and upcoming programming for virtual channels, using `LINEAR TV PREVIEW` in decoder-free previews.

**Optional one-movie Whisper captions:** local Whisper is **off by default**. Set `CATFLIX_CINEMA_WHISPER=1` and press `W` in the browser for one selected movie; the full library is never processed automatically. MattFlix extracts mono 16 kHz audio with FFmpeg (on the R510 over read-only SSH in remote mode, or with local FFmpeg), runs the locally installed Whisper CLI (`whisper`/`whisper-cli`/`whisper.cpp` or `CATFLIX_WHISPER_CMD`), and caches the timestamped SRT separately under `~/.config/catflix/cinema/transcripts/<movie_id>.whisper.srt` (owner-only, never next to original media). These cues are clearly labelled **`AI CAPTIONS (WHISPER)`** and the subtitle track is labelled automated transcription; they stay synchronized to the movie clock and an empty/unparseable transcript is an error, so no dialogue is invented. Real Whisper accuracy/performance was not tested here because Whisper is not installed on this build machine.

**Privacy and local state:** the real movie catalog and filesystem paths stay in the private local SQLite database `~/.config/catflix/cinema/cinema.sqlite3`, and watch history, resume positions, favorites and subtitle choices stay in `~/.config/catflix/cinema/state.json` (override `CATFLIX_CINEMA_STATE_DIR`). Remote mode streams only small RGB frames and does not copy full movies to Kali; if local-decode fallback is enabled, fetched remote copies are cached read-only under `~/.cache/catflix/cinema/` (`CATFLIX_CINEMA_CACHE_DIR`). Private files are created with owner-only permissions where supported. Nothing in this repository contains real movie listings, paths, frames, subtitles, watch history, credentials or copyrighted media; README GIFs and tests use original synthetic test footage only.

**Performance and lifecycle:** target is the physical Kali 80×30 console at 8–12 FPS in Eco mode (Eco start 12 FPS). Only one active movie decoder (local or remote over SSH) runs at a time, only while CH 38 is watched. FFmpeg decode threads are bounded (`-threads 2`); remote R510 decoding also runs under `nice -n 10` by default (`CATFLIX_CINEMA_REMOTE_NICE=0` disables). Remote commands are restricted to the configured library root and every path/argument is safely quoted, including spaces and shell metacharacters; no shell is evaluated locally. Channel change, guide/browser open, resize, suspension and application shutdown terminate decoder, embedded-subtitle FFmpeg and SSH subprocess groups (including remote decoding SSH processes), and subtitle/output workers are joined. Guide thumbnails/previews are decoder-free. The remote client uses non-interactive batch mode with the existing `~/.ssh/config`, never disables host-key checks, and never writes to R510.

| Variable | Default | Purpose |
| --- | --- | --- |
| `CATFLIX_CINEMA_REMOTE_ROOT` | unset | Owner-configured approved R510 movie library directory (read-only); no SSH is attempted until this is set and CH 38 is tuned. Candidate owner paths (not set or tested by default): `/srv/storage/MBMovies/MBDownload` and broader `/srv/storage/MBMovies`; confirm mount aliases/duplicates before indexing. |
| `CATFLIX_CINEMA_LOCAL_DIR` | unset | Explicit local/development movie directory for synthetic or authorized local testing (read-only) |
| `CATFLIX_CINEMA_SSH_HOST` | `r510` | Existing passwordless SSH host alias |
| `CATFLIX_CINEMA_SSH` | `ssh` | SSH executable (tests use a fake script) |
| `CATFLIX_CINEMA_DECODE_MODE` | `auto` | `auto`/`remote`: decode on R510 with remote FFmpeg; `local`: fetch read-only into private cache and decode on Kali |
| `CATFLIX_CINEMA_REMOTE_FFMPEG` | `ffmpeg` | FFmpeg executable name on the R510 (existing installation; never installed by MattFlix) |
| `CATFLIX_CINEMA_REMOTE_FFPROBE` | `ffprobe` | FFprobe executable name on the R510 |
| `CATFLIX_CINEMA_PROBE_WORKERS` | `4` | Bounded concurrent probe workers during catalog indexing |
| `CATFLIX_CINEMA_REPROBE` | `0` | `1` re-probes unchanged files on the next refresh; default reuses SQLite catalog rows incrementally |
| `CATFLIX_CINEMA_REMOTE_NICE` | `10` | `nice` level prefix for remote R510 FFmpeg decoding; `0` disables |
| `CATFLIX_CINEMA_WHISPER` | `0` | `1` enables explicit one-movie Whisper transcription with browser `W`; never automatic |
| `CATFLIX_CINEMA_STATE_DIR` | `~/.config/catflix/cinema` | Private catalog, metadata cache and watch state |
| `CATFLIX_CINEMA_CACHE_DIR` | `~/.cache/catflix/cinema` | Private local cache for fetched remote movies |
| `CATFLIX_CINEMA_TEST_SOURCE` | `0` | `1` uses original synthetic movie footage, no SSH/FFmpeg needed |
| `CATFLIX_CINEMA_COLOR` | live setting (`1`) | `0` grayscale movie rendering, `1` coloured ASCII |
| `CATFLIX_CINEMA_HIGH_CONTRAST` | `0` | `1` enables high-contrast rendering |
| `CATFLIX_FFMPEG` / `CATFLIX_FFPROBE` | auto-detect | Explicit FFmpeg / FFprobe executables |

Synthetic preview without R510 or FFmpeg:

```sh
CATFLIX_CINEMA_TEST_SOURCE=1 python3 catflix.py --channel 38
# Guide selected on CH 38, press O to browse the synthetic test library
```

Real R510 proof of concept (requires owner approval and the actual remote path; not run by this branch):

```sh
# Do not run until the owner approves and confirms the remote library path.
CATFLIX_CINEMA_REMOTE_ROOT='/srv/storage/MBMovies/MBDownload' python3 catflix.py --channel 38
# Optional local-decode fallback:
CATFLIX_CINEMA_REMOTE_ROOT='/srv/storage/MBMovies/MBDownload' CATFLIX_CINEMA_DECODE_MODE=local python3 catflix.py --channel 38
```

### V2.5 README previews (synthetic source)

These GIFs are captured from the real `catflix.py` process at 120×36 using the local synthetic video test source and synthetic test captions only; no public broadcast, webcam, NASA/KETV content, real R510 movie, filename, frame or subtitle is recorded.

![CH 38 MattFlix Cinema synthetic ASCII preview](assets/gifs/cinema.gif)

![CH 38 MattFlix Cinema on-demand browser synthetic preview](assets/gifs/cinema-browser.gif)

![CH 34 Capitol Live synthetic ASCII preview](assets/gifs/capitol-live.gif)

![CH 35 Earth from Space synthetic ASCII preview](assets/gifs/earth-from-space.gif)

![CH 36 Wildlife Live synthetic ASCII preview](assets/gifs/wildlife-live.gif)

![CH 37 Omaha Live synthetic ASCII preview](assets/gifs/omaha-live.gif)

### V2.5 testing and acceptance status

- **Deployment checkpoint (2026-12-28):** production release `/home/matt/CatFlix-release-v2.5` is running the verified V2.5 branch; all four launchers (`mattflix`, `MattFlix`, `catflix`, `CatFlix`) are installed and backed up; QuickLaunch is enabled on physical tty4 with an idempotent `~/.zshrc` block; the R510 catalog has 760 media rows; Metadata Review shows 42 auto matches and 37 pending owner items with a PENDING filter; native `vlc`/`mpv`/`ffmpeg` installation is still blocked by sudo. The full regression passed **627 tests**; `tests/test_black_background.py` is now isolated from the owner's real R510 config and closes controllers so test runs cannot leave remote decoders. See [`V2.5-PRODUCTION-ACCEPTANCE.md`](V2.5-PRODUCTION-ACCEPTANCE.md).
- Historical baseline suite: **469 tests pass** (`python3 -m unittest discover -s tests -q`, 110.27 s), including 8 Aviation Live tests, the global black-background tests and real `TERM=linux` PTY attribute tests (`tests/test_black_background.py`, `tests/test_black_background_pty.py`), the 31 previous V2.5 live tests and 32 new Personal Cinema tests: CH 38 registration/guide/alias/shuffle exclusion, enabled Virtual Linear TV CH 40–46/48–52 and preserved CH 39 reserved, ASS/SRT/VTT parsing and movie caption labels, audio-disabled/seeking FFmpeg commands with bounded threads, high-contrast/grayscale, local scan and private SQLite catalog cache, MP4/MKV/AVI/MOV/WebM sidecar and embedded subtitle discovery, movie/episode/clip/incomplete classification, episode identifiers and series/episode search order, synthetic and sidecar/embedded subtitle loading, optional one-movie Whisper audio extraction/caching/AI label, deterministic wall-clock scheduling with original station ident/movie intro/intermission continuity slates and upcoming guide entries, private state persistence/resume/favorites/recent/search/subtitles, fake read-only SSH listing/fetch/cancellation, remote FFprobe catalog probing, incremental cache reuse, remote embedded subtitle extraction, remote FFmpeg decode preference with quoted paths, nice priority and no full movie transfer, path restriction, lazy decoder start, fake FFmpeg subprocess termination on close, wall-clock recalculation after return, decoder-free browser/previews, guide `O` browser and Spotlight flow, on-demand suspend/resume, seek, subtitle cycling, play-from-beginning, ended slate and rapid channel switching.
- Synthetic benchmark on this build machine (`python3 scripts/benchmark_cinema.py --duration 5 --fps 12`, 80×30 Eco): **11.99 actual FPS** (12 target), **43.06% of one core** (2.155 CPU s over 5 s), **30.4 MB RSS**, average frame work **15.64 ms**, subtitle clock deviation **56.6 ms average / 132.5 ms max**, subtitle cue coverage **60/60**, **0 external network bytes / 0 R510 SSH requests**, and close+restart channel switching **26.2 ms average / 31.4 ms max**. These are synthetic in-process on-demand measurements on this machine, not physical Kali or real FFmpeg/R510 remote-decode/network measurements.
- Verified locally with synthetic footage at 80×30/120×36: coloured ASCII on true black, `CC MOVIE SUBTITLES` label and synthetic footer, guide schedule/preview, browser controls, fake FFmpeg/FFprobe/SSH subprocess cleanup, and synthetic README GIFs.
- CH 47 verification: headless 80×30 rendering and a PTY run sized to 80×30 both fetched the real AviationWX.org KSPB image into memory (640×360 JPEG, 29,579 bytes), reached `LIVE` in under one second, rendered readable ASCII on black with black letterbox bars, showed the `Weather data from AviationWX.org` attribution and `SILENT CAMERA`, and exited cleanly on `Q`. The 80×30 PTY run showed CH 47, Aviation Live, `SILENT CAMERA` and the attribution. A 12-second watched headless measurement (80×30, default 60 s refresh, no PTY) used 0.815 CPU seconds, about 6.8% of one core, with 43.7 MB peak RSS for the Python process including imports; network use is one ~29.6 KB image fetch per 60 seconds (about 0.5 KB/s, 42.6 MB/day if watched continuously for 24 hours), staying below AviationWX.org's anonymous limits. Synthetic tests cover letterbox/aspect ratio, configured feed validation, stale metadata and fetch failure offline messages, guide/preview integration and shuffle exclusion. Physical Kali `tty4` console inspection and long-duration real-camera CPU/network measurement remain owner checks; no physical console was available in this environment.
- Black-background audit: see [`V2.5-BLACK-BACKGROUND-AUDIT.md`](V2.5-BLACK-BACKGROUND-AUDIT.md) for the channel-by-channel acceptance table and the physical `tty4` build verification. All 43 registered playback channels have explicit black backgrounds in `TERM=linux` 80×30 PTY tests; only the nostalgic guide uses blue. The old physical `tty4` process was on the stale `/home/matt/CatFlix` checkout (`d0e72a5`, v2.2.0); that checkout is preserved unchanged, while the approved release now runs from `/home/matt/CatFlix-release-v2.5`. Physical monitor confirmation remains an owner check.
- Not verified here: physical Kali 80×30 appearance/FPS/CPU/memory with real streams/movies, a real FFmpeg/FFprobe binary on Kali (absent; R510 has FFmpeg 8.0.1/FFprobe per verified infrastructure, not contacted), real Whisper transcription (absent), live House/Senate video during an active session, and a real movie from the owner's R510 library. No SSH command was sent to the R510 and no media path was inspected or indexed from this worktree; **separate owner approval and remote path confirmation are required**. Remote-decode versus local-decode CPU/RAM/network/subtitle-sync/channel-switch benchmarking on the real R510 and physical Kali remains a post-approval check; R510 mount aliases (`/srv/storage/MBMovies`, `/srv/storage/MBMovies/MBDownload`, `/home/matt/MBMovies`) also still need read-only owner inspection before indexing so duplicates/backups are excluded.

## Midnight Entertainment OS — Home and Guide (v2.5 feature branch)

MattFlix now starts on an original true-black **Midnight Home** launcher unless you choose another startup screen.

- **Home:** Watch TV, Live TV, Movies, TV Series, YouTube, Aviation, Ambient, Bible & Classics, My Day and Settings, with a live featured preview, Continue Watching, Recently Watched, Favorites, What's On Now, clock, network status and battery. YouTube is READY (optional official app); TV Series remains marked `SOON` with an honest unavailable slate until its dedicated UI ships.
- **Startup:** choose Home, Program guide or Last channel in **Home → Settings → Startup screen**, or use `--startup home|guide|last` / `CATFLIX_STARTUP`. Explicit `--channel`, `--open-guide`, `--resume-last` and `--ambient-mode` keep their existing behaviour.
- **Guide:** press `C` to cycle All → Live TV → Movies → Story → Utility → Ambient; `A` still toggles Ambient ↔ All. Current-slot progress, animated previews, categories and circular surfing are preserved. `G` or `KEY_HOME` opens Home from playback or the guide, and `Esc` returns to playback. Press `G` on Home to return to playback.
- **Remote:** Up/Down move selection, Enter selects, Esc backs out, and the existing Spotlight mappings are preserved on Home and Settings.

![Midnight Home at 80x30](assets/midnight/home-midnight-80x30.png)

*Live 80×30 `TERM=xterm-256color` capture of Midnight Home (real `catflix.py` in tmux).*

![Midnight Guide at 80x30](assets/midnight/guide-midnight-80x30.png)

*Live 80×30 Midnight guide with Obsidian background, amber selection, animated preview and current-slot progress.*

Animated previews: [Home](assets/gifs/home-midnight.gif) · [Guide](assets/gifs/guide-midnight.gif). Regenerate with `python3 scripts/capture_midnight_screens.py`.

## Shared playback engine — Native fullscreen (mpv), VLC, Chromium and experimental ASCII

MattFlix keeps its physical 80×30 terminal as the primary interface, while video-backed channels play real fullscreen video on the physical monitor by default:

1. **Native mpv** (default) — borderless fullscreen video on the physical display (`CATFLIX_PLAYER_DISPLAY=:0`), black background, aspect-preserving, libass subtitles, OSD channel/program overlays. Tuning a video-backed channel starts playback automatically. A persistent idle mpv IPC host is reused for channel changes so decoding does not overlap.
2. **Fullscreen VLC** — alternative fullscreen VLC, paused/seeked through the VLC rc interface.
3. **Fullscreen Chromium** — kiosk with a private profile (`~/.cache/catflix/chromium-player`) and `--app=<uri>`, used for official browser viewing pages and YouTube.
4. **ASCII Video (Experimental)** — optional terminal conversion only. It is never selected automatically, and native playback never silently falls back to ASCII video. Original ASCII animated channels remain unchanged in both modes.

**Choose a mode:** press `P` during playback or in the CH 38 movie browser to open the playback chooser (`↑/↓` or Spotlight Next/Back, Enter/Top to apply, Esc to cancel), or set it in **Home → Settings → Playback mode**. CLI: `--playback-mode mpv|vlc|chromium|ascii`; environment: `CATFLIX_PLAYBACK_MODE`. Tuning a live, CH 38 or virtual linear channel in a native mode starts the persistent fullscreen player automatically; if no authorized source or an unavailable player is detected, MattFlix reports the reason and does not start a terminal video decoder.

**Native controls:** during mpv playback use numeric channel tuning, circular channel up/down, Last Channel (`Z`), Guide (`F`/`F1`), Home (`G`/Home), play/pause (Space), volume (`+`/`-`), mute (`M`), rewind/fast-forward (Left/Right or `,`/`.`), subtitles (`T`), Start Over (`R`), Go Live (`V`) and Exit (`Q`/Esc). Spotlight Top single pauses/resumes, Top double exits back to MattFlix (where Top single opens the Guide), and Middle (up/previous) and Bottom (down/next) change channels with circular wrap. Cardputer/Bluetooth remotes use F1–F12 mappings, and custom Spotlight/remote bindings still take precedence. Only the watched channel is active; mpv is stopped and reaped on exit.

**Scheduled and on-demand playback:** virtual linear channels CH 40–46 and 48–52, and CH 38, calculate the elapsed position in the scheduled program and begin at the live position, continue automatically to the next slot, and support Start Over/Go Live. On-demand R510 movies and episodes stream through a read-only SSHFS mount (`~/.cache/catflix/sshfs`) instead of copying the whole file to Kali; posters, descriptions, history, resume, episode/season selection, autoplay next episode, favorites, subtitles and casting are preserved. Local/synthetic test movies without a native file are reported honestly and require the explicit experimental ASCII mode.

**Performance and display safety:** hardware decoding uses `--hwdec=auto-safe` only when an accessible DRM render node (`/dev/dri/renderD*`) is detected; otherwise software decode is used. MattFlix verifies a non-root user, the player executable and an existing display socket before launch. The configured production wrapper uses the physical X11 session `:0` (not XRDP `:10`) plus the physical VT handoff helper, preserving tty4, XRDP, SSH and display security. Player processes run in their own process group and are stopped, escalated if needed and reaped so none are orphaned.

**No silent fallback:** if the player or display is unavailable, a movie file is missing, or a source is synthetic, MattFlix reports the real reason and does not convert real video to ASCII behind your back. Choose **ASCII Video (Experimental)** explicitly with `P` or `--playback-mode ascii` for test footage. External live playback is limited to the verified public channels **CH 34–37**. **CH 47 remains Aviation Live** and is never overwritten; future local television channels must use currently unused numbers.

### Owner-approved graphical setup (not applied by this code)

MattFlix never starts an X server, changes display-manager/Xorg/boot configuration, changes permissions, or launches VLC/Chromium as root. The workstation currently has VLC, Chromium, Xorg, `startx`, `Xvfb`, `xfwm4` and `xterm` installed, but the worktree shell exports no `DISPLAY`/Wayland display. In this build environment the installed VLC snap fails (`missing profile snap-update-ns.vlc` / `snapd.apparmor` disabled), so VLC currently falls back to ASCII even when a display is present. Repairing that snap or starting a session requires owner approval.

1. **Check your user and tools** (never use `sudo` to run MattFlix or a player):

   ```sh
   id -u                 # must not be 0
   chromium --version
   vlc --version || true
   echo "DISPLAY=${DISPLAY:-}" WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-}"
   ```

2. **Use an existing graphical session**, if you already have one. Run MattFlix from a terminal inside that session (so `DISPLAY`, `XAUTHORITY` and `WAYLAND_DISPLAY` are inherited), or explicitly point at its display and authorization file, for example:

   ```sh
   DISPLAY=:0 XAUTHORITY="$HOME/.Xauthority" python3 catflix.py
   ```

   If Chromium reports `Authorization required`, the `XAUTHORITY`/`WAYLAND_DISPLAY` of the active session is not available to that terminal; fix that per-session environment rather than disabling X authorization.

3. **Optional lightweight viewing session without a desktop environment** (owner-approved, manual, not persistent): from a text console as the normal user, an unused display number and unused VT can host only Xorg + `xfwm4` + one 80×30 `xterm` running MattFlix:

   ```sh
   mkdir -p "$HOME/.config/catflix"
   cat > "$HOME/.config/catflix/xinitrc" <<'EOF'
   #!/bin/sh
   xfwm4 &
   exec xterm -fa Monospace -fs 11 -geometry 80x30+0+0 -bg black -fg '#E8E8E8' -e sh -c 'cd /home/matt/CatFlix-consolidation && python3 catflix.py --no-logo; exec sh'
   EOF
   chmod 700 "$HOME/.config/catflix/xinitrc"
   startx "$HOME/.config/catflix/xinitrc" -- :1 vt8 -nolisten tcp
   ```

   Adjust the checkout path and choose a free `:N`/VT if `:1` or VT 8 is used. Exiting the xterm or ending `startx` ends the optional session. This starts no display manager or boot service and changes no Xorg permissions; it was not started from this worktree, so test it on owner-approved hardware first.

4. **Optional VLC snap repair** (owner-approved system change; not performed here). If `vlc --version` fails with `missing profile snap-update-ns.vlc` / `snapd.apparmor` disabled, review and run:

   ```sh
   sudo systemctl enable --now snapd.apparmor
   sudo snap refresh vlc
   vlc --version
   ```

   Do not run VLC/Chromium/mpv or MattFlix with `sudo`. If you do not approve this change, use Fullscreen Chromium or the explicit experimental ASCII Video mode.

5. **Optional environment overrides:** `CATFLIX_PLAYER_DISPLAY` selects a display without changing `DISPLAY`; `CATFLIX_MPV_BIN`, `CATFLIX_VLC_BIN` and `CATFLIX_CHROMIUM_BIN` select alternate executables (the production wrapper uses the physical VT helpers under `~/.local/libexec/catflix-vt/`); `CATFLIX_CHROMIUM_PROFILE_DIR` overrides the private Chromium profile; `CATFLIX_MPV_IPC_DIR` overrides the mpv IPC directory; `CATFLIX_SSHFS_BIN` and `CATFLIX_SSHFS_MOUNT_DIR` override read-only SSHFS paths; `CATFLIX_DRI_DIR` overrides DRM render-node detection; `CATFLIX_X11_SOCKET_DIR` overrides the local X socket directory check (for example in isolated tests).

![Playback mode chooser at 80x30](assets/midnight/playback-chooser-80x30.png)

*Live 80×30 capture of the Midnight playback chooser with real availability detection (no display exported in this worktree shell).*

Validation on this worktree: `tests/test_playback.py` covers availability/root/display detection, command construction, process-group cleanup, terminal suspend/restore, chooser/settings, resume, Spotlight return and explicit failure handling without ASCII fallback; `tests/test_native_playback.py` covers mpv/VLC/Chromium/ASCII modes, hardware-decode detection, persistent mpv IPC with real synthetic media (including pause/seek/volume/mute/subtitles/failure/cleanup), automatic tuning, remote channel changes, scheduled positioning, auto-continue, Start Over/Go Live, intermission decoder-free state, live reconnect, on-demand autoplay next episode, read-only SSHFS streaming and subtitles. A synthetic movie with audio and subtitles was played fullscreen through the real app/mpv on an isolated Xvfb display; screenshot: `assets/validation-v2.6/native-movie-fullscreen.png`. Physical-monitor, live authorized stream, Spotlight hardware and XRDP coexistence checks still require the owner's physical session.

## What's new in v2.2 — The Broadcast Update

### Classic satellite-receiver program guide

![MattFlix classic satellite guide at 80x30](assets/v22/guide-80x30.png)

*Real live capture of the classic satellite guide at the physical 80×30 console size. Gold MATTFLIX branding, `CHANNEL GUIDE`, Spotlight battery, and local date/time sit across the header. The clipped animated preview is upper-left, the selected program's title/description/duration/status is upper-right, and a full-width rectangular half-hour grid fills the lower half with `01 MICE` channel/station cells, time columns, placeholder markers, and gold selected program cells.*

The guide captures the look of an early-2000s satellite receiver with terminal-native colours: a deep navy/royal-blue background, gold brand and selection cells, white/pale-cyan text, single rectangular borders, tight rows, and no rounded streaming-service cards. It works at **40×12, 80×24, 80×30, 120×40, 128×48, 160×50 and 240×67** (80×30 is the priority physical console size). The header always shows the brand, guide title, local date/time, and the Spotlight battery indicator when available. The upper-left preview is drawn into its own inner `Frame` and blitted cell-by-cell, so nothing leaks outside the preview box; no separate playback process is started. The upper-right panel shows the selected channel and the selected program's title, description, duration, and status (`NOW`/`UPCOMING`, `PLACEHOLDER PROGRAMMING` or `ACTUAL SCHEDULE`).

The full-width grid below has a left column with channel number and abbreviated station identifier (`01 MICE`, `02 FISH`, `18 NEWS`, `00 VULN`), followed by current and upcoming **half-hour columns** (`6:30 AM NOW`, `7:00 AM`, `7:30 AM`, ...). The first column is the current half-hour; later columns are upcoming programming. The visible grid adapts to the terminal: 80×30 uses compact one-line rows (15 channels visible, automatic scrolling), while larger screens use two- or three-line rows and more half-hour columns so the grid stays tightly filled instead of leaving large empty areas. `↑`/`↓` scrolls channels; inside the guide, `←`/`→` moves the selected half-hour column and updates the selected-program panel. The bottom row carries classic remote hints. ASCII mode (`--ascii` / ASCII frames) uses `+`, `-`, and `|` borders and ASCII arrows/markers.

The default schedule is deterministic **placeholder programming** generated from each channel's metadata; it is clearly marked with `~` in program cells, a `~ PLACEHOLDER  * ACTUAL` legend, `PLACEHOLDER PROGRAMMING` in the info panel and banner, and `PLACEHOLDER` in larger two-line grid cells. Actual scheduled programming is supported through the standard-library `schedule.py` provider API (`ScheduleProvider.programs_for(...)`); entries marked `actual=True` use `*`, `ACTUAL SCHEDULE`, and gold/cyan styling. Missing, malformed, or failing provider entries fall back to placeholder programming and can never block or break the guide. The API is ready for future MattFlix Studio AI integration without changing the renderer.

```python
from schedule import Program, ScheduleProvider

class StudioSchedule(ScheduleProvider):
    def programs_for(self, items, slot_starts, now_ts):
        return {
            "fireplace": [
                Program(
                    channel_key="fireplace", title="Yule Log Special",
                    description="Scheduled special.", duration_minutes=60,
                    actual=True, status="SPECIAL", source="catflix-studio",
                ),
            ],
        }

# Pass an instance as MattFlixApp(..., schedule_provider=StudioSchedule()).
```

A second live guide capture shows CH 18 selected with its live news preview. CH 00 shows a shield/label preview and **SAFE PREVIEW - NO SESSION** only; it never opens SSH or starts monitoring:

![MattFlix classic guide with CH 18 selected at 80x30](assets/v22/guide-news-80x30.png)

![MattFlix classic guide recording at 120x36](assets/gifs/retro-guide.gif)

*Guide recording: the real `catflix.py` process at 120×36; the recorder presses Right to open the guide, then scrolls channels and half-hour columns with real key presses while capturing the live preview and grid.*

![MattFlix guide at 120x40](assets/v22/guide-120x40.png)

*Larger-terminal adaptation at 120×40: six half-hour columns and two-line grid rows fill the space cleanly.*

### Classic channel information banner

Changing channels (keyboard, digit entry, guide Enter, or Spotlight Middle/Bottom) shows a compact classic satellite-receiver banner above the bottom HUD for four seconds. It has a gold channel-number/station badge, channel name, local time, and the current program title with placeholder/actual status and duration. The existing `Tuned to ...` toast text remains available to tests and callers, and Cat Mode suppresses the banner with the rest of the interface.

![MattFlix classic channel information banner at 80x30](assets/v22/banner-80x30.png)

*Real live capture of the classic channel banner after changing to CH 02 Fish Tank. The selected program can be real (`* ACTUAL SCHEDULE`) or default placeholder programming (`~ PLACEHOLDER PROGRAMMING`).*

### CH 18 · MattFlix News Network

![CH 18 MattFlix News Network at 80x30](assets/v22/news-80x30.png)

*Real live capture at 80×30 showing headlines fetched from the public feeds during capture. Anchors Walter Catkite and Katie Purric are fictional cat characters; the headline, source and timestamp are real RSS/Atom data.*

![CH 18 MattFlix News Network recording](assets/gifs/catflix-news.gif)

CH 18 is an animated terminal-native news broadcast: two animated cat anchors, a professional news desk with nameplates, a world-map backdrop, blinking `ON AIR` indicator, scrolling ticker, lower-third headline banner with source/category/UTC timestamp, animated speech bubbles that wrap correctly and never overlap the anchors, ticker or HUD, and an occasional harmless studio-mouse joke. Anchors alternate turns deterministically using templates around the verified headline and description; no extra facts are invented. A persistent label distinguishes **REAL NEWS** from **FICTIONAL CAT ANCHORS**.

### Real RSS/Atom news (optional, asynchronous)

- `news.py` uses only the standard library (`urllib`, `xml.etree.ElementTree`, `email.utils`, `json`, `threading`) — no API keys, no paid services, no external AI provider.
- The background worker is event-driven and starts only while CH 18 is playing or its guide preview is selected. It refreshes at most once every 15 minutes (`REFRESH_SECONDS = 900`), using the cache timestamp across restarts; it never blocks the animation or input loop and does not poll when news is inactive.
- Headlines and permitted short descriptions are cached atomically in `~/.config/catflix/news_cache.json` (override with `CATFLIX_NEWS_CACHE`). Stale cache is clearly labelled **STALE CACHED NEWS**; with no cache/network CH 18 shows **NEWS OFFLINE - NO VERIFIED HEADLINES AVAILABLE**. `--news-offline` (or `CATFLIX_NEWS_OFFLINE=1`) disables network fetching and uses only the cache.
- All external content is treated strictly as untrusted data: DOCTYPE/ENTITY feeds are rejected; markup, scripts, ANSI escapes and control characters are stripped; text is normalised and truncated; responses are bounded by timeout (6 s) and size (512 KiB). Nothing fetched is executed or interpreted as an instruction.
- Duplicate stories are removed by normalised headline. Each item keeps its source name, category, publication timestamp and link. Local Omaha/Nebraska news is optional (`CATFLIX_NEWS_LOCAL=0`).
- CH 18 is included in automatic shuffle by default; use `--no-news-in-shuffle` (or `CATFLIX_NEWS_IN_SHUFFLE=0`) to keep shuffle to CH 01–CH 17. CH 00 is never included.

Public feeds verified with real HTTP requests on 2026-12-24 (no key required):

| Category | Source | Feed | Verification |
| --- | --- | --- | --- |
| World | BBC World | `https://feeds.bbci.co.uk/news/world/rss.xml` | HTTP 200, RSS XML |
| US | NPR National | `https://feeds.npr.org/1003/rss.xml` | HTTP 200, RSS XML |
| Science | NPR Science | `https://feeds.npr.org/1007/rss.xml` | HTTP 200, RSS XML |
| Technology | NPR Technology | `https://feeds.npr.org/1019/rss.xml` | HTTP 200, RSS XML |
| Business | NPR Business | `https://feeds.npr.org/1006/rss.xml` | HTTP 200, RSS XML |
| Positive | Good News Network | `https://www.goodnewsnetwork.org/feed/` | HTTP 200, RSS XML |
| Local (optional) | Omaha World-Herald | `https://omaha.com/search/?f=rss` | HTTP 200, RSS XML |

Feeds checked but **not enabled**: Positive News returned HTTP 403 (Cloudflare challenge), KETV returned HTML instead of RSS, and Nebraska Public Media returned HTTP 404. No credentials are stored or printed.

### CH 97 · Daily Briefing Broadcast and CH 98 · Interactive Daily Dashboard

![CH 97 Daily Briefing Broadcast recording](assets/gifs/daily-briefing.gif)

*CH 97 recording from the real running app at 120×36 using the fictional `tasks.json.example` and `weather.json.example` data only. It shows the four rotating segments: priorities, appointments/travel, five-day weather, and sourced headlines.*

**CH 97** is a television-style morning briefing built from the same private `tasks.json` and `weather.json` files as CH 98. It rotates four time-based segments with animated ASCII presenters **Mittens** (morning host) and **Barometer Bea** (weather desk), anchored speech bubbles, a scrolling ticker, and an explicit lower-third for departure reminders or weather alerts. Its panels show today's priorities, upcoming appointments with verified travel only, a five-day forecast with missing days clearly labelled unavailable, and sourced headlines with source, published time, and detail. Press `R` to reload private files and the insights snapshot immediately.

**CH 98** remains the interactive dashboard: `↑`/`↓` or `j`/`k` select a task, `Enter`/`Space` toggles its checkbox (saved immediately to `tasks-state.json`), and `R` refreshes. Spotlight Middle/Bottom also move the task highlight up/down; Spotlight Top keeps its existing playback behavior (single = open guide, double = pause/resume). The dashboard also shows `UP NEXT`, departure reminders, travel details, a weather line, an appointments panel on taller screens, and a `MATTFLIX NEWS` panel. Task check-offs persist across reloads and offline restarts and are pushed to the private tasks repository when it is available.

**Verified data only:** appointments, travel and weather are read by `briefing.py` from the optional `appointments[]` array in `tasks.json` and from `weather.json`. Missing, malformed, unverified, or stale data is labelled clearly (`WEATHER UNAVAILABLE`, `weather as of ...`, `address unverified - no travel estimate`, `travel estimate unavailable`, `STALE`). MattFlix never invents travel times, traffic, weather values, forecasts or alerts. A basic routing estimate is labelled `OSRM basic estimate, no live traffic`; a traffic-aware estimate appears only with genuine live traffic. Departure reminders (30/15/5 minutes before `depart_by`) show only when verified travel exists; the optional bell is off by default (`CATFLIX_REMINDER_BELL=1`). Privacy mode (`CATFLIX_PRIVACY=1` or machine-local settings) hides appointment titles and locations while keeping travel and reminders useful. See `BRIEFING-SCHEMA-PROPOSAL.md` and `TASKS-CHANNEL-SPEC.md` for the full contract.

**Private files, never public:** calendar details, addresses, `tasks.json`, `tasks-state.json` and `weather.json` live only in the private `catflix-tasks` repository on Kali. The public repo contains only fictional examples (`tasks.json.example`, `weather.json.example`) and synthetic tests. Overrides: `CATFLIX_TASKS_FILE`, `CATFLIX_WEATHER_FILE`, `CATFLIX_TASKS_NO_GIT=1`.

**Personalized news (local, read-only):** `insights.py` optionally reads the private `catflix-insights` checkout (`CATFLIX_INSIGHTS_DIR`, default `~/.local/share/catflix-insights`; `CATFLIX_INSIGHTS_DISABLED=1` disables it). All three JSON files are strictly validated with the standard library: schema version, exact keys, source filename/source ID, dates, duplicate IDs, approval status, owner approval, UTC expiry (`approved_on <= today < expires_on`), topic exclusions, revocations across both sources, all mandatory privacy exclusions, and sensitive-topic defenses. Only approved, unexpired, unrevoked, privacy-safe topics from allowed sources can rank already-retrieved public stories. Topic deduplication prevents double weight; at most `floor(total_stories * max_personalized_fraction)` stories (never more than half, even for one story) are selected primarily for matching insights; duplicates are removed and stories need a public source URL, an offset-aware published timestamp, provenance, and age within `max_age_hours`. Missing, malformed, disabled or stale controls fail closed to unpersonalized news. The reader never performs network I/O, never writes/export conversations, never sends a profile to an external AI or search service, and never displays private topics or selection reasons on screen, in logs, in GIFs or in this README. This milestone is a local verified-data reader only: automatic checkout refresh, live CalDAV fallback and live NWS fetching are intentionally not enabled; the existing data files must supply verified values. See `BRIEFING-SCHEMA-PROPOSAL.md` and the private `catflix-insights` integration contract.

### CH 99 · Customer Information Network

![CH 99 Customer Information Network at 80x30](assets/v22/customer-info-80x30.png)

*Real live tmux capture at the physical 80×30 console size. Mr. Whiskers and the three-button Spotlight remote sit in the studio panels; the lower third, loop progress bar, scrolling announcements and offline footer stay inside the frame. The top and bottom HUD rows remain reserved for the golden TV overlay.*

![CH 99 Customer Information Network recording](assets/gifs/customer-info.gif)

*CH 99 recording from the real running app at 120×36. It shows the retro title card, Mr. Whiskers, the Spotlight remote, and the Top/Middle button highlights during the Spotlight chapter.*

CH 99 is a dedicated, original early-2000s satellite-style help channel. It runs a continuous, time-based **300-second loop** (10 chapters) with a true black background, golden headings, white text, retro title cards, television-style wipes, scrolling announcements and classic lower-third captions. It is completely offline: it has no network calls, no AI model and no external feed.

The loop covers these chapters in order:

1. Welcome to MattFlix.
2. Spotlight remote controls (animated ASCII three-button remote; each button highlights while its function is explained).
3. Navigating the classic program guide.
4. Changing channels and selecting programming (including `9` then `9` for CH 99).
5. Pause, shuffle and performance modes (Eco/Balanced/Smooth, shuffle timing, speed limits).
6. Bluetooth pairing and remote battery information (verified read-only BlueZ status, thresholds and honest charging state).
7. QuickLaunch triple-click gesture (clearly labelled **disabled by default**, with the enable command and tty4 rules).
8. Troubleshooting common problems (`TERM=xterm-256color`, `--ascii`, `--diagnostics`, `--no-spotlight`, `--news-offline`).
9. Promotional previews of other MattFlix channels (uses the real channel registry; rotates preview cards).
10. Upcoming MattFlix features (roadmap only; every item says **PLANNED ONLY - NOT AVAILABLE YET** and **ROADMAP ONLY - NOT IN THIS BUILD**).

Instructions come from implemented and verified features only. The planned roadmap mentions the ready `ScheduleProvider` API, real `actual=True` schedule data and expandable CH 99 chapters, and never presents them as available.

- **Mr. Whiskers** is an animated feline customer-service host with blinking eyes, a talking mouth, a tie and a waving paw. The Spotlight remote is an animated ASCII illustration; during the Spotlight chapter the active Top, Middle or Bottom button is shown as a gold `SELECT_BAR` block, with `BUTTON: TOP/MIDDLE/BOTTOM` in the lower third. All three buttons stay visible in every state.
- **Guide integration:** CH 99 appears at the end of the classic guide as `99 INFO` with a station ID of `INFO`, a clipped animated preview, a selected-info panel (`OFFLINE INSTRUCTIONAL LOOP - 5 MIN`) and clearly marked placeholder schedule entries (`~`). The guide's digit jump accepts `9` then `9`. The screenshot below shows CH 99 selected in the 80×30 guide.
- **Direct tuning:** during playback press `9` then `9` to tune CH 99. Pressing `9` once still tunes CH 09 immediately; another `9` within the short timeout tunes CH 99 instead. A timeout never retunes CH 09. Enter in the guide works too, and the classic channel banner shows `CH 99` / `INFO`.
- **Shuffle:** CH 99 is excluded from automatic shuffle and Cat Mode shuffle by default. Use `--ci-in-shuffle` (or `CATFLIX_CI_IN_SHUFFLE=1`) to include it; `--no-ci-in-shuffle` keeps it out. CH 00 is always excluded.
- **Responsive and ASCII-safe:** priority layout is 80×30, with compact layouts for 40×12 and 80×24 and full layouts for larger screens (up to 240×67 tested). Every glyph is ASCII or maps to ASCII; the channel uses only the black-background white/gold/cyan/dim/red playback palette and leaves the HUD rows clear for the app overlay.
- **Extensible content:** the loop is data-driven from `InstructionSegment` entries in `SEGMENTS` (`channels/customer_info.py`). Each segment carries a title, subtitle, caption beats, hint, focus button, beats and duration. `CustomerInformationChannel(..., segments=...)` accepts a replacement sequence, so chapters can be added, reordered or shortened as MattFlix evolves. `segment_at()`, `beat_at()`, `loop_seconds()` and `promo_channels()` are reusable helpers.
- **Offline and time-based:** the loop uses elapsed time only, so it works at Eco 12 FPS, Balanced 20 FPS, Smooth 30 FPS and custom speeds without changing its chapter timing. CH 18 news does not activate while CH 99 is playing or previewed.

![CH 99 selected in the classic satellite guide at 80x30](assets/v22/guide-ch99-80x30.png)

*Real live 80×30 guide capture with CH 99 selected via `9` then `9`. The animated preview shows Mr. Whiskers, the compact Spotlight buttons and the scrolling caption; the selected-info panel shows the station `INFO`, placeholder status and offline loop description.*

### v2.2 performance at 80×30

Measured with `scripts/benchmark_profiles.py` (real PTY, 15 s per run, `/proc` sampling + MattFlix stats; one run, not a general guarantee):

| Screen | Profile | Target / actual FPS | External CPU (% one core) | Internal CPU | Peak RSS | Dropped | Max gap |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CH 18 News | Eco | 12 / 11.99 | 5.76% | 4.92% | 36.9 MB | 0 of 179 | 83.6 ms |
| CH 18 News | Balanced | 20 / 19.99 | 8.62% | 7.82% | 36.9 MB | 0 of 298 | 50.3 ms |
| CH 18 News | Smooth | 30 / 29.98 | 12.22% | 11.50% | 36.9 MB | 0 of 446 | 33.8 ms |
| Classic satellite guide | Eco | 12 / 11.99 | 10.31% | 9.70% | 39.1 MB | 0 of 179 | 84.8 ms |
| CH 99 Customer Information | Eco | 12 / 11.99 | 3.52% | 2.56% | 38.9 MB | 0 of 178 | 85.0 ms |
| CH 97 Daily Briefing | Eco | 12 (80×30 PTY sample) | 6.16% (6 s run) | — | 39.9 MB peak | — | — |
| CH 98 Interactive Dashboard | Eco | 12 (80×30 PTY sample) | 7.33% (6 s run) | — | 39.9 MB peak | — | — |

The guide run includes the Right-arrow open action and full grid/preview rendering (max key→present latency 15.4 ms), with no dropped frames. The CH 99 run used `benchmark_profiles.run_profile('eco', '99', 15.0, cols=80, rows=30)` (real PTY, 15 s, one run) and held 11.99 FPS with no dropped frames. The placeholder schedule is cached per half-hour and channel set. CH 18's refresh/cache checks add negligible steady-state work; network fetching runs off the animation thread.

## What's new in v2.1

### Performance profiles

| Profile | Target | Notes |
| --- | --- | --- |
| **Eco** (default) | 12 FPS | Preferred default for unattended MattFlix sessions and remote SSH terminals. |
| **Balanced** | 20 FPS | Middle setting. |
| **Smooth** | 30 FPS | Full animation rate. |

Use `--mode eco|balanced|smooth`, the `--eco` shorthand, or press uppercase `E` while MattFlix is running to cycle Eco → Balanced → Smooth → Eco. Lowercase `e` still triggers the existing Easter egg. Explicit `--fps N` (1–60) takes precedence over `--mode`/`--eco`; the HUD shows `CUSTOM N FPS` when overridden. The HUD always shows the active mode, and `--hud-diagnostics` adds measured FPS and estimated CPU percentage. Frame pacing uses a monotonic scheduler with `time.sleep` between frames (no busy-wait), skips bottom-right writes, and does not redraw unchanged cells. Scenes remain time-based, so switching FPS does not change animation speed. Fireplace and Mouse Maze cache static scenery layers.

Measured with `scripts/benchmark_profiles.py` on this Kali machine (real PTY at 120×40, `fireplace`, seed 5, 62 s per profile, `/proc` sampling and MattFlix's own stats JSON; one run, not a general guarantee):

| Profile | Target / actual FPS | External CPU (% one core) | Peak RSS | Dropped frames | Max frame gap | Max key→present latency |
| --- | --- | --- | --- | --- | --- | --- |
| Eco | 12 / 12.00 | 3.77% | 28.6 MB | 0 of 743 | 84.9 ms | 4.74 ms |
| Balanced | 20 / 19.99 | 5.98% | 24.9 MB | 0 of 1,238 | 52.0 ms | 5.33 ms |
| Smooth | 30 / 29.99 | 8.56% | 24.9 MB | 0 of 1,857 | 35.4 ms | 2.05 ms |

CPU values are the external process-life average; MattFlix's internal run-loop CPU was 3.64% / 5.87% / 8.47%. Two `h` keys were sent during each run to exercise input handling; all processes exited 0.

### Responsive viewport and physical display fix

All screens use the same `Viewport` bounds derived from the authoritative kernel TTY size (TIOCGWINSZ), with a curses resizeterm fallback. `MattFlix --diagnostics` prints the terminal type, actual rows/columns, kernel TTY dimensions, curses rows/columns, renderer viewport, `COLUMNS`/`LINES` overrides, Unicode/ASCII mode, current profile/target FPS, and whether the session is SSH or tmux. It never prints credentials or unrelated environment values. The diagnostic command works without a TTY; on a TTY it briefly probes curses and restores the terminal.

### VulnWatch terminal integration

VulnWatch stays on the Dell R510; MattFlix stays on Kali. The preferred integrated launcher is the Kali-owned controller:

```sh
cd /home/matt/CatFlix
scripts/vulnwatch-catflix
```

The controller starts **local MattFlix first** on Kali with `--no-logo --vulnwatch --resume-last --mode eco`. MattFlix restores the last watched channel from `~/.config/catflix/state.json` (override with `CATFLIX_STATE_FILE`), or opens the guide when no channel is saved. Startup does not connect to R510 and does not assume a remote tmux session exists. Last watched channel and guide selection are saved in the same state file.

CH 00 is a read-only broadcast during normal surfing and guide preview. Its feed refreshes in the background only while CH 00 is playing or previewed, using a non-interactive `ssh -T -o BatchMode=yes -o ConnectTimeout=4 <host> tmux capture-pane -p -t <session>` or an explicit status file/text. It never forwards keyboard or Spotlight input, never invents results and never creates a remote session. An R510 outage shows an honest `OFFLINE`, `STALE` or `NO LIVE DATA` state and never freezes MattFlix.

Interactive VulnWatch opens **only** when CH 00 is explicitly selected in the guide with Enter or Spotlight select. MattFlix returns status 43 to the controller, which grabs Spotlight and attaches to the existing remote session with `ssh -t <host> tmux attach-session -t <session>`. It never uses `new-session`. `Esc` and `q` in local MattFlix quit cleanly and exit the controller; they never reconnect to interactive VulnWatch.

While interactive SSH is shown, the controller exclusively grabs the Spotlight interfaces (Bluetooth `046d:b503` preferred, or USB `046d:c53e`) so button presses cannot reach VulnWatch administrative controls. A **double-press of Top** is intercepted locally: the controller sends `SIGTERM` to its local SSH client only, preserves the remote tmux session and monitoring, restores the terminal and reopens the local MattFlix guide with CH 00 highlighted. Single Top clicks and Middle/Bottom are consumed and dropped; they never reach R510. If Spotlight cannot be grabbed, the controller fails closed with exit status 2 before opening SSH. Quitting the reopened guide exits the controller. Selecting CH 00 again re-enters interactive mode, one SSH process at a time.

If the explicit interactive attach fails because R510 is unavailable, the controller prints the failure and opens local MattFlix once with an honest `R510 OFFLINE` guide status. Local entertainment still works without R510, and closing MattFlix exits the controller. SSH host-key verification is never disabled and no credentials are stored.

The remote tmux session name is configurable with `--tmux-session NAME` or `VULNWATCH_TMUX_SESSION=NAME` (default `vulnwatch-tui`, the owner-verified existing R510 session). The controller never creates or checks the session at startup. Passing `--tmux-session ''` keeps the explicit legacy direct `vulnwatch tui` fallback; that path has no safe tmux detach. `scripts/vulnwatch-catflix --diagnostics` prints SSH, tmux-session, MattFlix and Spotlight diagnostics without connecting.

To revert the integration safely: stop using `scripts/vulnwatch-catflix` and launch `MattFlix` or `bin/vulnwatch-tui` directly. No R510 service, firewall, SSH config, or host-key setting is modified by this repository. Remove `~/.config/catflix/state.json` if you want to clear saved guide/channel selection. To roll back code, check out the previous commit on the feature branch or the base branch; no production R510 changes were made. Full physical-console acceptance, deployment and rollback steps are in `V2.4-FINAL-ACCEPTANCE-DEPLOY-ROLLBACK.md`.

### Logitech Spotlight: USB receiver (`046d:c53e`) and Bluetooth (`046d:b503`)

Verified hardware identities on the Kali workstation:

| Transport | sysfs bus | Vendor | Product | Interfaces | Notes |
| --- | --- | --- | --- | --- | --- |
| USB receiver | `0003` | `046d` | `c53e` | keyboard-like buttons, mouse-like pointer | Original receiver; experienced repeated USB protocol errors (-71) and unexpected disconnects, including when connected directly to the computer. |
| Direct Bluetooth | `0005` | `046d` | `b503` | `SPOTLIGHT Keyboard`, `SPOTLIGHT Mouse` | Pairing and all three raw button press/release events verified with `evtest` by the user. |

Both transports use the same verified button mapping and existing playback/guide/controller actions:

| Spotlight button | Hardware event | During MattFlix playback | Inside the channel guide | While `scripts/vulnwatch-catflix` shows VulnWatch |
| --- | --- | --- | --- | --- |
| Middle | `EV_KEY`, `KEY_RIGHT` (106), MSC_SCAN `7004f` | Previous channel | Move selection up | Consumed and dropped (never forwarded) |
| Bottom | `EV_KEY`, `KEY_LEFT` (105), MSC_SCAN `70050` | Next channel | Move selection down | Consumed and dropped (never forwarded) |
| Top/Pointer, single click | `EV_KEY`, `BTN_LEFT` (272), MSC_SCAN `90001` | Open channel guide | Select highlighted channel | Open local MattFlix guide on Kali |
| Top/Pointer, double click | Two distinct `BTN_LEFT` press/release pairs | Pause/resume | Select highlighted channel | Open local MattFlix guide on Kali |

V2.4.1 reverses the earlier Middle/Bottom actions after owner physical acceptance: **Middle (`KEY_RIGHT`) navigates up and tunes to the previous channel; Bottom (`KEY_LEFT`) navigates down and tunes to the next channel.** This applies consistently in channel playback, the channel guide, the startup menu, and interactive dashboards such as CH 98 (task highlight up/down). Top keeps its contextual behavior (open guide / select / double-click pause) and QuickLaunch triple-click is unchanged. Physical keyboard arrow mappings are unchanged; circular channel wrap (including CH 00 and last -> first) is preserved.

- `spotlight.py` validates `/sys/class/input/event*/device/id/{bustype,vendor,product}`, device identity (`uniq` or shared sysfs device path) and capabilities before opening or grabbing anything. Supported pairs are USB `046d:c53e` on bus `0003` and Bluetooth `046d:b503` on bus `0005`; bus mismatches are rejected and never opened. Interfaces are never selected by fixed event numbers.
- **Bluetooth is preferred when both transports are available.** Only one transport is selected at a time (no USB + Bluetooth duplication). At most one interface per role is opened; the keyboard/mouse pair is matched by device identity where possible. The Bluetooth `SPOTLIGHT Keyboard` reports `EV_REL` and extra keys, so the buttons role requires `KEY_LEFT` + `KEY_RIGHT` without `BTN_LEFT`; the pointer role requires `BTN_LEFT` + `EV_REL` without `KEY_LEFT`/`KEY_RIGHT`. On the current Kali check the Bluetooth interfaces resolved dynamically to `/dev/input/event9` (`SPOTLIGHT Keyboard`) and `/dev/input/event10` (`SPOTLIGHT Mouse`).
- The separate Logitech receiver `046d:c534` and its paired keyboard/mouse interfaces (for example `046d:4023`/`046d:4091`), and unrelated keys/mice/Bluetooth devices (different vendor/product or unsupported capabilities), are never opened or grabbed. `046d:c534` remains recorded as excluded in diagnostics.
- A background `select()` reader is event-driven (sleeps until a key event, click deadline or rescan). It reads raw `input_event` records, ignores releases, key repeats, pointer movement and unrelated keys, and auto-recovers from USB/Bluetooth sleep, disconnect and reconnect. It also rediscovers the Spotlight after a full Bluetooth controller/adapter disconnect and reconnect, including new event numbers and a new device identity, without an application restart (covered by a regression test). MattFlix never resets or reloads system Bluetooth drivers; recovery uses normal device rediscovery only. It detects recreated device nodes even when the event number stays the same (sysfs device identity plus `stat`/`fstat` node metadata), disconnects stale descriptors, clears old buffers, and reopens/regrabs the new interfaces. Duplicate discovery entries and duplicate role ownership are prevented. It needs no root, never forwards Spotlight events, and releases grabs on exit or `Ctrl+C`.
- While MattFlix runs, the reader tries `EVIOCGRAB` on the selected interfaces so their keys are not also delivered to the terminal. A per-user ownership lock (`~/.cache/catflix-spotlight.lock`, override `CATFLIX_SPOTLIGHT_LOCK_FILE`) lets only one MattFlix/controller instance open the devices. A competing instance opens nothing, reports `owned_by_other` with the owner PID, and can take over after the owner exits. If a grab is refused by a legacy process that does not hold the lock, MattFlix still reads events and suppresses the matching duplicate terminal arrow for a short dedupe window; real keyboard Left/Right keep working normally. Automated tests, benchmarks and GIF recording subprocesses set `CATFLIX_DISABLE_SPOTLIGHT=1` and `CATFLIX_DISABLE_BATTERY=1`. SSH sessions also disable Spotlight and battery by default (`CATFLIX_SPOTLIGHT_ALLOW_SSH=1` is an explicit override); the controller has its own `--no-spotlight` option and uses the same SSH guard.
- Double-click detection is configurable with `--spotlight-double-click-ms` (50–2000 ms, default 350) or `CATFLIX_SPOTLIGHT_DOUBLE_CLICK_MS`. A single Top click is delayed until the double-click window closes, so the single-click guide action is not triggered before a double-click can be recognized. Use the same option on `scripts/vulnwatch-catflix` so its Top handoff uses the same window.
- **Long-press Middle/Bottom is not verified and is not claimed.** Key repeats (`value == 2`) are ignored; only distinct press/release clicks are handled. Do not expect long-press actions.
- **Permissions:** on this Kali account, `matt` has read/write ACL access to the current Bluetooth `/dev/input/event9` and `/dev/input/event10`; no system permissions, udev rules, Bluetooth pairing or systemd configuration were modified. Unprivileged `open()` succeeded for both interfaces and `EVIOCGRAB` succeeded and released on the keyboard interface; the pointer grab returned `EBUSY` during the check because an already-running MattFlix process owned it (not a permission error). If another account or fresh install lacks access, MattFlix reports `permission_denied` and the controller fails closed. Do not assume a successful `sudo evtest` proves unprivileged access; check `Diagnostics` as the normal user. Do not install a udev rule without approval. A proposed narrow rule (only if access is actually missing, and only after approval) is:

```udev
# /etc/udev/rules.d/70-catflix-spotlight.rules
# Only the 046d:c53e USB receiver and 046d:b503 Bluetooth Spotlight; never 046d:c534.
SUBSYSTEM=="input", KERNEL=="event*", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c53e", TAG+="uaccess"
SUBSYSTEM=="input", KERNEL=="event*", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="b503", TAG+="uaccess"
```

- Diagnostics: `MattFlix --diagnostics` and `scripts/vulnwatch-catflix --diagnostics` report available transports, selected transport (Bluetooth preferred / USB fallback), selection policy, selected roles and paths, bus/product/identity, capabilities, readability, writability, openability (read-only probe), connection state (`available`, `permission_denied`, `open_failed`, `no_devices`), and excluded/ignored devices. Neither command grabs devices or prints credentials. Runtime `SpotlightInput.diagnostics_lines()` reports `runtime_selected_transport`, `connection_state`, active devices/grabs, reconnect count, last disconnect and open/grab errors.
- In local same-terminal VulnWatch development mode (running the VulnWatch TUI directly on the same machine instead of through `scripts/vulnwatch-catflix`), Spotlight handling is not active; use the controller for the verified Spotlight handoff.

**Bluetooth Spotlight acceptance commands** (close any other MattFlix instance first; run on the physical console or the active terminal):

```sh
cd /home/matt/CatFlix
./catflix.py --diagnostics                  # check selected_transport=bluetooth, readable/openable=yes
scripts/vulnwatch-catflix --diagnostics     # check controller sees the same Spotlight selection
python3 -m unittest tests.test_spotlight tests.test_vulnwatch_controller -q
./catflix.py --no-logo --mode eco --channel fireplace   # test Top/Middle/Bottom/double-click; let it sleep/reconnect
```

Expected: Bluetooth is selected when present; USB is used when Bluetooth is absent; one button press produces one action; Middle = previous channel/up, Bottom = next channel/down, Top = guide/select, double-click = pause/resume; sleep/disconnect/reconnect recovers without restarting MattFlix, including after a Bluetooth adapter/controller failure (MattFlix only rediscovers devices; it never resets system Bluetooth drivers). Full physical acceptance steps are in `CHATGPT-HANDOFF-LATEST.md`.

## Spotlight battery notifications (BlueZ D-Bus)

MattFlix reads the Bluetooth Spotlight battery from BlueZ through read-only D-Bus calls (`busctl --system` one-shot snapshot plus `gdbus monitor --system --dest org.bluez` event stream). There is no periodic polling loop. `org.bluez.Battery1.Percentage` and `Source` and `org.bluez.Device1.Connected` are read from the connected Spotlight; the current hardware exposes `Percentage = 100` and `Source = "GATT Battery Service"`, but does **not** expose `Charging` or `Status`. Charging is therefore reported as `unknown (not exposed by BlueZ Battery1)`. MattFlix never infers charging from a rising percentage; it shows charging only when hardware/OS explicitly exposes `org.bluez.Battery1.Charging = true` or a charging `Status` string.

### Notifications and guide indicator

- Compact upper-right Roku-style cards appear over the current screen and dismiss automatically after **5 seconds**. The queue shows one card at a time (active plus up to 3 pending, de-duplicated).
- Events: connection (`Connected - 100%`), disconnection, battery percentage change, low battery (`<= 20%`), critical battery (`<= 10%`), and verified charging only from an explicit property. Thresholds fire once per crossing and reset after the battery rises; duplicate snapshots and transient D-Bus failures produce no repeated or fake events.
- The guide header shows `BAT [####] 100%` (ASCII) or `BAT ▰▰▰▰ 100%` (Unicode), `CHG ...` only for verified charging, `BAT OFF` when disconnected, and `BAT --` when unavailable. Low/critical use warning colours. The full indicator fits at 80×30 before the guide clock; narrower layouts use a compact form.
- `--ascii` and ASCII frames use `[####]` bars and ASCII card borders for the physical Linux console. Battery drawing is an overlay: it does not clear playback or guide state, and the background monitor thread never blocks animation or input. Cat Mode skips battery monitoring and suppresses notifications. Eco mode, Spotlight remote controls, QuickLaunch and existing guide/news behaviour are preserved.
- `--no-spotlight` (or `CATFLIX_DISABLE_SPOTLIGHT=1`) disables battery monitoring along with Spotlight input. Missing/unavailable battery data is handled gracefully: the guide shows `BAT --`, no notification is fabricated, and diagnostics shows the reason.

### Diagnostics and live read-only verification

`./catflix.py --diagnostics` adds a read-only `Spotlight battery (BlueZ D-Bus)` section: enabled state, `org.bluez.Battery1` interface, event monitor/`busctl` availability, `battery_available`, percentage, connected state, charging and its source, `Source`, `device_path`, `address`, and `error` if any. `BatteryMonitor.diagnostics_lines()` also reports runtime monitor state, refreshes, restarts, events, last event, percentage/connection/charging and device path. Diagnostics never write Bluetooth properties, change pairing, or alter system/R510 services.

Live read-only check on 2026-12-24: `/org/bluez/hci0/dev_F1_37_2F_5C_39_D2` (`F1:37:2F:5C:39:D2`), `Connected = true`, `org.bluez.Battery1.Percentage = 100`, `Source = "GATT Battery Service"`; `charging` is `unknown (not exposed by BlueZ Battery1)`. A stale bonded `dev_F1_37_2F_5C_39_D0` is disconnected and has no `Battery1`; MattFlix selects the connected Spotlight and accepts BlueZ device property signals globally so a reconnect under another object path is not missed. Live diagnostics output was verified unprivileged; no Bluetooth settings, pairing, R510 services or controller files were changed.

### Battery checks and physical acceptance

`tests/test_battery.py` (24 tests) covers BlueZ property parsing and read-only calls, stale Spotlight object selection/fallback, optional explicit charging only, state-machine dedupe/transitions/low/critical/reconnect/unavailable, event-monitor signal parsing and refresh count, monitor start/stop/missing-command/unavailable handling, 5-second notification queue/dismissal, Cat Mode suppression, ASCII/Unicode cards and guide indicator layout at 80×30 and narrow sizes, app wiring, and diagnostics. The full suite is **202 tests**.

```sh
cd /home/matt/CatFlix
./catflix.py --diagnostics                         # check Spotlight battery section
python3 -m unittest tests.test_battery tests.test_v22 tests.test_quicklaunch tests.test_spotlight -q
./catflix.py --channel fireplace --no-logo --mode eco
./catflix.py --channel fireplace --no-logo --mode eco --open-guide
./catflix.py --ascii --channel fireplace --no-logo --mode eco --open-guide
```

Manual physical checks: at startup the upper-right `SPOTLIGHT Connected - ...%` card appears and auto-dismisses after 5 seconds; opening the guide shows the battery indicator in the header without clipping at 80×30; letting the Spotlight sleep/power off shows `Disconnected` and `BAT OFF`, and reconnecting shows a fresh connection event; existing remote controls still work and Eco remains 12 FPS; quitting with `q` restores the console. Current hardware does not expose charging and the battery was at 100%, so physical charging, low, critical and drain-to-low transitions still need hardware that reports those states; they are covered by automated tests. No system Bluetooth setting or production R510 service was modified.

## MattFlix QuickLaunch — Spotlight Top triple-click

QuickLaunch adds a lightweight, unprivileged launcher for the physical Kali console (`tty4`). At an idle zsh prompt, triple-clicking the Spotlight Top button within 1000 ms runs MattFlix in Eco mode directly in the active terminal; quitting MattFlix returns to the original shell and QuickLaunch resumes listening.

### Behaviour and safety

- Only the Spotlight pointer role's Top button (`EV_KEY BTN_LEFT`, 272) counts. Three presses within **1000 ms** launch; single clicks, double clicks, slow/incomplete gestures, pointer movement, releases, key repeats and duplicate press events (within 25 ms) do nothing.
- QuickLaunch uses the same dynamic discovery, bus/vendor/product/identity/capability validation, Bluetooth preference (`046d:b503`) and USB fallback (`046d:c53e`) as Spotlight input. It never opens unrelated keyboards/mice, the `046d:c534` receiver or the Spotlight keyboard/buttons role. Bluetooth sleep/disconnect/reconnect recovery is provided by `spotlight.py`.
- While MattFlix runs, the listener has already stopped and released its grab, so existing remote controls keep ownership and QuickLaunch never competes for input. It never starts a second MattFlix instance.
- The shell listener starts only while zsh is idle at the prompt. `preexec` stops it before **any** command, so it never interrupts active commands and never listens over VulnWatch, SSH, tmux or Freebuff. Target defaults to `/dev/tty4`; `TMUX`, `SSH_CONNECTION`, `SSH_TTY`, `FREEBUFF`, `CODEBUFF` and `STY` block it. The owner shell must be alive, have the target TTY as stdin, and be the terminal's foreground process group (checked through `/proc/<pid>/stat` `tpgid`).
- A per-user non-blocking `flock` lock prevents duplicate listeners. Existing MattFlix/VulnWatch processes block launch. The explicit state file is `~/.config/catflix/quicklaunch.enabled` (`CATFLIX_QUICKLAUNCH_STATE_FILE` overrides it for tests).
- `scripts/catflix-quicklaunch.zsh` integrates with the existing zsh via `precmd`, `preexec`, `zshexit` and a `zle -F` pipe handler. It launches `run.sh --eco` **directly in the foreground** (or `CATFLIX_QUICKLAUNCH_BIN` for tests); no keystrokes or commands are injected into the terminal. Before launch it captures the current ZLE buffer through a registered widget: if the user has typed a partial line, MattFlix is not started and the line is preserved. After MattFlix exits the listener restarts and the prompt redraws.
- No root, udev rules, systemd units, permissions, Bluetooth pairing, R510 services or shell startup files are modified by repository code. QuickLaunch is **disabled by default**; the production deployment later installed a backed-up, idempotent integration block in `~/.zshrc` for the physical tty4 console only, guarded against SSH, tmux, XRDP and X11/Wayland sessions.

### Enable, install and disable

```sh
cd /home/matt/CatFlix-release-v2.5
scripts/catflix-quicklaunch status
scripts/catflix-quicklaunch enable     # creates ~/.config/catflix/quicklaunch.enabled
scripts/catflix-quicklaunch disable    # removes state and stops any active listener
scripts/catflix-quicklaunch diagnostics --owner-pid $$ --tty "$TTY"
```

Installation requires your approval because it edits your shell startup file. Nothing in this repository edits it for you. Add this line to `~/.zshrc` (only after approval), then open a new `tty4` shell or source it in the existing one:

```sh
source /home/matt/CatFlix-release-v2.5/scripts/catflix-quicklaunch.zsh
```

Run `scripts/catflix-quicklaunch enable` once. If another MattFlix instance is running, exit it normally (`q`); do not kill unrelated processes. `status` and `diagnostics` run from tmux/SSH report `env_block` because those environments are intentionally blocked; run them on physical `tty4` for physical status. Any command typed at the integrated prompt stops the listener for the duration of that command (`preexec`); it restarts automatically when the prompt returns. To inspect a live listener, run diagnostics from another terminal with the tty4 shell PID and `--tty /dev/tty4` (use `env -u TMUX -u SSH_CONNECTION -u SSH_TTY` if you only want the diagnostic process's environment block out of the report).

Uninstall:

```sh
cd /home/matt/CatFlix-release-v2.5
scripts/catflix-quicklaunch disable
catflix-quicklaunch-unload    # in the integrated zsh; or close/reopen the tty4 shell
# Then remove the source line from ~/.zshrc after approval.
```

`catflix-quicklaunch-unload` removes the hooks and stops the listener in the current shell. `disable` removes the state file and stops any active listener; no system configuration is changed.

### Idle resource usage

Measured in an isolated private-PTY zsh prompt with a clean environment, running `scripts/catflix-quicklaunch listen` with real Spotlight discovery/`SpotlightInput` and sampling `/proc/<pid>/stat` for 10 s: **3 CPU ticks over 10 s (30 ms) = 0.30% of one core**, RSS start/end **18.3 MB / 18.3 MB**. The listener is event-driven (`select`); it wakes on input, an optional click deadline, device rescans (1 s) and a 1 s owner/tty liveness check. The existing tty4 MattFlix process owned the pointer grab during this measurement, so the grab was unavailable; this is a single-run harness measurement, not a physical grab-held measurement. Re-measure on physical tty4 after closing other MattFlix instances if needed.

### Physical acceptance commands and checks

Run on the physical Kali console at an idle `tty4` zsh prompt (close any running MattFlix normally with `q` first; never kill unrelated processes):

```sh
cd /home/matt/CatFlix-release-v2.5

# 1. Confirm branch/clean tree and that only one MattFlix will be used
python3 scripts/catflix-quicklaunch status
ps -eo pid,tty,args | grep -E 'MattFlix|catflix.py|vulnwatch-catflix' | grep -v grep || true

# 2. Enable QuickLaunch and source the integration temporarily in the existing
#    tty4 zsh. This does NOT edit ~/.zshrc and needs no startup-file approval:
scripts/catflix-quicklaunch enable
source /home/matt/CatFlix-release-v2.5/scripts/catflix-quicklaunch.zsh

# 3. Automated checks
python3 -m unittest tests.test_quicklaunch tests.test_spotlight -q
python3 -m unittest discover -s tests -q

# 4. Optional read-only inspection from another terminal with the tty4 shell PID:
# scripts/catflix-quicklaunch diagnostics --owner-pid <TTY4_SHELL_PID> --tty /dev/tty4 --no-spotlight
```

Manual physical checks:

1. **No launch on incomplete gestures:** single Top click, double Top click, and three deliberately slow clicks (total more than 1000 ms) must not launch MattFlix or type into the terminal.
2. **Triple-click launch:** three quick Top clicks within 1000 ms (previous physical tests were ~520 ms and ~632 ms) launch MattFlix in Eco mode in the same terminal. Press `q`; MattFlix exits, the original zsh prompt returns, and QuickLaunch resumes listening (a subsequent triple-click works again).
3. **Remote controls while running:** while MattFlix runs, Top/Middle/Bottom, guide navigation, and double-click pause/resume behave as before; there is no competing listener or second MattFlix instance.
4. **Busy command:** run `sleep 5` at the tty4 prompt; triple-click Top during `sleep` — nothing launches and `sleep` is not interrupted. After it finishes, triple-click launches normally.
5. **Blocked environments:** from SSH/tmux, `status`/`diagnostics` report `env_block` and no listener starts; no launch over VulnWatch, SSH, tmux or Freebuff.
6. **Duplicate instance:** with another MattFlix already running, triple-clicking at tty4 must not start a second instance (diagnostics lists the running instance).
7. **Bluetooth disconnect/sleep:** let the Spotlight sleep/disconnect and reconnect; a subsequent triple-click must still launch and existing buttons must keep working.

<p align="center">
  <img src="assets/gifs/catflix-trailer.gif" alt="MattFlix trailer: startup logo, live previews across the channel lineup with TV-static transitions, and the closing message Made for cats. Enjoyed by humans." width="860">
</p>

*Trailer: the real startup logo, live previews across the channel lineup (including CH 10–CH 17) with the actual transition wipes, and the closing card — “Made for cats. Enjoyed by humans.”*

## The channels

Every GIF below is a full-screen recording of the real running app at 120×36 characters, captured with `scripts/generate-previews.sh`. The gallery scales down those exact files; click any image to open the full-size recording. Nothing is cropped, redrawn, or simplified for the README.

<table>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/mouse-hunt.gif"><img src="assets/gifs/mouse-hunt.gif" alt="CH 01 Mouse Hunt — a miniature room with mouse holes, cheese, crates, animated mice, and twitching whiskers" width="100%"></a>
      <br><strong>CH 01 · Mouse Hunt</strong><br>
      A miniature room with mouse holes, cheese, crates, a snowy window, a portrait, books, a rug, and unpredictable chase sequences. Mice scurry, stop, twitch their whiskers, dash, and hide.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/fish-tank.gif"><img src="assets/gifs/fish-tank.gif" alt="CH 02 Fish Tank — sandy floor, rocks, coral, swaying seaweed, schools of fish, crabs, and rising bubbles" width="100%"></a>
      <br><strong>CH 02 · Fish Tank</strong><br>
      A complete underwater aquarium: sandy floor, rocks, branching, fan, and tube coral, swaying seaweed, coordinated schools of tiny fish, larger fish, a visiting crab, and rising bubbles.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/bird-watch.gif"><img src="assets/gifs/bird-watch.gif" alt="CH 03 Bird Watch — woodland trees, branches, clouds, flying birds, nests with baby birds, and falling feathers" width="100%"></a>
      <br><strong>CH 03 · Bird Watch</strong><br>
      A woodland watch: leafy trees, branches, drifting clouds, a warm sun, flying and perched birds, nests with bobbing baby birds, wildflowers, and falling feathers.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/bug-invasion.gif"><img src="assets/gifs/bug-invasion.gif" alt="CH 04 Bug Invasion — a garden with flowers, grass, spiderwebs, crawling insects, butterflies, and fireflies" width="100%"></a>
      <br><strong>CH 04 · Bug Invasion</strong><br>
      A miniature garden full of tall wildflowers, grass blades, leafy bushes, two spiderwebs, crawling spiders, beetles and ants, fluttering butterflies, darting flies, and glowing fireflies.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/space-cats.gif"><img src="assets/gifs/space-cats.gif" alt="CH 05 Space Cats — planets, Saturn-like rings, starfields, comets, spaceships, UFOs, and floating astronaut cats" width="100%"></a>
      <br><strong>CH 05 · Space Cats</strong><br>
      Outer space with a twinkling starfield, nebula dust, a Saturn-like ringed planet, a small pink planet, a curved horizon, space station, astronaut cats, rockets, comets, shooting stars, aliens, floating mice, and a UFO beaming one up.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/cozy-fireplace.gif"><img src="assets/gifs/cozy-fireplace.gif" alt="CH 06 Cozy Fireplace — a year-round cabin hearth with a stone-and-brick fireplace, wooden mantel, animated flames, stacked firewood, rug, sleeping cat, and a snowy window" width="100%"></a>
      <br><strong>CH 06 · Cozy Fireplace</strong><br>
      A year-round cozy cabin hearth: stone-and-brick fireplace, wooden mantel, animated orange/red/yellow flames, glowing embers, occasional sparks, flickering ambient light, stacked firewood, rug, sleeping cat with breathing/ear/tail motion, and a seasonal window (winter snow, spring rain and buds, summer evening, autumn leaves; optional Christmas theme).
    </td>
  </tr>
</table>

### New in v2.4: Fireplace 24/7 and Story Channels

These three channels use the same real-app recorder and golden TV overlay. Every GIF is a full-screen capture of the running app at 120×36.

<table>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/fireplace-247.gif"><img src="assets/gifs/fireplace-247.gif" alt="CH 19 Fireplace 24/7 — a full-screen burning fireplace with layered flames, large logs, glowing embers, ash, and rising sparks" width="100%"></a>
      <br><strong>CH 19 · Fireplace 24/7</strong><br>
      The whole terminal as a real burning fireplace: layered procedural flames, large burning logs, glowing charcoal and embers, ash, occasional rising sparks, slow non-repetitive turbulence, and red/orange/amber/yellow gradients. The brief tune-in brand fades away; no cats, furniture, windows, Christmas, borders or persistent captions.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/bible-stories.gif"><img src="assets/gifs/bible-stories.gif" alt="CH 25 Bible Stories TV — animated read-along scenes from The Birth of Jesus with KJV scripture and original narration" width="100%"></a>
      <br><strong>CH 25 · Bible Stories TV</strong><br>
      Animated graphic-novel read-along episodes: <em>The Birth of Jesus</em>, <em>David and Goliath</em> and <em>The Sermon on the Mount</em>. Exact King James Version quotations are labelled with book, chapter and verse; linking narration is clearly marked as original and not a direct quote.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/classics.gif"><img src="assets/gifs/classics.gif" alt="CH 26 The Classics — animated read-along scenes from Plato's Allegory of the Cave with public-domain quotations and original narration" width="100%"></a>
      <br><strong>CH 26 · The Classics</strong><br>
      Animated read-along episodes: <em>Plato's Allegory of the Cave</em>, <em>The Trial of Socrates</em>, <em>Plato's Sophist</em>, <em>Augustine's City of God</em> and <em>The Pilgrim's Progress</em>. Public-domain quotations name the work, translator/source and reference; dramatized narration is marked separately.
    </td>
    <td align="center" width="50%">
      <strong>Story engine features</strong><br><br>
      Layered animated backdrops, moving and gesturing characters, wipe/curtain/iris scene transitions, speaker-coloured bubbles and narration boxes, typewriter reveal, adjustable WPM, pause/replay/advance and per-episode guide schedules and animated previews.
    </td>
  </tr>
</table>

### New in v2.4: Ambient Collection

These fourteen relaxing channels use the shared deterministic ambient scene engine and the same real-app recorder. Every GIF is a full-screen capture of the running app at 120×36. Each scene uses layered ASCII environments, slow natural movement, atmospheric lighting, procedural weather and no persistent on-channel text.

<table>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/fireplace-247.gif"><img src="assets/gifs/fireplace-247.gif" alt="CH 19 Fireplace 24/7 — full-screen layered procedural hearth fire" width="100%"></a>
      <br><strong>CH 19 · Fireplace 24/7</strong><br>
      Full-screen burning fireplace: layered flames, logs, embers, ash and rising sparks with a brief fading tune-in brand.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/rainy-night.gif"><img src="assets/gifs/rainy-night.gif" alt="CH 20 Rainy Night — soft rain, wet city lights, puddles and a warm window" width="100%"></a>
      <br><strong>CH 20 · Rainy Night</strong><br>
      Soft rain on the roof, wet city reflections, puddles, drifting clouds and a warm glowing window in the dark.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/old-library.gif"><img src="assets/gifs/old-library.gif" alt="CH 21 The Old Library — tall bookshelves, rainy window, warm lamp and drifting dust" width="100%"></a>
      <br><strong>CH 21 · The Old Library</strong><br>
      Tall bookshelves, a rain-streaked window, a warm reading lamp, an open book and slow drifting dust motes.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/midnight-express.gif"><img src="assets/gifs/midnight-express.gif" alt="CH 22 Midnight Express — quiet night train with rain on the glass and passing town lights" width="100%"></a>
      <br><strong>CH 22 · Midnight Express</strong><br>
      A quiet night train carriage with rain on the glass, warm interior lamps and town lights passing outside.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/mountain-retreat.gif"><img src="assets/gifs/mountain-retreat.gif" alt="CH 23 Mountain Retreat — parallax ridges, pines, lake and cabin" width="100%"></a>
      <br><strong>CH 23 · Mountain Retreat</strong><br>
      Parallax mountain ridges, pine forest, a still lake, cabin light and a slowly turning sky.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/late-night-cafe.gif"><img src="assets/gifs/late-night-cafe.gif" alt="CH 24 Late Night Cafe — warm pendant lamps, rainy window, coffee and steam" width="100%"></a>
      <br><strong>CH 24 · Late Night Cafe</strong><br>
      A warm all-night cafe with pendant lamps, rainy window, a cup of coffee and slow rising steam.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/lighthouse.gif"><img src="assets/gifs/lighthouse.gif" alt="CH 27 Lighthouse — slow sweeping beam over rocks, stars and rippling sea" width="100%"></a>
      <br><strong>CH 27 · Lighthouse</strong><br>
      A lighthouse on the rocks with a slow sweeping beam, stars and rippling sea reflections.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/zen-garden.gif"><img src="assets/gifs/zen-garden.gif" alt="CH 28 Zen Garden — raked sand, bamboo, stone lantern, drifting leaves and koi" width="100%"></a>
      <br><strong>CH 28 · Zen Garden</strong><br>
      Raked sand, bamboo, a stone lantern, drifting leaves and koi moving in a quiet pond.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/northern-lights.gif"><img src="assets/gifs/northern-lights.gif" alt="CH 29 Northern Lights — slow aurora curtains above snowy pines and a frozen lake" width="100%"></a>
      <br><strong>CH 29 · Northern Lights</strong><br>
      Slow aurora curtains above snowy pines and a frozen reflecting lake under a clear starfield.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/orbital-observatory.gif"><img src="assets/gifs/orbital-observatory.gif" alt="CH 30 Orbital Observatory — observatory dome, drifting starfield, slow orbits and ringed planet" width="100%"></a>
      <br><strong>CH 30 · Orbital Observatory</strong><br>
      A quiet observatory dome under a drifting starfield, slow orbits and a ringed planet.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/back-to-2002.gif"><img src="assets/gifs/back-to-2002.gif" alt="CH 31 Back to 2002 — retro desk with glowing CRT, spinning CD, PC tower and city window" width="100%"></a>
      <br><strong>CH 31 · Back to 2002</strong><br>
      A warm retro bedroom desk with a glowing CRT, spinning CD, PC tower and city window.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/quiet-sanctuary.gif"><img src="assets/gifs/quiet-sanctuary.gif" alt="CH 32 Quiet Sanctuary — stone arches, stained-glass light, candles and still pews" width="100%"></a>
      <br><strong>CH 32 · Quiet Sanctuary</strong><br>
      Stone arches, stained-glass light beams, flickering candles and still rows of pews.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/ocean-sunset.gif"><img src="assets/gifs/ocean-sunset.gif" alt="CH 33 Ocean Sunset — slow sun arc over layered waves, glitter, clouds and a distant sail" width="100%"></a>
      <br><strong>CH 33 · Ocean Sunset</strong><br>
      A slow sun arc over layered ocean waves, sun glitter, drifting clouds and a distant sail.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/cozy-fireplace.gif"><img src="assets/gifs/cozy-fireplace.gif" alt="CH 06 Cozy Fireplace — year-round cabin hearth with sleeping cat and seasonal window" width="100%"></a>
      <br><strong>CH 06 · Cozy Fireplace</strong><br>
      The original year-round cabin hearth, now part of the Ambient category alongside the new collection.
    </td>
  </tr>
</table>

### New in v2.0: CH 10–CH 17

These eight channels use the same real-app recorder and golden TV overlay. Every GIF is a full-screen capture of the running app at 120×36.

<table>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/rainforest.gif"><img src="assets/gifs/rainforest.gif" alt="CH 10 Rainforest — layered jungle, parrots, butterflies, frogs, rain, and a waterfall" width="100%"></a>
      <br><strong>CH 10 · Rainforest</strong><br>
      Distant trees and vines, a flowing waterfall and splash pool, falling rain, flying parrots, fluttering butterflies, and frogs that hop between perches.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/deep-sea.gif"><img src="assets/gifs/deep-sea.gif" alt="CH 11 Deep Sea — bioluminescent jellyfish, squid, anglerfish, bubbles, and currents" width="100%"></a>
      <br><strong>CH 11 · Deep Sea</strong><br>
      Glowing jellyfish with trailing tentacles, jetting squid, an anglerfish with a bobbing lure, rising bubbles from vents, drifting currents, swaying kelp, and rocks.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/farm-life.gif"><img src="assets/gifs/farm-life.gif" alt="CH 12 Farm Life — barn, chickens, rabbits, butterflies, crops, and moving tractors" width="100%"></a>
      <br><strong>CH 12 · Farm Life</strong><br>
      A red barn, drifting clouds, fence, swaying crops, chickens that walk and peck, hopping rabbits, butterflies, and tractors driving across the field.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/mouse-maze.gif"><img src="assets/gifs/mouse-maze.gif" alt="CH 13 Mouse Maze — a procedural solvable maze with autonomous mice collecting cheese" width="100%"></a>
      <br><strong>CH 13 · Mouse Maze</strong><br>
      A new solvable maze generated with a randomized depth-first search. Autonomous mice use breadth-first search to collect cheese, and fresh layouts appear over time.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/haunted-house.gif"><img src="assets/gifs/haunted-house.gif" alt="CH 14 Haunted House — a haunted mansion, bats, friendly ghosts, spiders, fog, and moonlight" width="100%"></a>
      <br><strong>CH 14 · Haunted House</strong><br>
      A moonlit mansion with slowly glowing windows, flying bats, friendly drifting ghosts, dangling and crawling spiders, spiderwebs, crooked trees, gravestones, and fog.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/dinosaur-world.gif"><img src="assets/gifs/dinosaur-world.gif" alt="CH 15 Dinosaur World — prehistoric plants, walking dinosaurs, flying reptiles, and volcanoes" width="100%"></a>
      <br><strong>CH 15 · Dinosaur World</strong><br>
      Long-necked dinosaurs, stegosaurus, T-rex, triceratops and raptors walk past ferns and cycads while pterosaurs glide and volcanoes glow and erupt gently.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/duck-pond.gif"><img src="assets/gifs/duck-pond.gif" alt="CH 16 Duck Pond — ducks, ducklings, frogs, lily pads, dragonflies, fish, and ripples" width="100%"></a>
      <br><strong>CH 16 · Duck Pond</strong><br>
      Mallard ducks paddle with ducklings trailing behind, frogs hop between lily pads, dragonflies dart, fish swim below the surface, reeds sway, and ripples expand.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/catflix-arcade.gif"><img src="assets/gifs/catflix-arcade.gif" alt="CH 17 MattFlix Arcade — original retro arcade animation with moving sprites, collectibles, and effects" width="100%"></a>
      <br><strong>CH 17 · MattFlix Arcade</strong><br>
      An original retro arcade-inspired autonomous game: a pixel cat ship catches falling stars and gems, dodges bouncing hazards, and triggers colorful particle bursts.
    </td>
  </tr>
</table>

### Channel lineup

| Key | Channel | Name | Environment |
| --- | --- | --- | --- |
| `1` | CH 01 | **Mouse Hunt** | Miniature room: mouse holes, cheese, crates, window, portrait, shelf, rug, animated mice, twitching whiskers, chasing and hiding. |
| `2` | CH 02 | **Fish Tank** | Sandy floor, rocks, coral, swaying seaweed, fish schools, big fish, crabs, shells, and rising bubbles. |
| `3` | CH 03 | **Bird Watch** | Woodland trees, branches, clouds, sun, flying/perched birds, nests with baby birds, wildflowers, and falling feathers. |
| `4` | CH 04 | **Bug Invasion** | Garden with flowers, grass, bushes, spiderwebs, spiders, butterflies, ants, beetles, flies, and fireflies. |
| `5` | CH 05 | **Space Cats** | Planets, ringed planet, starfields, nebula, horizon, space station, astronaut cats, rockets, comets, shooting stars, aliens, and UFOs. |
| `6` | CH 06 | **Cozy Fireplace** | Year-round cabin hearth: stone-and-brick fireplace, wooden mantel, animated flames, embers, sparks, stacked firewood, rug, sleeping cat, seasonal window (winter/spring/summer/autumn), and optional Christmas theme selected manually with `T`. |
| `7` | CH 07 | **Laser Chase** *(bonus)* | A bright, glowing dot with smooth acceleration, random targets, pauses, and sharp turns in four colours. |
| `8` | CH 08 | **Winter Wonderland** *(bonus)* | Snowfall, pine trees with slow lights, birds, running mice, and a mouse in a Santa hat. |
| `9` | CH 09 | **Cat City** *(bonus)* | Miniature skyline, street lamps, cinema marquee, patrolling cats, chasing, napping, stretching, and comic encounters. |
| `10` | CH 10 | **Rainforest** | Layered jungle trees and vines, parrots, butterflies, frogs, rain, a waterfall, and a splash pool. |
| `11` | CH 11 | **Deep Sea** | Bioluminescent jellyfish, squid, anglerfish, bubbles, underwater currents, kelp, vents, and rocks. |
| `12` | CH 12 | **Farm Life** | Barn, chickens, rabbits, butterflies, swaying crops, clouds, fence, and moving tractors. |
| `13` | CH 13 | **Mouse Maze** | Procedurally generated solvable mazes, autonomous mice, cheese collection, and randomized layouts. |
| `14` | CH 14 | **Haunted House** | Haunted mansion, bats, friendly ghosts, spiders, spiderwebs, drifting fog, gravestones, pumpkins, and moonlight. |
| `15` | CH 15 | **Dinosaur World** | Prehistoric ferns and cycads, walking dinosaurs, flying reptiles, and animated volcanoes with lava and ash. |
| `16` | CH 16 | **Duck Pond** | Ducks with trailing ducklings, frogs, lily pads, dragonflies, fish, reeds, and expanding water ripples. |
| `17` | CH 17 | **MattFlix Arcade** | Original retro arcade-inspired autonomous action with moving sprites, collectibles, and colorful effects. |
| `18` | CH 18 | **MattFlix News Network** | Real headlines from verified public feeds read by fictional cat anchors Walter Catkite and Katie Purric, with desk, world map, ON AIR, ticker, lower thirds, and speech bubbles. |
| `19` | CH 19 | **Fireplace 24/7** | Full-screen physical-fireplace look: layered procedural flames, large logs, glowing charcoal, embers, ash and sparks; brief tune-in brand fades; no cats, furniture, windows or persistent captions. |
| `25` | CH 25 | **Bible Stories TV** | Animated read-along episodes <em>The Birth of Jesus</em>, <em>David and Goliath</em> and <em>The Sermon on the Mount</em>; KJV quotations labelled with references and original narration marked separately. |
| `26` | CH 26 | **The Classics** | Animated read-along episodes <em>Plato's Allegory of the Cave</em>, <em>The Trial of Socrates</em>, <em>Plato's Sophist</em>, <em>Augustine's City of God</em> and <em>The Pilgrim's Progress</em>; public-domain quotations with references. |
| `20` | CH 20 | **Rainy Night** | Soft roof rain, wet city lights, puddles, clouds and a warm window in the dark. Ambient category. |
| `21` | CH 21 | **The Old Library** | Tall bookshelves, rain-streaked window, warm reading lamp, open book and drifting dust motes. Ambient category. |
| `22` | CH 22 | **Midnight Express** | Quiet night train carriage with rain on the glass, warm lamps and passing town lights. Ambient category. |
| `23` | CH 23 | **Mountain Retreat** | Parallax mountain ridges, pines, still lake, cabin light and a slowly turning sky. Ambient category. |
| `24` | CH 24 | **Late Night Cafe** | Warm pendant lamps, rainy window, coffee cup and slow rising steam. Ambient category. |
| `27` | CH 27 | **Lighthouse** | Lighthouse on the rocks with a slow sweeping beam, stars and rippling sea reflections. Ambient category. |
| `28` | CH 28 | **Zen Garden** | Raked sand, bamboo, stone lantern, drifting leaves and koi in a quiet pond. Ambient category. |
| `29` | CH 29 | **Northern Lights** | Slow aurora curtains above snowy pines and a frozen reflecting lake. Ambient category. |
| `30` | CH 30 | **Orbital Observatory** | Quiet observatory dome under a drifting starfield, slow orbits and a ringed planet. Ambient category. |
| `31` | CH 31 | **Back to 2002** | Retro bedroom desk with glowing CRT, spinning CD, PC tower and city window. Ambient category. |
| `32` | CH 32 | **Quiet Sanctuary** | Stone arches, stained-glass light beams, flickering candles and still rows of pews. Ambient category. |
| `33` | CH 33 | **Ocean Sunset** | Slow sun arc over layered waves, sun glitter, clouds and a distant sail. Ambient category. |
| `98` | CH 98 | **Daily Tasks** | Mr. Whiskers presents today's task list from Lyra (private `catflix-tasks` repo). Check items off with the remote; state syncs back. Never in shuffle. |
| `99` | CH 99 | **Customer Information Network** | Looping offline five-minute help channel: Mr. Whiskers, animated Spotlight remote, classic guide, modes, battery, QuickLaunch, troubleshooting, promos and planned-feature roadmap. Excluded from automatic shuffle by default. |
| `S` (not numbered) | — | **MattFlix Shuffle** | A new random scene every 30–90 seconds from CH 01–CH 18 (CH 18 optional with `--no-news-in-shuffle`; CH 99 excluded by default, opt in with `--ci-in-shuffle`). Shuffle never occupies a channel number. |
| — | CH 00 | **VulnWatch** *(reserved)* | Reserved for the actual remote VulnWatch dashboard. Never assigned to shuffle and never included in automatic shuffle. Shown in the guide only with `--vulnwatch`. |

The six original channels, the eight v2.0 channels, CH 18, the 14-channel Ambient Collection (CH 06, CH 19–CH 24, CH 27–CH 33), CH 25, CH 26 and CH 99 make up the lineup. The three bonus scenes remain available on keys `7`–`9` and in automatic shuffle. CH 19, CH 25, CH 26, the Ambient Collection channels and CH 99 are excluded from automatic shuffle. CLI aliases include `19`/`fireplace247`/`24/7`/`flame`, `25`/`ch25`/`bible`/`bible stories`/`scripture`, `26`/`ch26`/`classics`/`the classics`/`plato`, `20`/`rainy`/`rainy night`, `21`/`library`/`old library`, `22`/`midnight`/`train`, `23`/`mountain`, `24`/`cafe`, `27`/`lighthouse`, `28`/`zen`, `29`/`aurora`/`northern lights`, `30`/`orbit`/`observatory`, `31`/`2002`/`back to 2002`, `32`/`sanctuary`, `33`/`sunset`, `fish`, `fish tank`, `aquarium`, `bird`, `bug`, `space`, `space cats`, `fire`, `xmas`, `christmas`, `snow`, `cats`, `rainforest`/`rain`/`jungle`, `deepsea`/`deep sea`/`ocean`, `farm`/`farm life`, `maze`/`mouse maze`, `haunted`/`haunted house`, `dinosaur`/`dino`, `duckpond`/`duck pond`/`pond`, `arcade`/`game`, `news`/`catflix news`/`cfnn`, `99`/`ch99`/`customerinfo`/`customer info`/`info`/`ci`/`cin`, and `shuffle` for shuffle. `--channel 0` is rejected because CH 00 is reserved.

### Golden television interface

Every channel draws the same television chrome over the scene:

- **Upper-left:** golden `▶ MATTFLIX` branding.
- **Upper-right:** channel number and title, for example `CH 01 · Mouse Hunt` or `CH 06 · Cozy Fireplace`.
- **Lower-left:** live status, for example `● LIVE · Space Cats`, `● LIVE · Cozy Fireplace` or `● LIVE · Bible Stories TV`.
- **Lower-right:** mode indicator — `PURR MODE ENABLED`, `ZEN MODE ENABLED`, `TWEET MODE ENABLED`, `BUZZ MODE ENABLED`, `COSMIC MODE ENABLED`, `COZY MODE ENABLED`, and so on.
- **Between them:** compact speed/time/laser telemetry when space allows, plus a control hint. Narrow terminals drop the extra details cleanly instead of wrapping.

`H` hides the overlay for a pure full-screen view, and Cat Mode never shows text at all.

## Install

### Linux

Requirements: Python 3.9+ with the standard `curses` module and a 256-colour terminal. No pip packages are needed to run MattFlix.

```sh
git clone https://github.com/Mattjhagen/CatFlix.git
cd MattFlix
chmod +x catflix.py run.sh
mkdir -p ~/.local/bin
ln -sfn "$PWD/catflix.py" ~/.local/bin/MattFlix
```

Make sure `~/.local/bin` is on your `PATH`, then run `MattFlix` from any folder. If your Python lives somewhere unusual, put `PYTHON=/path/to/python3` in the environment when using `run.sh`.

### macOS

Requirements: Python 3.9+ (from python.org or Homebrew) and Terminal/iTerm2 with a dark profile. The standard-library `curses` module is included with Python; no pip packages are required.

```sh
git clone https://github.com/Mattjhagen/CatFlix.git
cd MattFlix
chmod +x catflix.py run.sh
mkdir -p ~/.local/bin
ln -sfn "$PWD/catflix.py" ~/.local/bin/MattFlix
export PATH="$HOME/.local/bin:$PATH"
```

If `TERM` is unusual, start it explicitly with `TERM=xterm-256color MattFlix`.

## Quick start

```sh
./run.sh                                  # animated logo, then the retro TV channel menu
python3 catflix.py                        # same, using Python directly
MattFlix                                   # global command from the symlink above

python3 catflix.py --channel mice         # CH 01 · Mouse Hunt
python3 catflix.py --channel fish         # CH 02 · Fish Tank
python3 catflix.py --channel birds        # CH 03 · Bird Watch
python3 catflix.py --channel bugs         # CH 04 · Bug Invasion
python3 catflix.py --channel space        # CH 05 · Space Cats
python3 catflix.py --channel fireplace    # CH 06 · Cozy Fireplace
python3 catflix.py --channel 19           # CH 19 · Fireplace 24/7
python3 catflix.py --channel fireplace247 # CH 19 · Fireplace 24/7
python3 catflix.py --channel bible        # CH 25 · Bible Stories TV
python3 catflix.py --channel classics     # CH 26 · The Classics
python3 catflix.py --channel rainy_night  # CH 20 · Rainy Night
python3 catflix.py --channel 33           # CH 33 · Ocean Sunset
python3 catflix.py --channel rainy_night --ambient-mode --ambient-rotate 15  # Ambient Mode, rotate every 15 min
python3 catflix.py --ambient-mode --ambient-rotate never                      # Ambient Mode, no auto-rotation
python3 catflix.py --channel 10           # CH 10 · Rainforest
python3 catflix.py --channel rainforest   # CH 10 · Rainforest
python3 catflix.py --channel deepsea      # CH 11 · Deep Sea
python3 catflix.py --channel farm         # CH 12 · Farm Life
python3 catflix.py --channel maze         # CH 13 · Mouse Maze
python3 catflix.py --channel haunted      # CH 14 · Haunted House
python3 catflix.py --channel dinosaur     # CH 15 · Dinosaur World
python3 catflix.py --channel duckpond     # CH 16 · Duck Pond
python3 catflix.py --channel arcade       # CH 17 · MattFlix Arcade
python3 catflix.py --channel news         # CH 18 · MattFlix News Network
python3 catflix.py --channel 18           # CH 18 · MattFlix News Network
python3 catflix.py --channel news --news-offline   # cache only (no network)
python3 catflix.py --channel 97           # CH 97 · Daily Briefing Broadcast
python3 catflix.py --channel dailybrief   # CH 97 · Daily Briefing Broadcast
python3 catflix.py --channel 98           # CH 98 · Interactive Daily Dashboard
python3 catflix.py --channel tasks        # CH 98 · Interactive Daily Dashboard (or --channel 98)
python3 catflix.py --channel 99           # CH 99 · Customer Information Network
python3 catflix.py --channel 99 --ci-in-shuffle   # opt CH 99 into automatic shuffle
python3 catflix.py --channel shuffle      # automatic channel surfing (S)
python3 catflix.py --cat-mode             # unattended, text-free, 15 minutes by default
python3 catflix.py --cat-mode --duration 30
python3 catflix.py --cat-mode --duration 0   # continuous Cat Mode
python3 catflix.py --ascii                # ASCII-only graphics
python3 catflix.py --no-logo --channel space
python3 catflix.py --channel 38                  # CH 38 · MattFlix Cinema
CATFLIX_CINEMA_TEST_SOURCE=1 python3 catflix.py --channel 38   # synthetic cinema, no R510
python3 catflix.py --list-channels
```

`--duration` is in minutes. `0` means continuous. Without `--duration`, normal mode runs until you quit, while Cat Mode defaults to 15 minutes. If `--cat-mode` is combined with a channel, that channel starts first and the show still rotates from there.

## Keyboard controls

| Key | Action |
| --- | --- |
| `0`–`9` | Direct numeric channel entry for CH 00–CH 999, using the number row or the numeric keypad (Num Lock on or off). Consecutive digits collect in an upper-right Midnight overlay showing the channel name or `Channel unavailable`. Tune after the configurable 1.2-second timeout (`CATFLIX_CHANNEL_ENTRY_TIMEOUT`, `MATTFLIX_*` wins) or press Enter immediately. Backspace removes the last digit; Escape cancels. Leading zeros are preserved (`00`, `01`, `038`). CH 00 is read-only during surfing; interactive VulnWatch requires explicit guide selection. |
| `Z` | Last Channel: toggle between the two most recently watched channels. |
| `Enter` | Confirm numeric entry; in the guide, watch the selected channel. |
| `↑` / `↓` | Previous / next channel during playback (guide order, wraps). On CH 98 they move the task highlight instead. |
| `←` / `→` | Open the channel guide; inside the guide, move the selected half-hour program column |
| `S` | Toggle shuffle mode on or off. Turning it off returns to the last single channel. |
| `Space` | Pause or resume |
| `+` / `-` | Increase or decrease animation speed (0.25×–4.0×) |
| `B` | Spawn 4 extra bugs |
| `M` | Release 5 extra mice |
| `F` | Spawn 4 extra fish |
| `L` | Toggle the animated laser dot (in Laser Chase it toggles the main dot) |
| `C` | Cycle laser colour: blue → yellow → white → red |
| `H` | Hide or show the television overlay (normal mode only; Cat Mode never shows text) |
| `E` | Cycle performance profiles: Eco (12 FPS) → Balanced (20 FPS) → Smooth (30 FPS) |
| `e` | Trigger an Easter egg now: Nyan Cat, UFO abduction, or rubber duck |
| `Q` / `Ctrl+C` | Quit gracefully; the terminal is restored |
| `Esc` | Close the guide (returns to the previously watched channel), or quit when no guide is open. With `--vulnwatch`, `Esc` during playback or in the startup guide returns to VulnWatch; with `--open-guide` (C handoff), `Esc` in the startup guide also returns to VulnWatch. |

**Classic satellite guide controls:** `↑`/`↓` or `j`/`k` select a channel row (the grid scrolls smoothly), `←`/`→` move the selected program cell across the current and upcoming half-hour columns, `PageUp`/`PageDown`/`Home`/`End` jump through the channel rows, digits jump the highlight (two-digit input supported, including `18` and `97`–`99`), `Enter` watches the selected channel, `Esc` closes the guide and returns to the previously watched channel, `S` toggles shuffle and closes the guide, `Space` pauses/resumes, `H` toggles the HUD, and `Q` quits. The upper-right panel follows the selected channel and half-hour program; the upper-left preview stays clipped; CH 00 is a safe informational preview only. Changing channels in playback shows the classic channel information banner.

**Logitech Spotlight (USB `046d:c53e` or Bluetooth `046d:b503`) controls:** Middle (`KEY_RIGHT`) = previous channel during playback and move selection up in the guide; Bottom (`KEY_LEFT`) = next channel during playback and move selection down in the guide; Top single click = open guide (in playback), select the highlighted channel (in the guide), or select at the startup menu; Top double-click = pause/resume in playback (select in the guide/startup menu). On CH 98, Middle/Bottom move the task highlight up/down. In the integrated VulnWatch display, Top opens the local MattFlix guide. Keyboard arrow mappings are unchanged: Left/Right still open the guide, and Up/Down still step channels (or move the CH 98 highlight). Spotlight events never become VulnWatch admin/patch commands. Long-press is unverified and unsupported.

**Retro TV menu:** `↑`/`↓` or `j`/`k` browse, `←`/`→` also move through the list, `1`–`9` tune directly, two-digit `10`–`18` and `97`–`99` tune directly with the short timeout, `S` selects shuffle, `Enter` watches the selected row, and `Q`/`Esc` quits. Spotlight Middle/Bottom browse up/down and Top selects the highlighted row with the same mapping as playback and the guide.

`B`, `M`, and `F` work on every channel. Native scenes add to their own world (for example `F` adds real fish in Fish Tank, `M` adds real mice in Mouse Hunt and Cozy Fireplace (Christmas theme), and `M` adds real mice for Cat City cats to chase); on other channels the visitors appear as an animated overlay. Counts are capped so key-mashing cannot run away with CPU or memory.

## CH 97 Daily Briefing, CH 98 Interactive Dashboard and CH 99 Customer Information

Three utility channels in the early-2000s satellite-TV style — deep blue,
golden headings, white text, scrolling ticker, and feline presenters. All are
in the guide and tune directly with `97` / `98` / `99`; CH 97 and CH 98 are
**never** part of automatic shuffle (which rotates CH 01–CH 18 by default).

**CH 99 · Customer Information** loops about five minutes of original help
segments: welcome, the three-button Logitech Spotlight remote (each button
highlights in turn), the program guide, channel changing, pause/shuffle/
speed modes, a read-only summary of today's tasks, troubleshooting, channel
previews, a MattFlix News segment, and a clearly-labelled coming-soon segment (Bluetooth pairing,
remote battery, and QuickLaunch triple-click are not available yet).

**News:** `tasks.json` may carry an optional `news` array (outages,
deadlines, anything Matty asked Lyra to watch). Headlines scroll in the
CH 98 ticker (high priority first), appear in a MATTFLIX NEWS panel under the
tasks when the screen allows (80x30 included), rotate through a Mr.
Whiskers lower-third when high priority, and get their own segment on
CH 99. Expired items hide automatically; absent `news` changes nothing.

**CH 97 · Daily Briefing** is a four-segment TV broadcast (priorities,
appointments, weather, headlines) with Mittens and Barometer Bea. **CH 98 ·
Interactive Daily Dashboard** shows the day's task list from Lyra plus UP NEXT,
travel, reminders, weather and news. `↑`/`↓` or `j`/`k` move the highlight,
`Enter`/`Space` checks an item off (paw stamp included), and `R` refreshes.
Leave with `←`/`→` (guide) or by typing another channel.

![CH 97 · Daily Briefing Broadcast](assets/gifs/daily-briefing.gif)

![CH 98 · Interactive Daily Dashboard](assets/gifs/daily-tasks.gif)

![CH 99 · Customer Information](assets/gifs/customer-info.gif)

The list lives in a **private** companion repository —
<https://github.com/Mattjhagen/catflix-tasks.git> — because this MattFlix repo
is public and tasks are personal. One-time setup on the MattFlix machine:

```sh
git clone git@github.com:Mattjhagen/catflix-tasks.git ~/.local/share/catflix-tasks
cp tasks.json.example ~/.local/share/catflix-tasks/tasks.json
cd ~/.local/share/catflix-tasks
git add tasks.json && git commit -m "Seed tasks" && git push
```

Use the SSH clone URL so MattFlix can push check-offs back. Lyra commits a
fresh `tasks.json` each morning (the Muse GitHub App needs access to the
`catflix-tasks` repository for that); CH 97/98 reload on open, on `R`, and in
the background, and push `tasks-state.json` after each check-off — all in the
background, all best-effort: offline, cached data still shows and check-offs
persist locally. Overrides: `CATFLIX_TASKS_REPO`, `CATFLIX_TASKS_FILE`,
`CATFLIX_WEATHER_FILE`, `CATFLIX_TASKS_NO_GIT=1`. Full schema and the Lyra
contract: [TASKS-CHANNEL-SPEC.md](TASKS-CHANNEL-SPEC.md).

## Cat Mode

`MattFlix --cat-mode` is the unattended mode for real cats:

- No logo, menu, status bar, hints, jokes, or speech captions. The whole terminal is animation.
- Rotates scenes automatically, even if you name a starting channel.
- Randomises creature behaviour and hides Cat City encounter text behind symbols only.
- Stays silent and uses the same low-CPU frame pacing as normal mode.
- Runs for **15 minutes by default**. Change it with `--duration MINUTES`; `--duration 0` runs continuously.
- `Q`, `Esc`, and `Ctrl+C` still quit gracefully. Other controls still work if you press them, but no text is shown. `H` is ignored.

## CH 06 · Cozy Fireplace (v2.4)

![MattFlix — Cozy Fireplace](assets/gifs/cozy-fireplace.gif)

Cozy Fireplace is now a year-round cabin hearth: a detailed stone-and-brick fireplace, wooden mantel, layered orange/red/yellow flames, glowing embers, occasional rising sparks, flickering ambient light and shadows, stacked firewood, a comfortable rug, and a sleeping cat with subtle breathing plus occasional ear and tail movement. The window shows peaceful outdoor scenery selected by season: winter snow, spring rain and budding trees, summer evening with an open window, or autumn leaves. The default scene has no Christmas decorations; press `T` (or set `CATFLIX_FIREPLACE_THEME=christmas`) at any time to switch to the optional original festive theme. Press `6` or run `python3 catflix.py --channel fireplace` to open it. No rapid flashing; ASCII and Eco modes are supported.

## CH 19 · Fireplace 24/7 (v2.4)

![MattFlix — Fireplace 24/7](assets/gifs/fireplace-247.gif)

Fireplace 24/7 is a separate channel that fills the whole 80×30 terminal viewport with the inside of a real burning fireplace: multiple independently animated flame layers, large detailed burning logs, glowing charcoal and embers, ash, occasional rising sparks, slow non-repetitive turbulence, and red/orange/amber/yellow gradients. There are no cats, furniture, windows, Christmas decorations, persistent borders or persistent channel captions. Its tune-in brand appears briefly and fades away. Press `19` or run `python3 catflix.py --channel fireplace247`, `24/7` or `flame`.

## CH 25 · Bible Stories TV and CH 26 · The Classics (v2.4)

Both story channels use the shared animated graphic-novel engine: layered ASCII environments, moving and gesturing characters, wipe/curtain/iris scene transitions, character-specific speech bubbles and narration boxes, typewriter dialogue, adjustable reading speed, pause/replay/advance controls, episode schedules and animated TV-guide previews. They run offline in Eco mode and fit 80×30 ASCII.

- **CH 25 Bible Stories TV** (`bible`, `25`, `scripture`): *The Birth of Jesus*, *David and Goliath* and *The Sermon on the Mount*. Scripture uses the public-domain King James Version with book/chapter/verse references and a `SCRIPTURE - KJV` label; linking narration is original and marked `ORIGINAL NARRATION - NOT A DIRECT QUOTE`.
- **CH 26 The Classics** (`classics`, `26`, `plato`): *Plato's Allegory of the Cave*, *The Trial of Socrates*, *Plato's Sophist*, *Augustine's City of God* and *The Pilgrim's Progress*. Quotations name the public-domain work, translator or edition, and reference; connecting narration and original dialogue are labelled separately.
- **Controls:** `Space` pause/resume, `N` or `Enter` next beat, `B` replay previous beat, `R` restart scene, `[` / `]` adjust reading speed (or `CATFLIX_STORY_WPM`), `Left`/`Right` opens the guide. Spotlight Middle/Bottom switch channels and wrap (Middle = previous, Bottom = next); Up/Down on the keyboard still switch channels with the same result.

## Ambient Collection and Ambient Mode (v2.4)

The Ambient Collection adds relaxing ambient television for humans while preserving every existing MattFlix feature. All fourteen ambient channels share a dedicated **Ambient** category in the guide and a deterministic scene engine (`ambient.py`) with rain and snow particles, water reflections and ripples, flickering lights, moving clouds and stars, parallax layers, slow sunrise/sunset arcs and seasonal variations. Scene drawing is seeded and time-based, so tests are deterministic and animation stays slow without rapid flashing.

- **Channels:** CH 06 Cozy Fireplace, CH 19 Fireplace 24/7, CH 20 Rainy Night, CH 21 The Old Library, CH 22 Midnight Express, CH 23 Mountain Retreat, CH 24 Late Night Cafe, CH 27 Lighthouse, CH 28 Zen Garden, CH 29 Northern Lights, CH 30 Orbital Observatory, CH 31 Back to 2002, CH 32 Quiet Sanctuary and CH 33 Ocean Sunset. New channels use available channel-number gaps without renumbering existing channels.
- **Guide:** `Left`/`Right` opens the full guide; `A` toggles the dedicated Ambient category and `M` starts Ambient Mode on the selected ambient channel (or the current/first ambient channel). The guide title and status show `AMBIENT GUIDE` and the active rotation interval. `Esc` closes the guide and clears the category filter.
- **Live Ambient Mode:** `A` toggles Ambient Mode. `I` cycles rotation: 15 minutes, 30 minutes, 60 minutes or never. Continuous playback is the default when rotation is set to never. Rotation moves circularly through enabled ambient channels, skips disabled channels, and pauses while the guide is open or playback is paused.
- **Branding:** tuning an ambient channel briefly shows the normal tuning indicator and banner; in Ambient Mode the HUD and branding hide automatically after about four seconds. Pressing `A` again turns Ambient Mode off and restores the normal interface. Guide access, remote/Spotlight navigation, quick channel digits, circular wrap, pause, Eco mode, ASCII mode and offline operation all remain available.
- **CLI:** `--ambient-mode`, `--ambient-rotate {15,30,60,never}`. Starting with `--ambient-mode` and a non-ambient channel tunes the first enabled ambient channel. All 14 ambient entries show animated guide previews.

### Mouse Hunt reference screenshot

![MattFlix — Mouse Hunt](assets/catflix-mouse-hunt.png)

*Original Mouse Hunt reference screenshot supplied by the project owner. The live channel has since been expanded with the room background shown in the GIF above.*

## Preview recordings (README GIFs)

All GIFs in `assets/gifs/` are recorded **directly from the real running application** — no separate simplified animations are used for documentation.

| Recording | Duration | Frames captured | File size |
| --- | --- | --- | --- |
| `mouse-hunt.gif` | 8.1 s | 135 | 0.57 MB |
| `fish-tank.gif` | 10.8 s | 180 | 1.27 MB |
| `bird-watch.gif` | 8.1 s | 135 | 0.72 MB |
| `bug-invasion.gif` | 8.1 s | 135 | 1.31 MB |
| `space-cats.gif` | 8.1 s | 135 | 0.92 MB |
| `cozy-fireplace.gif` (v2.4, CH 06) | 9.0 s | 135 | 0.53 MB |
| `fireplace-247.gif` (v2.4, CH 19) | 9.0 s | 135 | 2.37 MB |
| `bible-stories.gif` (v2.4, CH 25) | 11.0 s | 165 | 0.32 MB |
| `classics.gif` (v2.4, CH 26) | 11.0 s | 165 | 0.26 MB |
| `rainy-night.gif` (v2.4, CH 20) | 8.0 s | 120 | 0.59 MB |
| `old-library.gif` (v2.4, CH 21) | 8.0 s | 120 | 0.39 MB |
| `midnight-express.gif` (v2.4, CH 22) | 8.0 s | 120 | 0.48 MB |
| `mountain-retreat.gif` (v2.4, CH 23) | 8.0 s | 120 (119 optimized) | 0.28 MB |
| `late-night-cafe.gif` (v2.4, CH 24) | 8.0 s | 120 | 0.42 MB |
| `lighthouse.gif` (v2.4, CH 27) | 8.0 s | 120 | 0.25 MB |
| `zen-garden.gif` (v2.4, CH 28) | 8.0 s | 120 (110 optimized) | 0.18 MB |
| `northern-lights.gif` (v2.4, CH 29) | 8.0 s | 120 | 0.46 MB |
| `orbital-observatory.gif` (v2.4, CH 30) | 8.0 s | 120 (91 optimized) | 0.12 MB |
| `back-to-2002.gif` (v2.4, CH 31) | 8.0 s | 120 (68 optimized) | 0.09 MB |
| `quiet-sanctuary.gif` (v2.4, CH 32) | 8.0 s | 120 (90 optimized) | 0.12 MB |
| `ocean-sunset.gif` (v2.4, CH 33) | 8.0 s | 120 | 0.34 MB |
| `rainforest.gif` | 8.1 s | 135 | 2.82 MB |
| `deep-sea.gif` | 8.1 s | 135 | 1.47 MB |
| `farm-life.gif` | 8.1 s | 135 | 1.43 MB |
| `mouse-maze.gif` | 8.1 s | 135 | 0.27 MB |
| `haunted-house.gif` | 8.1 s | 135 | 1.14 MB |
| `dinosaur-world.gif` | 8.1 s | 135 | 1.52 MB |
| `duck-pond.gif` | 8.1 s | 135 | 1.07 MB |
| `catflix-arcade.gif` | 8.1 s | 135 | 0.63 MB |
| `retro-guide.gif` (classic satellite guide) | 9.0 s | 135 captured | 0.37 MB |
| `catflix-news.gif` (v2.2, live CH 18) | 10.0 s | 150 captured | 0.43 MB |
| `customer-info.gif` (v2.2, live CH 99) | 26.0 s | 390 captured (377 optimized) | 1.86 MB |
| `daily-briefing.gif` (CH 97, fictional sample) | 26.0 s | 390 captured (182 optimized) | 0.91 MB |
| `daily-tasks.gif` (CH 98, fictional sample) | 9.0 s | 135 captured (80 optimized) | 0.40 MB |
| `capitol-live.gif` (v2.5, CH 34, synthetic test source, 80×30) | 8.0 s | 80 | 1.85 MB |
| `earth-from-space.gif` (v2.5, CH 35, synthetic test source, 80×30) | 8.0 s | 80 | 1.86 MB |
| `wildlife-live.gif` (v2.5, CH 36, synthetic test source, 80×30) | 8.0 s | 80 | 1.86 MB |
| `cinema.gif` (v2.5, CH 38, synthetic movie, 120×36) | 5.0 s | 75 | 3.76 MB |
| `cinema-browser.gif` (v2.5, CH 38 on-demand browser, synthetic library, 120×36) | 6.0 s | 8 optimized | 0.14 MB |
| `omaha-live.gif` (v2.5, CH 37, synthetic test source, 80×30) | 8.0 s | 80 | 1.85 MB |
| `catflix-trailer.gif` | 14.5 s | startup logo + eleven live previews + closing card | 2.91 MB |

*The CH 97/98 GIFs use only fictional `tasks.json.example` and `weather.json.example` data with `CATFLIX_INSIGHTS_DISABLED=1`; no private data is recorded. The v2.2 guide, news and CH 99 GIFs are real live captures with optimized frames (the guide captures scrolling and half-hour selection changes plus the animated preview; the news broadcast and CH 99 loop keep moving). The v2.5 live GIFs are real app captures at 80×30 using only the local synthetic test source and synthetic test captions (`CATFLIX_LIVE_TEST_SOURCE=1`, `CATFLIX_LIVE_TEST_CAPTIONS=1`); no public stream is recorded.*

The recorder launches `catflix.py --channel N --no-logo --fps 30` in a tmux PTY at 120×36, captures the full rendered screen with `tmux capture-pane -p -e` at 15 FPS, renders every frame with Pillow using DejaVu Sans Mono, quantises to one shared palette, and writes a looping GIF with optimized delta frames. The complete screen — scenery, every moving object, and the golden TV overlay — is preserved. Fish Tank uses seed 139 so the crab enters during the 12-second window; Cozy Fireplace and Fireplace 24/7 use seed 14. The v2.4 story GIFs advance real beats with `n` key events during capture. The v2.2 recorder carries ANSI background colours across wrapped capture-pane lines and fills trailing cells so the dark-blue guide/news backgrounds reach the screen edges; recording specs can send `open_guide` (Right arrow), timed `key_events` for real guide navigation, and pass `news_offline` for deterministic captures.

### Regenerating the GIFs

```sh
scripts/generate-previews.sh                       # all recordings + trailer
scripts/generate-previews.sh --only fish-tank      # one channel by name, key, or number
scripts/generate-previews.sh --only mouse-hunt,space-cats,trailer
scripts/generate-previews.sh --only catflix-news,retro-guide
scripts/generate-previews.sh --only customer-info
scripts/generate-previews.sh --only capitol-live,earth-from-space,wildlife-live,omaha-live --cols 80 --rows 30 --fps 10 --duration 8
scripts/generate-previews.sh --only bird-watch --duration 3 --fps 10
```

Dependencies for the recorder only (MattFlix itself needs none of these):

- Python 3.9+ with Pillow: `python3 -m pip install --user Pillow`
- `tmux`
- DejaVu Sans Mono regular and bold (override paths with `CATFLIX_GIF_FONT` and `CATFLIX_GIF_FONT_BOLD`)

**VHS is not installed on this machine and nothing was installed system-wide.** The checked-in generator uses tmux + Pillow, which were already available. Recording definitions live in `scripts/recordings/channels.json`; details are in `scripts/recordings/README.md`. The recorder uses a private tmux socket (`-L catflix-gif-rec`) and never touches your own tmux sessions.

## Cat-friendly rendering

- Black background, high-contrast objects, and a palette built around blue, yellow, and white, with cyan, green, pink, orange, and red accents.
- Large multi-row sprites and detailed multi-line ASCII scenery, with layered backgrounds and foregrounds in every channel.
- Smooth **double-buffered** output: every scene draws into a `Frame` grid, then `CursesRenderer` writes the finished frame to curses' virtual screen and calls `doupdate()` once.
- Target **Eco 12 FPS** by default; Balanced 20 and Smooth 30 are one key away (`E`). `--fps` accepts 1–60 and overrides the profile. A monotonic `FramePacer` sleeps between frames to keep CPU use low and tracks dropped frames and maximum frame gap; there is no busy-wait.
- Adapts to the terminal size via one shared `Viewport` and on `KEY_RESIZE`/`SIGWINCH`. The kernel TTY size (TIOCGWINSZ) is authoritative, with a curses `resizeterm` fallback and `COLUMNS`/`LINES` ignored when the kernel reports a real size. Channels rebuild layouts, clamp moving objects, and never draw outside the visible frame; all sizes from 40×12 to 320×90 are covered by tests.
- Fireplace and Mouse Maze scale with the viewport instead of using small hard-coded caps; Mouse Maze fills most of large screens, and Fireplace's fireplace, window, tree, presents, stockings, cat, and flames stay inside the room and viewport.
- Slow, gentle light changes. There are no full-screen strobes or rapid flashes. Cozy Fireplace and Fireplace 24/7 are deliberately slow, relaxing channels.
- `--ascii` maps every non-ASCII glyph to a single ASCII character before drawing, for basic Linux consoles. Every channel works in ASCII mode too.

The v2.2 guide is designed for the physical Kali console at **80×30** (TERM=linux, 640×480 monitor signal with an 8×16 font) and also supports **40×12, 80×24, 120×40, 128×48, 160×50 and 240×67**. A terminal of at least **120×36** is recommended for the channel recordings; **100×30** and **80×24** work with a compact overlay, and smaller sizes still run.

For the best view, use a dark terminal profile with a black background (playback requests terminal black explicitly; only the classic guide paints blue):

```sh
TERM=xterm-256color MattFlix
```

## Command-line options

| Option | Meaning |
| --- | --- |
| `-c`, `--channel NAME` | Start at `mice`, `fish`/`aquarium`, `birds`, `bugs`, `space`, `fireplace`, `laser`, `winter`, `city`, `rainforest`, `deepsea`, `farm`, `maze`, `haunted`, `dinosaur`, `duckpond`, `arcade`, `news`/`catflix news`/`cfnn`, `97`/`dailybrief`/`daily briefing`/`briefing`, `98`/`tasks`/`dashboard`/`daily tasks`, `99`/`ch99`/`customerinfo`/`customer info`/`info`/`ci`/`cin`, or `shuffle` (also accepts numbers `1`–`18` and `97`–`99` and aliases such as `mouse`, `fish tank`, `bird`, `bug`, `space cats`, `fire`, `xmas`, `snow`, `cats`, `rain`, `jungle`, `deep sea`, `ocean`, `farm life`, `mouse maze`, `haunted house`, `dino`, `dinosaur world`, `duck pond`, `pond`, `game`) |
| `--news-in-shuffle` / `--no-news-in-shuffle` | Include (default) or exclude CH 18 from automatic shuffle (env `CATFLIX_NEWS_IN_SHUFFLE=1|0`). CH 00 is always excluded. |
| `CATFLIX_CHANNEL_ENTRY_TIMEOUT` / `MATTFLIX_CHANNEL_ENTRY_TIMEOUT` | Numeric channel entry timeout in seconds (default `1.2`, clamped 0.2–10). `MATTFLIX_*` takes precedence over the legacy `CATFLIX_*` name. |
| `--ci-in-shuffle` / `--no-ci-in-shuffle` | Include or exclude (default) CH 99 Customer Information Network from automatic shuffle and Cat Mode shuffle (env `CATFLIX_CI_IN_SHUFFLE=1|0`). CH 00 is always excluded. |
| `--news-offline` | Never fetch news; read the local cache only and show stale/offline labels as appropriate (env `CATFLIX_NEWS_OFFLINE=1`). |
| `--vulnwatch` | Integration mode: show CH 00 VulnWatch as a read-only broadcast channel; explicit guide Enter/Spotlight select on CH 00 requests interactive mode. MattFlix itself does not connect to R510; use `scripts/vulnwatch-catflix` for SSH. |
| `--vulnwatch-status TEXT` | Optional read-only status text for CH 00 (never invented; supplied by the controller or operator). |
| `--vulnwatch-status-file PATH` | Optional local JSON/text status file for CH 00. |
| `--vulnwatch-host HOST` | SSH host alias for read-only CH 00 capture (default `r510`). |
| `--vulnwatch-tmux-session NAME` | Existing remote tmux session for CH 00 capture; disabled when empty. |
| `--vulnwatch-guide-channel KEY` | Start the guide on this channel row (used after interactive detach). |
| `--vulnwatch-interactive-notice SECONDS` | Show a brief interactive-mode indicator in the guide. |
| `--cat-mode` | Unattended, text-free, auto-rotating mode |
| `--duration MINUTES` | Session length; `0` is continuous; Cat Mode default is `15` |
| `--mode eco|balanced|smooth` | Performance profile: Eco 12 FPS (default), Balanced 20 FPS, Smooth 30 FPS |
| `--eco` | Shorthand for `--mode eco` |
| `--fps N` | Explicit target FPS, 1–60; takes precedence over `--mode`/`--eco` |
| `--startup home|guide|last` | Startup screen when no channel is given (default `home`; env `CATFLIX_STARTUP`). Saved preference is changed in Home → Settings. |
| `--playback-mode mpv|vlc|chromium|ascii` | Preferred playback mode for movies, live TV and virtual channels (default `mpv` native fullscreen; env `CATFLIX_PLAYBACK_MODE`). Saved preference is changed in Home → Settings or the `P` chooser; native modes never fall back silently to ASCII video. |
| `--open-guide` | Start directly in the channel guide (used after interactive detach); skips the startup logo |
| `--resume-last` | Start on the last watched channel from the state file, or open the guide if none is saved |
| `--hud-diagnostics` | Show measured FPS and estimated CPU use in the HUD |
| `--diagnostics` | Print terminal/TTY/viewport/rendering/profile/Spotlight diagnostics and exit |
| `--no-spotlight` | Disable Logitech Spotlight input (USB `046d:c53e` or Bluetooth `046d:b503`; also `CATFLIX_DISABLE_SPOTLIGHT=1`) |
| `--spotlight-double-click-ms MS` | Top double-click window, 50–2000 ms (default 350; env `CATFLIX_SPOTLIGHT_DOUBLE_CLICK_MS`) |
| `--ascii` | ASCII-only glyphs |
| `--laser-color COLOR` | `blue`, `yellow`, `white`, or `red` (default `blue`) |
| `--no-logo` | Skip the startup logo |
| `--no-jokes` | Hide “Previously on MattFlix...” banners |
| `--seed N` | Seed the random generator for repeatable shows |
| `--list-channels` | Print the channel table and exit |
| `--version` | Print the version and exit |

## CH 00 and VulnWatch compatibility

MattFlix runs locally on Kali. VulnWatch runs remotely on the Dell R510 and is displayed on Kali through SSH. This repository keeps those concerns separate:

- **CH 00 has two modes.** During normal channel surfing it is a **read-only broadcast**: `CH 00` is the first guide row and participates in manual circular navigation (CH 99 wraps to CH 00), but is never in automatic shuffle. Pressing `0` or `--channel 0` tunes the read-only broadcast; it never forwards keyboard/remote input and never starts a duplicate interactive session. The screen shows real connection/freshness state (`R510 CONNECTED`, `STALE`, `OFFLINE`, `NO LIVE DATA`), strips terminal controls, and never invents monitoring results. R510 outages leave MattFlix responsive and show an honest offline banner.
- **Interactive VulnWatch** is selected explicitly from the TV guide with Enter or the Spotlight select button. MattFlix exits with `return_to_vulnwatch` and the controller launches/attaches to the existing interactive VulnWatch SSH session; a brief `VULNWATCH INTERACTIVE MODE` indicator is displayed. While SSH owns the terminal, the Kali controller intercepts a **double-press of Spotlight Top** locally and sends `SIGTERM` to its local SSH client only. It never sends Escape or Ctrl+C to R510 and never stops remote VulnWatch, monitoring or the persistent tmux session. MattFlix restores the terminal and opens the guide with CH 00 highlighted; the user can choose another channel or re-enter interactive mode repeatedly.
- **Read-only feed:** `scripts/vulnwatch-catflix` passes the existing tmux session name to MattFlix; `vulnwatch.py` runs a bounded background `ssh -T -o BatchMode=yes -o ConnectTimeout=4 <host> tmux capture-pane -p -t <session>` only while CH 00 is playing or previewed. `--vulnwatch-status TEXT` and `--vulnwatch-status-file PATH` (JSON/text) are also supported; with no feed configured, CH 00 says so instead of inventing data. There is no verified remote monitoring API in this repository; the capture reads only the existing tmux screen.
- **Controller and gesture rules:** one foreground interactive SSH child at a time, always `tmux attach-session` (never `new-session`), with fixed validated host/session/binary arguments and normal SSH host-key checking. Single Top clicks wait for the double-click window and are consumed/dropped, Middle/Bottom are dropped, no actions are sent to R510, and existing QuickLaunch triple-click (`quicklaunch.py`) and Bluetooth reconnect/dedupe are unchanged. Spotlight isolation still fails closed with status 2 if the devices cannot be grabbed.
- Environment overrides: `VULNWATCH_SSH_HOST` (default `r510`), `VULNWATCH_TMUX_SESSION` (default `vulnwatch-tui`, the owner-verified existing session), `VULNWATCH_SSH_BIN` (default `ssh`), `CATFLIX_SCRIPT`, `CATFLIX_STATE_FILE`, `CATFLIX_SPOTLIGHT_DOUBLE_CLICK_MS`. If the configured session does not exist, SSH exits and the controller opens local MattFlix in offline entertainment mode with an honest OFFLINE CH 00 status. `--tmux-session ''` keeps the legacy direct `vulnwatch tui` command (no safe tmux detach). No R510 source, services or tmux sessions were changed. `scripts/vulnwatch-catflix --diagnostics` prints SSH/MattFlix/Spotlight diagnostics without connecting.
- Standalone entertainment channels and CH 99 have no network or VulnWatch dependency and work offline. CH 18 optionally reads public RSS/Atom feeds only while active or previewed, and `--news-offline` disables all network access. R510 connection details and the final production deployment were not verified from this workspace (R510 SSH required an interactive Tailscale check); the controller and TUI handoff are covered by isolated tests.
- The nested v2 project at `/home/matt/CatFlix/MattFlix` contains prior VulnWatch integration work and the original Classic Mouse Hunt mode. It is preserved unchanged and is ignored by this repository's Git.
- Before production installation, `MattFlix` on `PATH` resolves to `~/.local/bin/MattFlix → /home/matt/CatFlix/catflix.py` (the old production checkout). The approved V2.4.1 install script creates a separate pinned checkout at `/home/matt/CatFlix-release` and installs both `catflix` and `MattFlix` into `~/.local/bin`; see [`V2.4.1-RELEASE-ACCEPTANCE.md`](V2.4.1-RELEASE-ACCEPTANCE.md). That installation is not performed automatically and requires owner approval after physical acceptance.

## Architecture

```text
MattFlix/
├── catflix.py                   CLI, startup logo, retro TV menu, full-screen v2.2 guide, TV overlay, controls, main loop
├── engine.py                    Frame buffer, curses/headless renderers, BaseChannel, extras, Easter eggs, shuffle controller
├── vulnwatch.py                 CH 00 background read-only capture/status feed, snapshots, sanitisation, interactive attach helper
├── news.py                      Optional async RSS/Atom fetch, sanitisation, dedupe, atomic cache, stale/offline snapshots
├── battery.py                   Read-only BlueZ D-Bus Spotlight battery backend, state machine, event monitor, indicator/diagnostics
├── schedule.py                  Extensible half-hour guide schedule, placeholder/actual programs, station IDs, provider API
├── briefing.py                  Shared verified appointments, travel, reminders and weather readers for CH 97/98
├── insights.py                  Local read-only private insights validator and local news ranking (fail-closed)
├── story.py                     Shared storytelling engine (StoryChannel, dialogue queue, speaker bubbles, narration, layered backdrops, transitions, movable actors, previews)
├── spotlight.py                 Logitech Spotlight USB 046d:c53e / Bluetooth 046d:b503 discovery, reconnect, grab/dedupe, diagnostics
├── sprites.py                   Sprite art, ASCII fallbacks, mirroring, drawing helpers
├── ambient.py                   Shared deterministic ambient scene engine, 12 new scene drawers, previews, AmbientChannel base
├── channels/
│   ├── __init__.py              Channel registry (CH 00 VulnWatch, CH 01–18, Ambient Collection CH 20–24/27–33, CH 97–99, non-numbered shuffle), SHUFFLE_KEYS, aliases, factory
│   ├── vulnwatch.py             CH 00 read-only VulnWatch broadcast channel
│   ├── ambient_collection.py    Ambient Collection factory and specs (CH 20–24, CH 27–33)
│   ├── rainy_night.py           CH 20 · Rainy Night (pilot)
│   ├── old_library.py           CH 21 · The Old Library (pilot)
│   ├── mice.py                  CH 01 · Mouse Hunt
│   ├── aquarium.py              CH 02 · Fish Tank
│   ├── birds.py                 CH 03 · Bird Watch
│   ├── bugs.py                  CH 04 · Bug Invasion
│   ├── space.py                 CH 05 · Space Cats
│   ├── fireplace.py             CH 06 · Cozy Fireplace (year-round themes)
│   ├── fireplace247.py          CH 19 · Fireplace 24/7
│   ├── bible_stories.py         CH 25 · Bible Stories TV (3 episodes, KJV quotations)
│   ├── classics.py              CH 26 · The Classics (5 episodes, public-domain quotations)
│   ├── laser.py                 CH 07 · Laser Chase (bonus)
│   ├── winter.py                CH 08 · Winter Wonderland (bonus)
│   ├── city.py                  CH 09 · Cat City (bonus)
│   ├── rainforest.py            CH 10 · Rainforest
│   ├── deepsea.py               CH 11 · Deep Sea
│   ├── farm.py                  CH 12 · Farm Life
│   ├── maze.py                  CH 13 · Mouse Maze
│   ├── haunted.py               CH 14 · Haunted House
│   ├── dinosaur.py              CH 15 · Dinosaur World
│   ├── duckpond.py              CH 16 · Duck Pond
│   ├── arcade.py                CH 17 · MattFlix Arcade
│   ├── news.py                  CH 18 · MattFlix News Network (anchors, desk, map, bubbles, ticker, lower third)
│   ├── dailybrief.py            CH 97 · Daily Briefing Broadcast (Mittens, Barometer Bea, four segments, speech bubbles)
│   ├── tasks.py                 CH 98 · Interactive Daily Dashboard and shared private task/state/weather helpers
│   └── customer_info.py         CH 99 · Customer Information Network (Mr. Whiskers, Spotlight remote, 10-chapter offline loop, preview)
├── assets/
│   ├── catflix-mouse-hunt.png
│   └── gifs/
│       ├── mouse-hunt.gif
│       ├── fish-tank.gif
│       ├── bird-watch.gif
│       ├── bug-invasion.gif
│       ├── space-cats.gif
│       ├── cozy-fireplace.gif
│       ├── fireplace-247.gif
│       ├── bible-stories.gif
│       ├── classics.gif
│       ├── rainforest.gif
│       ├── deep-sea.gif
│       ├── farm-life.gif
│       ├── mouse-maze.gif
│       ├── haunted-house.gif
│       ├── dinosaur-world.gif
│       ├── duck-pond.gif
│       ├── catflix-arcade.gif
│       ├── retro-guide.gif
│       ├── catflix-news.gif
│       ├── customer-info.gif
│       └── catflix-trailer.gif
│   └── v22/
│       ├── guide-80x30.png
│       ├── guide-120x40.png
│       ├── guide-news-80x30.png
│       ├── guide-ch99-80x30.png
│       ├── banner-80x30.png
│       ├── news-80x30.png
│       ├── news-120x40.png
│       └── customer-info-80x30.png
├── quicklaunch.py                Lightweight QuickLaunch listener, gesture, safety checks and diagnostics
├── scripts/
│   ├── vulnwatch-catflix        Kali-owned SSH/MattFlix controller with Spotlight Top handoff and diagnostics
│   ├── catflix-quicklaunch      QuickLaunch CLI (enable/disable/status/diagnostics/listen)
│   ├── catflix-quicklaunch.zsh  Optional zsh precmd/preexec/zle -F integration
│   ├── generate-previews.sh     Rebuild README GIFs from the real app
│   ├── record_gifs.py           tmux + ANSI + Pillow GIF recorder (ANSI background carry, guide/news flags)
│   ├── capture_v22_screens.py   Live PNG capture for the v2.2 guide/news/CH 99 at 80×30 and 120×40
│   ├── benchmark_profiles.py    PTY benchmark (--channel, --profile, --cols/--rows, --open-guide)
│   └── recordings/
│       ├── channels.json        Channel lineups, seeds, durations, terminal size, trailer segments
│       └── README.md            Recorder design, dependencies, usage
├── tests/
│   ├── test_engine.py
│   ├── test_channels.py
│   ├── test_cli.py
│   ├── test_v2.py               New channels, guide, two-digit input, CH 00, sizes, memory/CPU
│   ├── test_v21.py              Profiles, viewport/clipping, diagnostics, VulnWatch guide handoff
│   ├── test_v22.py              v2.2 guide, clipping, CH 18, RSS/Atom, malicious feeds, cache/stale/offline, workers, TERM=linux 80×30
│   ├── test_battery.py          BlueZ battery backend, explicit charging, state machine, event monitor, notifications, guide indicator, app/diagnostics
│   ├── test_guide_satellite.py  Classic satellite grid, half-hour schedule/provider, station IDs, time navigation, channel banner, 80×30/ASCII
│   ├── test_customer_info.py   CH 99 registry/aliases/guide, loop timing/content, Mr. Whiskers/remote rendering, sizes/ASCII, previews, offline, 9-9 input, shuffle rules
│   ├── test_spotlight.py        Spotlight USB/Bluetooth discovery, transport preference, reconnect, stale FDs, mappings, permissions, controller isolation
│   ├── test_quicklaunch.py      QuickLaunch gestures, PTY idle/foreground checks, handoff/reconnect, locks, CLI, zsh integration
│   └── test_vulnwatch_controller.py  SSH/controller handoff, offline and Ctrl+C behavior
├── README.md
├── MATTFLIX-HANDOFF-LATEST.md
├── CHATGPT-HANDOFF-LATEST.md    Current v2.2 handoff (branch, checkpoint, architecture, test/perf results, acceptance)
└── run.sh
```

Key design points:

- `Frame` stores one character and one style ID per cell. All drawing, including ASCII fallback, happens off-screen.
- `CursesRenderer` maps 19 named styles (including the v2.2 navy guide/news palette and selection bar) to bright curses colours when the terminal has 16 or more colours, and falls back to bold/dim attributes on basic terminals or monochrome terminals. It writes style runs with `addnstr`, `noutrefresh()`, and `doupdate()`.
- `BaseChannel` provides time, an `ExtraLayer` for `B`/`M`/`F` visitors, resize hooks, and update/draw hooks. Each channel overrides the hooks for its own scene. Space Cats and the other new scenes use layered draw passes (background, planets/scenery, foreground objects) and time-based sine motion for smooth movement.
- `ShowController` owns the current channel, manual switches, shuffle timing, transitions, the optional laser overlay, and Easter eggs. It never imports channels at module load time, so channels can import `engine` safely.
- `Viewport` is the single bounds helper for logo, menu, guide, HUD, and channels; `FramePacer` provides monotonic scheduling, sleep, dropped-frame accounting, and maximum frame-gap stats. `CursesRenderer.sync_size` treats kernel TIOCGWINSZ as authoritative and resets its cell caches on resize.
- `MattFlixApp` handles keys, arrow navigation, pause/speed, performance profile cycling, Cat Mode restrictions, toast messages, session duration, `FramePacer` scheduling, diagnostics counters, persisted guide/channel state, and terminal resizes. `--vulnwatch` mode makes CH 00 a read-only broadcast; only explicit guide Enter/Spotlight select on CH 00 returns the interactive request status (43). `Esc`/`q` quit cleanly. It also drains Spotlight actions from `spotlight.py` and suppresses duplicate terminal arrows when a grab is unavailable.
- `spotlight.py` uses only the Python standard library (`/sys` discovery, `fcntl.ioctl` grab, `select` reader thread, `struct` input_event parsing, `stat`/`fstat` node identity). It validates bus/vendor/product/identity/capabilities, prefers Bluetooth `046d:b503` over USB `046d:c53e`, uses one transport/role at a time, recovers from Bluetooth sleep/disconnect and recreated nodes (including same event number), and reports transport/connection state. It never runs as root, never opens `046d:c534` or unrelated devices, and never writes to evdev or VulnWatch stdin. Optional `roles`, `press_observer` and `emit_actions` hooks let QuickLaunch observe pointer Top presses without emitting duplicate actions.
- `quicklaunch.py` and `scripts/catflix-quicklaunch.zsh` keep launch logic in the user's shell: only the pointer role is grabbed while zsh is idle; the grab is released before `LAUNCH` is written to an internal pipe; the shell runs MattFlix directly in the foreground. The listener lock, state file, environment/TTY/foreground checks, existing-instance scan and monotonic triple-click gesture are all standard-library Python; no terminal command injection, privileged daemon or system change is used.
- `schedule.py` uses only the Python standard library. `half_hour_slots()` aligns the current column to the local half-hour boundary; `PlaceholderScheduleProvider`-style deterministic placeholders are labelled `actual=False`; the `ScheduleProvider.programs_for(items, slot_starts, now_ts)` interface accepts `Program` objects or dicts and marks only explicit `actual=True` entries as real scheduled programming. Missing/failing provider entries fall back to placeholders. `placeholder_program` results are cached, and the default half-hour grid is cached per channel set/column count.
- `channels/customer_info.py` keeps CH 99 data-driven: `SEGMENTS` is a tuple of `InstructionSegment` entries (12 s welcome, 48 s Spotlight, eight 30 s chapters = 300 s). `segment_at()` and `beat_at()` are pure time helpers; `CustomerInformationChannel` draws the full (80×30 or larger), compact (40×12/80×24) or tiny layout entirely with the navy/gold guide palette. `draw_info_preview()` clips the guide/menu preview to its inner viewport. The 3-button remote highlights the active button with `SELECT_BAR`, and `promo_channels()` reads the live registry. No network or AI code is imported.
- `draw_guide()` renders the classic satellite guide: navy `Frame`, gold selected program and channel cells (`SELECT_BAR`), half-hour columns from `_guide_grid_layout()`, channel number/station ID cells, selected-program title/description/duration/status lines, clipped preview, and responsive row height (one line at 80×30, two/three lines on larger terminals). `draw_channel_banner()` and `MattFlixApp._tune()` provide the four-second classic channel-change banner; the app preserves `Tuned to ...` toast state and Cat Mode text suppression.
- `battery.py` uses only the Python standard library and read-only BlueZ D-Bus tools (`busctl --system` + `gdbus monitor --system --dest org.bluez`). A background thread reads one initial snapshot, refreshes only on relevant BlueZ property/interface signals, and restarts the monitor with bounded exponential backoff (no polling loop). `BatteryStateMachine` emits deduplicated events; explicit charging requires `Charging = true` or a charging `Status`, never a percentage increase. The app drains events non-blockingly, overlays queued 5-second cards, and draws the guide indicator; Cat Mode skips the monitor and suppresses notifications.
- v2.2 `MattFlixApp` owns news activation: `NewsService.activate()` runs only when CH 18 is playing/pending or the guide preview selects CH 18, and `deactivate()`/`stop()` runs otherwise. `NewsChannel` only reads immutable snapshots, draws deterministic dialogue templates, and never performs blocking I/O inside update/draw. The guide renders previews into an inner `Frame` and clips every cell; CH 00 uses a static safe information preview.

## Tests and checks

Run the complete suite from the project root:

```sh
python3 -m unittest discover -v
```

The 233 tests cover:

- frame clipping, copying, boxes, fills, and strict ASCII-only output;
- shuffle intervals (30–90 s), no immediate repeats, random ordering, transition wipes, “Previously on MattFlix...” visibility rules, and shuffle exclusion of CH 00, CH 99 by default and the non-numbered shuffle mode;
- the nineteen numbered channels in order (CH 01–CH 18 plus CH 99), the eight v2.0 channels and CH 18/news and CH 99 aliases, and `0` rejected as a reserved channel number;
- every channel at sizes from 6×4 to 160×50, in Unicode and ASCII, including live resizes and spawning caps;
- channel-specific behaviour: mice hiding/twitching, birds landing/dropping feathers with trees and nests, fish/bubbles/plants/coral/schools/big fish/crab, all bug types plus garden flowers/fireflies, Space Cats starfields/planets/astronaut cats/UFO abduction, laser motion/pauses/colours, Cozy Fireplace flames/ornaments/embers/sparks/snow/ZZZ/floor mice/Santa mouse/sleigh in the optional Christmas theme, Fireplace 24/7 flames/logs/embers/sparks/brand fade, Santa mouse in winter, and every Cat City state and encounter;
- new channel behaviour: rainforest rain/parrots/butterflies/hopping frogs/waterfall, deep-sea jellyfish/squid/anglerfish lure/bubbles/currents, farm tractors/pecking chickens/hopping rabbits, procedural solvable mazes with autonomous cheese collection and regeneration, haunted bats/ghosts/dangling spiders/fog/slow window glow, walking dinosaurs/pterosaurs/erupting volcanoes/rising ash, ducks with trailing ducklings/frogs/dragonflies/fish/expanding ripples, and arcade collectibles/hero movement/particles/score;
- the scrollable guide at 40×12, 80×24, 120×40 and 160×50, animated previews, scrolling at least 99 future channels, CH 00 hidden standalone and shown with `--vulnwatch`, and ASCII fallback;
- navigation controls: Up/Down live channel switching, Left/Right opening the guide, guide selection, Enter watching, Escape returning to the previous channel, Space pause, H HUD, S toggling shuffle on/off, and two-digit input with a short timeout;
- CLI parsing, aliases (including two-digit channels and new names), invalid values (including `0`), durations, channel list, and non-TTY refusal;
- real pseudo-terminal runs of the CLI: key controls and quit, Ctrl+C terminal restoration, Cat Mode automatic exit without UI text, the default logo → TV menu → channel → Esc flow, ASCII mode, two-digit channel tuning, guide navigation, and 40×12/80×24/120×40/160×50 terminal sizes;
- bounded memory and CPU cost for all eight new channels, with bounded particle/ripple/bubble/ash collections after long runs.
- v2.1 performance profiles (Eco/Balanced/Smooth), `--fps` precedence, `E` cycling versus lowercase `e` Easter egg, HUD profile/diagnostics display, monotonic `FramePacer` sleep/drop accounting, and time-based animation consistency;
- the shared viewport and layout containment: logo, menu, guide, HUD, and all 19 numbered channels at 40×12, 80×24, 100×30, 120×40, 160×50, 200×60, 240×67 and 320×90 in Unicode and ASCII; Mouse Maze centering/scaling/play-area bounds and Fireplace fireplace/window/tree/presents/stockings/cat coordinates, including large-terminal scaling;
- v2.2 (`tests/test_v22.py`): responsive guide layouts at 40×12, 80×24, 80×30, 120×40, 128×48, 160×50 and 240×67, navy background fill, preview clipping/animation, CH 00 safe preview, smooth scrolling/selection/digit jump/Spotlight/Enter/cancel-preserves-previous-channel, RSS and Atom parsing, malicious/malformed/DOCTYPE feeds, ANSI/control/HTML stripping, dedupe, bounded timeout/size, atomic cache, stale/offline indicators, worker activation/refresh/cleanup, deterministic dialogue, CH 18 rendering at all sizes, bubble wrapping/overlap bounds, stale/offline CH 18, app news activation only for CH 18/preview, shuffle inclusion config, and a native `TERM=linux` 80×30 PTY run;
- live resizing while watching channels and while navigating the guide; diagnostics fields and no secret/IP environment leakage;
- VulnWatch dual-mode behavior: local-first `--resume-last` startup (last watched channel or guide), read-only `0`/surfing, explicit guide Enter/Spotlight select on CH 00 only, `Esc`/`q` clean exit status 0, interactive request status 43, persistent last channel/guide selection, corrupt-state handling, standalone safety, and real PTY runs;
- Kali controller `scripts/vulnwatch-catflix`: host/binary/tmux-session validation (option injection rejected), fixed non-interactive capture command, attach-only interactive `ssh -t <host> tmux attach-session -t <session>` (never `new-session`), host-key checks untouched, local-first startup with clean quit exiting the controller, double-Top SIGTERM local detach preserving remote tmux, explicit re-entry only, one-time offline fallback, no duplicate launches, and Ctrl+C status 130;
- Spotlight (`tests/test_spotlight.py`): sysfs discovery by USB/Bluetooth bus/vendor/product/identity/capability with non-hardcoded event numbers, Bluetooth `046d:b503` keyboard+mouse discovery, USB `046d:c53e` fallback, Bluetooth-over-USB preference with no duplicate handles/events, bus-mismatch rejection, `046d:c534`/paired keyboard/unrelated device exclusion, identity pairing, event parsing and partial records, pointer-motion/release/repeat ignoring, configurable double-click detection without early single-click, grab/release and ungrabbed dedupe fallback, unprivileged permission error and diagnostics connection-state reporting, USB disconnect/reconnect to a new event node, Bluetooth sleep/disappear/reconnect and recreated same-event-number nodes with stale FDs, duplicate discovery/role prevention, reversed physical Middle/Bottom mappings in playback, guide, startup menu and CH 98 dashboard, keyboard Left/Right preservation, duplicate-arrow suppression, full Bluetooth adapter disconnect/reconnect on new event nodes without restart, lifecycle start/stop, CLI/env diagnostics, controller Top handoff with Middle/Bottom dropped, fail-closed behavior, and controller `--diagnostics` Bluetooth/transport reporting.
- QuickLaunch (`tests/test_quicklaunch.py`): verified 520 ms/632 ms triple-click timings, single/double/slow/incomplete clicks, duplicate events, ignored movement/roles/codes, environment/target-TTY checks, real PTY idle vs busy foreground detection, pointer-only device ownership (buttons role never opened), Bluetooth disconnect/reconnect with real `SpotlightInput` and fake devices, grab release before `LAUNCH`, duplicate listener lock and existing-instance launch blocking, disabled/environment-blocked listener start, CLI enable/status/diagnostics/disable, `disable` stopping an active listener, and zsh PTY lifecycle (listener start, `preexec` stop, direct `--eco` launch, restart after exit, partial-buffer preservation via the ZLE widget, unload, tmux block).
- Battery (`tests/test_battery.py`): BlueZ `Battery1` percentage/source and `Device1` connection parsing, read-only `busctl` calls only (no writes/connect), live-object selection over stale bonded Spotlight objects, explicit `Charging`/`Status` handling only and no charging inference from rising percentage, connection/disconnection/percentage/low/critical/charging dedupe and threshold resets, unavailable/transient handling, `gdbus monitor` signal filtering and event-only refresh count, monitor lifecycle/missing command/backoff, 5-second sequential queue/dismissal and duplicate suppression, guide indicator full/compact ASCII/Unicode layouts and 80×30 containment, upper-right card rendering/ASCII borders/wrapping, app monitor start/poll/Cat Mode suppression, and diagnostics output.
- Classic satellite guide (`tests/test_guide_satellite.py`): half-hour boundary/header/duration model, station IDs from channel metadata, deterministic placeholder schedule, actual provider programs and dict coercion with placeholder fallback for missing/malformed/failing entries, 80×30 header/preview/info/grid geometry and palette, selected program cell golden styling and time-column navigation, selected title/description/duration/status updates, adaptive row heights and responsive sizes in Unicode/ASCII, app Left/Right guide selection and Spotlight/Enter/cancel preservation, smooth row scrolling, four-second classic channel banner for keyboard/digit/Enter/provider/ASCII/Cat Mode paths, and Cat Mode suppression.
- CH 99 (`tests/test_customer_info.py`): CH 99 registry/number/name/station/aliases, guide entry/placeholder schedule/CLI listing, loop 300 s / 10 chapters and timing boundaries, required verified feature instructions and roadmap-only honesty, Mr. Whiskers/ticker/caption/wipe animation, individual Top/Middle/Bottom remote highlighting with reversed mapping captions, 80×30 HUD-safe layout and navy palette, responsive sizes 6×4–240×67 in Unicode/ASCII, animated clipped previews including tiny boxes, offline/no-network operation and no CH 18 activation, extensible custom segments, `9` then `9` tuning in playback/guide/menu, channel banner/HUD/guide preview for CH 99, default shuffle exclusion and `--ci-in-shuffle` opt-in, and Cat Mode shuffle exclusion.

- Daily Briefing/dashboard (`tests/test_briefing.py`): appointment parsing and malformed/past rejection, Muse-vs-CalDAV dedup, basic/traffic-aware travel labels and no-fabrication rules, 30/15/5 reminders, privacy mode, weather schema/five-day/stale/alerts/missing/malformed states, CH 98 persistent check-offs and layout, CH 97 four segments with presenters/speech bubbles at 80×30 ASCII and larger SSH sizes.
- Private insights (`tests/test_insights.py`): strict preferences and source schema/semantic validation, missing/malformed fail-closed behavior, disabled mode, approval/expiry/revocation/exclusions, sensitive-topic defense, cross-source topic dedup, 50% ceiling for all list sizes, public URL/published/provenance/freshness/dedup rules, primary/corroborated preference, no private reason exposed, and CH 97/98 fallback integration with synthetic fixtures only.
- Phase 4 (`tests/test_phase4.py`): every channel guide preview at 80×30 and 120×40 in Unicode/ASCII, utility guide rows, numeric tuning `9` then `7`/`8`/`9`, offline utility playback with network blocked, missing/malformed private data, Eco profile/frame stability; plus existing Spotlight, battery, QuickLaunch, VulnWatch and guide suites.
- Shared playback (`tests/test_playback.py`): availability and root/display/Wayland/X-socket detection, VLC/Chromium argv and private profile, real fake-process launch/resume/stop with no orphan, rc pause/seek/position, non-zero exit/start failure, chooser/settings rendering and persistence, movie browser resume with restored terminal/selection, failure/missing-display/synthetic fallback, live CH 34–37 vs CH 47/synthetic, Spotlight double-Top return, CLI/env/state resolution and renderer suspend/restore. Full suite after Milestone 3: **506 tests OK**.

Quick syntax checks:

```sh
python3 -m py_compile battery.py briefing.py catflix.py cinema.py cinema_browser.py engine.py insights.py live_video.py news.py playback.py quicklaunch.py schedule.py spotlight.py sprites.py story.py channels/*.py tests/*.py scripts/record_gifs.py scripts/benchmark_profiles.py scripts/benchmark_cinema.py scripts/render_v21_screenshots.py scripts/capture_v22_screens.py
python3 -m py_compile scripts/vulnwatch-catflix scripts/catflix-quicklaunch
zsh -n scripts/catflix-quicklaunch.zsh
bash -n run.sh scripts/generate-previews.sh
```

## Contributing

Contributions are welcome — especially new channels, visual polish, and cat-friendly improvements.

1. Fork the repo and create a branch.
2. Keep MattFlix's runtime **standard-library only**. Entertainment channels must stay offline; any network feature must be optional, asynchronous, safely sanitised and cached like CH 18 news.
3. To add a channel, create `channels/<name>.py` with a class deriving from `BaseChannel` (use `create()` at the bottom), register it in `channels/__init__.py`, and add it to `CHANNELS`. Add the channel to `SHUFFLE_KEYS` only if it should join automatic shuffle by default (CH 99 Customer Information is intentionally excluded by default). Keep CH 00 reserved for VulnWatch and keep shuffle as a non-numbered mode.
4. Preserve the golden TV overlay labels, Cat Mode text suppression, ASCII fallback, small-terminal guards, and terminal restoration.
5. Add or update tests in `tests/` and run `python3 -m unittest discover`.
6. If you change visuals, regenerate affected previews with `scripts/generate-previews.sh --only <name>` and commit the updated GIFs. Do not simplify documentation animations or hand-draw replacement GIFs.
7. Avoid committing caches, virtual environments, or the `MattFlix.zip` archive.

## License

No license file is currently included in this repository. Contact the project owner before redistributing.

## Notes

- Entertainment channels do not open sockets or call APIs. CH 18 optionally fetches public RSS/Atom feeds only while it is active or previewed, caches results atomically at `~/.config/catflix/news_cache.json` (override with `CATFLIX_NEWS_CACHE`), and can be forced offline with `--news-offline` or `CATFLIX_NEWS_OFFLINE=1`. No API keys or credentials are used or stored. The CLI also writes a tiny state file at `~/.config/catflix/state.json` (last watched channel and last guide selection; override with `CATFLIX_STATE_FILE`); it contains no credentials. `--vulnwatch` adds the read-only CH 00 broadcast and explicit guide request path but never connects to R510; `scripts/vulnwatch-catflix` owns SSH.
- CH 99 Customer Information Network is fully offline and has no AI or network dependency. Its content is data-driven in `channels/customer_info.py` (`SEGMENTS` / `InstructionSegment`) and is designed to be extended as MattFlix evolves. Planner/roadmap content is clearly marked **PLANNED ONLY - NOT AVAILABLE YET** and never claims unfinished features are available. CH 99 is excluded from automatic shuffle by default; use `--ci-in-shuffle` or `CATFLIX_CI_IN_SHUFFLE=1` to include it. CH 99 guide previews render in-process and are clipped to the preview box; the selected channel uses the `INFO` station ID. No R510, display, console viewport or system service was modified for CH 99.
- `MattFlix --diagnostics` is safe to run from the physical Kali console, SSH, or tmux. It reports TTY sizes and Spotlight interfaces without printing credentials or unrelated environment values. Spotlight input reads `/dev/input/event*` for USB `046d:c53e` or Bluetooth `046d:b503` only (Bluetooth preferred, validated by bus/vendor/product/identity/capabilities); it does not run as root, does not modify devices, and releases exclusive grabs on exit. No udev rule or system permission change was made; if permissions are missing on another account, ask before installing the narrow rule shown above.
- QuickLaunch is optional and disabled unless `~/.config/catflix/quicklaunch.enabled` exists (`scripts/catflix-quicklaunch enable`). It is tied to the physical `tty4` zsh prompt and does not modify `~/.zshrc` automatically; the deployed block sources `/home/matt/CatFlix-release-v2.5/scripts/catflix-quicklaunch.zsh` and is restricted to the physical console. It never launches from SSH, tmux, Freebuff, VulnWatch, a busy terminal or while another MattFlix instance is running, and never injects terminal commands. Its listener releases the Spotlight pointer grab before MattFlix starts and restarts only after MattFlix exits.
- Spotlight battery status is read-only over BlueZ D-Bus (`org.bluez.Battery1` / `org.bluez.Device1`), event-driven via `gdbus monitor`, and requires no root, pairing changes, udev rules or extra packages. Charging is shown only when explicitly exposed; current hardware does not expose it, so the guide and diagnostics show charging as unknown. Cat Mode and `--no-spotlight` skip monitoring. The battery monitor uses bounded subprocess timeouts and a background thread and does not change Eco mode, remote controls, QuickLaunch, Bluetooth settings or R510 services.
- The classic satellite guide defaults to clearly marked placeholder programming; no real broadcast schedule is claimed. Actual scheduled programs can be supplied later through `schedule.ScheduleProvider` (`actual=True`) or `MattFlixApp(..., schedule_provider=...)`. The guide and channel banner use existing terminal palette styles and ASCII fallbacks, preserve Eco mode, and do not modify display/framebuffer/kernel console settings or R510 production services.
- `TERM` must be set to a terminal type curses knows, such as `xterm-256color`. If curses cannot start, MattFlix prints a short hint instead of a traceback.
- If you run MattFlix from a script, it needs an interactive terminal; when stdin or stdout is not a TTY it exits with status 2 and a message.
- The screen is restored with `curses.wrapper` on normal exit and `Ctrl+C`, including alternate-screen exit and cursor visibility.

## Personal media library catalog (Midnight Milestone 4)

CH 38 now uses a private incremental SQLite catalog at `~/.config/catflix/cinema/library.sqlite3` (directory `0700`, database `0600`). The catalog indexes **Movies**, **TV Series**, **Seasons** and **Episodes** from the authorized read-only library, with season/episode ordering, Recently Added, Continue Watching, Favorites, Recently Watched, search, genre browsing, resume positions, autoplay next episode, duplicate detection and missing/incomplete detection. Paths, catalog rows and watch history stay local and are never committed or printed.

- Movies are files outside series folders. Television is read from `Show/Season NN` (also `S01`/`Series 1`) folders using `S01E02`, `1x02`, `Season 1 Episode 2` and a bare-number fallback inside season folders. Migration/backup/recycle/hidden folders and backup-suffixed files are ignored. Partial downloads and zero-byte files are marked incomplete; removed files become missing, not deleted.
- Scans are incremental: unchanged files (same size and mtime) reuse cached rows. New or changed files are probed with bounded concurrency (`CATFLIX_MEDIA_SCAN_WORKERS`, default 2, maximum 4) and low-priority `nice -n 10` FFprobe. Media is never renamed, moved or deleted.
- Configure the authorized source with `CATFLIX_CINEMA_REMOTE_ROOT` (read-only R510 SSH) or `CATFLIX_CINEMA_LOCAL_DIR` (local test/fixture directory). The catalog syncs from the existing read-only library scan without probing twice.
- In the CH 38 browser (`O`), tabs `1:ALL`, `2:RESUME`, `3:RECENT`, `4:FAVORITES` and `5:SEARCH` keep their original keys. New tabs are `6:ADDED`, `7:SERIES` and `8:GENRES`. Press `G` to cycle genres and `D` (or `I`) to request the detail view. Episodes autoplay the next episode in season/episode order when one exists.
- **Live R510 status:** the approved `/srv/storage/MBMovies/MBDownload` path could not be inspected in this session because `ssh r510` stopped at Tailscale's interactive browser check. All layout rules and checks use anonymized fixtures only. No R510 settings, services, permissions or original media were modified.
- Tests: `python3 -m unittest tests.test_media_catalog -q`.

## Movie metadata and artwork (Midnight Milestone 5)

The CH 38 detail page adds optional TMDB metadata and artwork while keeping local-only and offline use honest.

![Fictional MattFlix Midnight movie detail page at 80x30](assets/midnight/media-detail-80x30.png)

*Live capture from the real `catflix.py` using only the fictional synthetic Cinema library and the generated sample poster. No real movie data, poster or frame is used.*

### Optional TMDB credential

Create a private configuration file at `~/.config/catflix/tmdb.json` (mode `0600`) using `metadata.example.json` as the template, or set `CATFLIX_TMDB_API_KEY` / `CATFLIX_TMDB_READ_ACCESS_TOKEN` in the environment. Use your own TMDB API credential; never commit it or paste it into public logs or GitHub. Credentials are redacted and are not stored in the metadata cache, match file or Git.

Metadata, match corrections and artwork are cached privately: `~/.cache/catflix/metadata` (directory `0700`, files `0600`) and `~/.config/catflix/cinema/metadata_matches.json` (`0600`). The cache honors a TTL and can serve previously cached data offline. When no credential is configured, and for synthetic test titles, MattFlix makes no network request: real local titles show their local library details plus a clear TMDB-key message; synthetic titles use clearly labelled fictional sample metadata and the generated original sample artwork.

### Filename normalization, confidence matching and bulk review

`metadata_matching.py` normalizes release filenames before searching TMDB: it removes resolution, source, codec, audio, HDR and release-group tags; handles underscores and punctuation; recognizes release years while preserving meaningful title numbers (for example `2001 A Space Odyssey`, `1917`, `Blade Runner 2049`); recognizes `S01E02`, `1x02`, `Season 1 Episode 2` and `Episode N` tags; and removes numeric provider identifiers such as `[tmdb-12345]`, `{tvdb-98765}`, `tt1234567` and trailing numeric IDs. Original media files are never renamed or changed.

TMDB candidates are scored against the normalized title, alternative/original title and release year. A match is saved automatically only when an exact normalized title or original-title match has confidence at least 0.88, a clear margin over the next candidate, and compatible year evidence. Lower-confidence, fuzzy, unclear-year or multiple same-title candidates return `review` or `ambiguous` with scored suggestions and are never saved silently. The detail page shows the `REVIEW` badge and suggestion confidence. The existing manual `M` search remains available.

**Settings > Metadata Review** provides the owner bulk confirmation interface over the existing catalog (68 movies, 11 series / 65 seasons / 692 episodes on the authorized R510 catalog when present). It groups episodes by series, shows owner-confirmed, auto-match, suggested, uncertain and pending counts, fetches suggestions one item or in batches of 10 (`S` / `A`), cycles candidates (`Left`/`Right`), confirms with `Enter`, resets a confirmation with `X`, filters with `F` (ALL, PENDING, NEEDS REVIEW, CONFIRMED) and closes with `Esc`; the PENDING filter shows only items that still need owner action and hides AUTO? matches. Fetching a suggestion does not save it; only owner confirmation calls `set_manual_match`. Real titles, filenames, match caches and credentials stay in private local state (`0700` directories, `0600` files); no real catalog data is committed or printed by tests.

### Detail page and controls

Open the CH 38 browser with `O`, then press `D` or `I` on a movie or episode. The true-black Midnight detail page shows:

- ANSI poster preview (true-colour half-block renderer in `artwork.py`; the curses page uses the centralized Midnight palette with an ASCII fallback), title, synopsis, release year, runtime, rating, genres, director and cast.
   - `Enter` watch now / resume, `R` resume, `B` play from beginning (uses the selected playback mode: native mpv, Fullscreen VLC, Fullscreen Chromium or experimental ASCII Video), `T` trailer, `V` graphical artwork viewer, `F` favorite, `P` player selection, `S` subtitles, `M` manual metadata match, `Esc` back.
- For television: `Left`/`Right` changes season; `Up`/`Down` selects an episode; the season description and selected episode description appear with the list.
- `M` opens a TMDB search prefilled with the local title. Type or edit the query, press `Enter`, choose a result with `Up`/`Down` and save with `Enter`. Ambiguous titles are never guessed automatically; the manual match is saved privately and reused later.
- Official trailers open only their official viewing page (YouTube) in fullscreen Chromium. MattFlix does not download, rehost or embed unofficial copies. When Chromium or a graphical display is unavailable, the page shows the reason and the official page URL instead of failing.
- `V` opens cached private poster artwork fullscreen in Chromium when available; otherwise the terminal preview remains visible and a clear message says why the viewer is unavailable.

### Sample artwork and captures

- `scripts/generate_sample_artwork.py` writes original fictional `assets/midnight/sample-poster.png` and `sample-backdrop.png` with the standard-library PNG encoder. These are abstractions, not real posters or copyrighted frames.
- `scripts/capture_media_detail.py` captures live 80×30 and 120×40 detail screens using the synthetic Cinema test source only.
- Tests: `python3 -m unittest tests.test_metadata -q` (9 tests; fake TMDB transport, synthetic credentials/artwork, no network or R510 access).
- **Not validated here:** a real TMDB credential/network call (none is stored in the repository; tests use a fake transport), physical display/Chromium artwork or trailer viewing, and the live R510 folder (SSH stopped at Tailscale's interactive check). The real layout/catalog fixture tests use anonymized data only.

## YouTube app (Midnight Milestone 6)

The optional YouTube app is available from Home. It is guest-first, works offline, and opens videos only through official YouTube pages in the existing fullscreen Chromium kiosk profile.

![Fictional MattFlix Midnight YouTube app at 80x30](assets/midnight/youtube-80x30.png)

![Fictional Midnight YouTube Account settings at 80x30](assets/midnight/youtube-account-80x30.png)

*Live capture from the real `catflix.py` using `CATFLIX_YOUTUBE_TEST_FIXTURE=1` and fictional sample channels, titles and thumbnails. No real Google account, network data or YouTube content is shown.*

### Guest mode and official credentials

Guest mode needs no Google account, API key or network connection. It provides the official URL handler, official provider channel links, official search handoff and private local bookmarks. With no API key, pressing Enter on an official search item opens YouTube's own results page in Chromium; nothing is scraped or proxied.

For in-app public search, channels, live broadcasts, playlists and video details, create a private `~/.config/catflix/youtube.json` (mode `0600`) from `youtube.example.json`, or set `CATFLIX_YOUTUBE_API_KEY` / `CATFLIX_YOUTUBE_CLIENT_ID` / `CATFLIX_YOUTUBE_CLIENT_SECRET`. An API key is sufficient for public data. Subscriptions, account playlists and Watch Later require the optional official Google browser sign-in (press `A` in the app). MattFlix uses Google's official OAuth PKCE flow with a localhost callback and the minimum read-only scope `https://www.googleapis.com/auth/youtube.readonly`. It never asks for or stores a Google password, never reads Chromium cookies or session storage, and never sends credentials to any non-Google endpoint. Pressing `O` removes only MattFlix's private local token file; browser cookies are untouched. Tokens and bookmarks live privately under `~/.config/catflix/youtube/` (0700 directory, 0600 files) and are never committed or logged.

### Controls and features

- `1`–`7`, `Left`/`Right` or `Tab`/`Shift+Tab` switch tabs: SEARCH, LIVE, CHANNELS, SUBSCRIPTIONS, PLAYLISTS, WATCH LATER, BOOKMARKS. YouTube context owns these keys; they never trigger global numeric channel tuning.
- `↑`/`↓` select, `Enter` open the selected official page fullscreen in Chromium, `/` start a new search query (`Enter` search, `Esc` cancel, `Ctrl-U` clear), `D` view video details, `B` toggle a private local bookmark, `R` refresh the current tab, `A` start official Google sign-in, `O` sign out, `Esc`/`Q` return to the previous MattFlix screen, `Home` (or remote Home `G`) opens MattFlix Home.
- Spotlight remote: Middle/next selects the previous/next item, Top single opens the item, and Top double returns to MattFlix. In the fullscreen Chromium page, Spotlight/remote actions forward play/pause and seek/volume keys (optional `xdotool`) instead of changing channels.
- With an API key or signed-in account, search and live results show title, channel, terminal artwork, duration, published date, description and live status. One official `videos.list` batch request adds duration and view count; failure keeps the search results.
- **Settings → YouTube Account:** Home → Settings → `YOUTUBE ACCOUNT - GUEST, API & SIGN-IN` shows Guest mode, masked API key/client ID/client secret inputs, official Google OAuth sign-in/sign-out, subscriptions/playlists/Watch Later availability and private local bookmark count. Credentials stay in the private 0600 config file; no Google password is requested.
- CHANNELS with no query lists official provider pages (Flightradar24 streams, NASA, PBS NewsHour, Associated Press, Nebraska Public Media). These are ordinary channel pages, not guaranteed continuous streams.
- On CH 47 Aviation Live, `Y` opens the official Flightradar24 streams page through the shared handler. On CH 18 News, `Y` opens a validated official YouTube link found in the current news snapshot, or an official YouTube search page for the headline. Movie trailers from the TMDB detail page use the same official handler.
- Selecting a result opens official fullscreen Chromium with the persistent private profile (not incognito). Returning keeps the previous search, tab and selection. Missing Chromium or a graphical display gives a clear message with the official page URL; the app stays open and MattFlix remains usable. Playback preserves normal YouTube controls, ads and provider restrictions. There are no mirrors, proxies, manifest extraction, downloads, ad skipping or watch-history/recommendation claims.

### Not validated here

No real Google OAuth client, YouTube Data API key or physical display was available; all OAuth/API tests use synthetic fixtures. The app was live-captured at 80×30 and 120×40 with fictional fixture data only. See `tests/test_youtube.py` (28 tests), `scripts/capture_youtube.py` and `V2.6-YOUTUBE-NAVIGATION.md`.
