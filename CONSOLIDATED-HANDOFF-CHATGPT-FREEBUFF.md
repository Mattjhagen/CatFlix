# MattFlix — Consolidated Handoff for ChatGPT → Freebuff

Paste everything below the line into ChatGPT. It is the single current
handoff: what is already built and verified, what is approved-but-not-yet-
deployed, and the exact instructions to pass to Freebuff. It supersedes
`MASTER-PROMPT-FREEBUFF.md` and `CHATGPT-HANDOFF-FREEBUFF.md` where they
differ. Full contracts: `TASKS-CHANNEL-SPEC.md` (tasks/news/state) and
`BRIEFING-SCHEMA-PROPOSAL.md` v2 (appointments/travel/weather).

---

You are coordinating work on my project MattFlix. Read this entire brief,
then produce the exact instructions I should give Freebuff (my terminal
coding agent). Do not redesign anything, do not invent features, do not
drop constraints. Where this brief says something is done, Freebuff
verifies it rather than redoing it. Where it says "do not deploy until
agreed", Freebuff prepares/verifies only and waits for my go-ahead.

## The project

MattFlix (github.com/Mattjhagen/CatFlix) is a terminal cat TV: Python 3 +
curses, standard library only, offline-capable runtime. 17 entertainment
channels (CH 01–17), CH 00 reserved for a VulnWatch dashboard gateway,
scrollable animated guide, two-digit channel selection, shuffle mode
rotating CH 01–17 only, ASCII fallback, golden TV overlay. Runs on my
Kali mini PC; the cats watch the server monitors. A nested v2 tree at
~/CatFlix/CatFlix (ignored by the outer repo) holds Bluetooth/QuickLaunch/
battery work — do not modify it. Do not modify R510 production services.
Do not merge into main without my explicit approval.

## Already built and verified (Dec 24, 2026, by Lyra/Muse)

Branch `feature/ch98-ch99-tasks-info`, pushed. 104 tests pass. Not merged.

### CH 98 · Daily Tasks (channels/tasks.py)
- Mr. Whiskers presenter, deep blue/gold/white, checkbox tasks with
  detail/due, gold highlight, paw-stamp check-off, scrolling ticker.
  Up/Down + j/k move, Enter/Space toggle, R refresh; arrows move the
  highlight on CH 98 (leave via guide or typing a channel number).
- Reads tasks.json from $CATFLIX_TASKS_FILE →
  $CATFLIX_TASKS_REPO/tasks.json (default ~/.local/share/catflix-tasks) →
  ~/.config/catflix/tasks.json → ./tasks.json.
- Git sync with the PRIVATE repo github.com/Mattjhagen/catflix-tasks
  (cloned on Kali at ~/.local/share/catflix-tasks; HTTPS + classic PAT via
  git credential helper — never touch/print/commit credentials):
  pull --ff-only on open/hourly/R, background thread + timeout, cached
  list offline; check-offs write tasks-state.json atomically and push
  best-effort ("MattFlix check-offs"). UI never blocks, never crashes on
  git/file errors. Missing/malformed file = friendly Mr. Whiskers screen.
- MattFlix News: optional `news[]` in tasks.json (id, headline, detail,
  source, ts, priority high|normal, expires). Ticker interleaving
  (high first, max 5), news panel at 80x30 (ticker-only on short
  screens), rotating high-priority lower-third, expired items hidden,
  malformed entries skipped. Lyra writes news (morning write, Omaha
  outage watch, ad-hoc items I give her); intraday rewrites allowed,
  stable ids.

### CH 99 · Customer Information Network (channels/info.py)
- ~5-minute data-driven segment loop (310s→345s with news): welcome,
  Spotlight remote ASCII with per-button highlight, guide, channel
  changing, pause/shuffle/speed, today's-tasks summary, MattFlix News,
  troubleshooting, channel previews, coming-soon. Retro title cards,
  lower-thirds, ticker, progress dots. Bluetooth pairing, remote
  battery, QuickLaunch are NOT in the outer codebase and appear only as
  clearly-labelled coming-soon (test-enforced honesty rule). Never
  advertise unimplemented features as available.

### Wiring & automation
- CH 98/99 in guide with animated previews, two-digit tuning, excluded
  from shuffle, CLI --channel tasks|info|customer-info|98|99.
- Lyra (Muse) is primary writer: one daily automation ~7:48 AM
  America/Chicago writes tasks.json (+ news, and per v2 contract
  appointments/travel/weather.json) to the private repo and reads
  tasks-state.json check-offs back. Never duplicate this automation.
  Intraday rewrites for material changes.
- Known gap: assets/gifs/daily-tasks.gif and customer-info.gif exist in
  Lyra's local commit/patch but could not be pushed through her tooling
  (binary). Freebuff regenerates them with scripts/record_gifs.py or
  restores from patch, then pushes to the branch.
- Nothing has run on the real Kali console yet: Freebuff verifies on
  hardware, including physical 80x30 and Spotlight remote key mapping
  (report actual keys sent; never silently remap).

## Approved contract v2 — appointments, travel, weather (DO NOT DEPLOY UNTIL AGREED)

Full text: BRIEFING-SCHEMA-PROPOSAL.md v2. Approved by me Dec 24, 2026
with these additions; implementation waits until the revised contract is
agreed by all parties.

- Backward compatible: optional `appointments[]` in tasks.json; existing
  tasks/news/state contracts preserved exactly; absent = none; malformed
  entries skipped, never fatal.
- Appointment fields: stable `id`; `source` "muse" (Lyra, primary) or
  "caldav" (fallback); `title`; `start`/`end` ISO with offset;
  `location_name`; `address` (private repo only); `address_verified`;
  `kind` in_person|virtual|phone|unknown; `arrival_buffer_min`
  (default 10, per-appointment configurable); `travel` or null;
  `reminders` (default 30/15/5 min before departure).
- Travel only when in-person + verified address + real routing result:
  `from_label` ("Home" or previous appointment; home address/coordinates
  NEVER written or committed), `distance_mi`, `duration_min`, `depart_by`
  (start − duration − buffer), `estimate_kind` "basic" (e.g. OSRM;
  traffic null; on-screen "basic estimate, no live traffic") vs
  "traffic_aware" (genuine live traffic only; on-screen "live traffic";
  traffic {delay_min, summary} from that source only), `routing_source`,
  `routed_at`. Never invent estimates or traffic; basic never presented
  as traffic-aware. Stale (>3h) estimates labelled/refreshed intraday.
- Dedup Muse vs CalDAV: key = normalized title (lowercase, collapsed
  whitespace, stripped punctuation/prefixes) + start within 15 minutes +
  normalized location (either empty, or shared street number + street
  token / identical name). Muse entry wins entirely; CalDAV fills gaps.
  CalDAV id = `caldav-` + first 12 hex of
  SHA-256(normalized_title|start_iso|normalized_location).
- Optional iCloud CalDAV fallback (Freebuff implements): credentials
  machine-local at ~/.config/catflix/calendar.env, READ-ONLY (today +
  tomorrow preview), never logged/printed/committed/echoed in errors;
  absent/invalid = silently disabled, full function without it; fallback
  appointments in-memory only (source "caldav", address_verified false
  unless complete address routes successfully), never written back by
  MattFlix; bounded timeout, cached, offline stale-labelled, never blocks
  UI. Warn (ticker sync-note, no contents) if env file is world-readable.
- Privacy mode: CATFLIX_PRIVACY=1 or machine-local
  ~/.config/catflix/settings.json `"privacy_mode": true`, off by default.
  Hides appointment titles (→ "Appointment 10:00 AM") and
  location/address (hidden or city-area only); travel, depart-by,
  reminders still show; tasks/news unaffected; reminder text becomes
  "Leave in 15 minutes" with no title/destination.
- Departure reminders 30/15/5 before depart_by: ticker + lower-third at
  30, persistent lower-third at 15, persistent banner at 5, clear after
  depart_by; CH 99 banner over current segment; optional bell
  CATFLIX_REMINDER_BELL=1 off by default (cats), one bell per threshold,
  no strobing. No verified travel = no reminders. Reader-derived,
  offline from cached tasks.json.
- Weather: SEPARATE weather.json in the private repo (different cadence;
  avoids briefing merge conflicts; absent = no weather display).
  National Weather Service api.weather.gov: no API key, descriptive
  User-Agent required, hourly max, respect cache headers. Lyra primary
  writer (morning + intraday alerts); optional Freebuff local fetch
  fallback (machine-local gridpoint/zone config, cache only,
  repo-fresher-wins). Fields: generated_at, source, zone_label
  (city-level), current {temp_f, conditions, wind, observed_at, station},
  today/tomorrow {high_f, low_f, precip_chance_pct, summary}, alerts[]
  {id, event, headline, severity, expires}. Privacy: zone/gridpoint/
  station only; exact coordinates machine-local, never in either repo.
  Stale >3h labelled "weather as of <time>"; expired alerts hidden;
  offline cached, never fabricated. Display: CH 98 header temp/conditions,
  ticker hi/lo + precip + alert headlines, CH 99 weather line.
- Display: CH 98 UP NEXT line + appointment panel (responsive like news),
  ticker NEXT/LEAVE BY/reminder/weather items; CH 99 "Today's Schedule"
  segment after Today's Tasks, before MattFlix News; loop ~5 min. Full
  address on screen only if I opt in AND privacy mode off.
- Privacy hard rules: calendar data/addresses only in private
  catflix-tasks repo; credentials and departure coordinates machine-local
  only; NEVER commit credentials, private departure coordinates, or
  personal data to the public MattFlix repo; all public samples fictional.

## Freebuff checklist

Phase A (now — verification, no v2 deployment):
1. Kali: cd ~/CatFlix && git fetch && git checkout
   feature/ch98-ch99-tasks-info. Clean tree first; preserve uncommitted
   work; no reset/force-push/branch deletion/rebase.
2. Full test suite; report exact counts (expect 104 passing).
3. Regenerate/restore the two GIFs; visually verify; commit + push branch.
4. Run CH 98/99 on real console: tasks display, check-off pushes
   ("MattFlix check-offs" commit locally + on GitHub), news ticker/panel,
   CH 99 loop, guide, two-digit tuning, shuffle never lands on 98/99/00,
   Spotlight remote mapping reported exactly.
5. Failure modes: missing tasks.json, malformed JSON, offline cache +
   later push. No crashes.

Phase B (only after I confirm the v2 contract is agreed):
6. Implement reader: appointments parsing/dedup/privacy/estimate_kind
   labels/reminders/UP NEXT/panel/ticker/CH 99 schedule; CalDAV read-only
   fallback; weather.json reader + optional NWS local fallback.
7. Tests for all of it (dedup match/non-match/precedence, privacy
   substitutions, estimate_kind/traffic rules, reminder thresholds,
   travel-null cases, weather staleness/alert expiry, 80x30 + ASCII).
8. Update spec/README/examples (fictional samples only)/handoffs.

Constraints always: stdlib only; offline-capable; shuffle exclusion;
honesty rule for unimplemented features; no main merge without my
approval; no R510 changes; no nested-v2 changes; Muse remains primary
writer; one daily automation; credentials/coordinates/personal data
never in public repo.

Report back: branch + commit SHAs; test counts; GIF status; on-hardware
verification (incl. remote keys); push-back evidence (commit hash);
failure-mode results; v2 readiness/questions; anything unverified or
deviating, stated plainly.

## Your job, ChatGPT

Turn this into one clean paste-ready Freebuff prompt (Phase A now; Phase B
clearly gated on my confirmation). Keep every fact, path, command, and
constraint. List ambiguities as questions after the prompt instead of
guessing inside it.
