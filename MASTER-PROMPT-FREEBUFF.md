# Master prompt — give this to ChatGPT, which instructs Freebuff

> **Update Dec 24, 2026:** For the current consolidated state (CH 98/99,
> news, approved appointments/travel/weather contract v2, dedup, privacy
> mode, departure reminders, CalDAV fallback), start with
> `CONSOLIDATED-HANDOFF-CHATGPT-FREEBUFF.md` in this repo. It supersedes
> this document where they differ. The appointments/travel/weather contract
> is `BRIEFING-SCHEMA-PROPOSAL.md` v2 — do not deploy it until the revised
> contract is agreed.

Matty: paste everything below the line into ChatGPT and tell it to turn it
into the Freebuff task prompt. (It is already written so Freebuff can also
execute it directly, standalone.)

---

You are instructing Freebuff, an AI coding agent working in the MattFlix
repository (`https://github.com/Mattjhagen/CatFlix`, Python 3 + curses,
standard library only, zero runtime dependencies). Produce a single
paste-ready prompt for Freebuff that implements the specification below
exactly, then stop. Do not add features, do not drop requirements, and keep
every constraint. If any requirement conflicts with the existing code,
Freebuff must report the conflict instead of silently changing behaviour.

## Context Freebuff must respect

- MattFlix is a terminal cat TV: 17 entertainment channels (CH 01–17),
  CH 00 reserved for the remote VulnWatch dashboard, a scrollable animated
  channel guide with two-digit selection, shuffle mode (`S` key) rotating
  CH 01–17 only, Cat Mode, ASCII fallback, golden TV overlay.
- Preserve all existing v2.2 development work, Bluetooth support,
  QuickLaunch, battery notifications, and VulnWatch integration wherever
  they exist (including any nested v2 tree). Do not modify R510 production
  services. Do not merge into `main` without the owner's approval; work on
  a feature branch and report back.
- Match the existing architecture: `BaseChannel`/`Frame` in `engine.py`,
  channel modules in `channels/` with a `create(width, height, ascii_only,
  rng, ui_visible)` factory, registry in `channels/__init__.py`, tests in
  `tests/` (unittest style).
- Offline at runtime: no AI model, no external network required to render.
  The only network use allowed is best-effort `git` sync of the private
  tasks repository, in a background thread with a timeout, never blocking
  or crashing the UI.
- Must fit an 80×30 Linux console and degrade cleanly at smaller sizes.
  Time-based rendering, compatible with pause and Eco/low-power modes.
  ASCII fallback consistent with existing channels.
- Only advertise implemented features as available. Anything not in the
  code is labelled "coming soon" (verify Bluetooth pairing, remote
  battery, and QuickLaunch in the actual code before describing them).

## Feature 1 — CH 99 Customer Information Network

A dedicated looping instructional channel inspired by early-2000s
satellite-TV customer information channels (reference vibe:
https://youtu.be/BghokBiKEw4?t=24). All content original — do not copy any
broadcast, branding, footage, or dialogue.

- Deep blue background, golden-yellow headings, white text.
- Animated feline customer-service presenter named **Mr. Whiskers**
  (blinking/talking ASCII, lower-third caption).
- Animated ASCII illustration of the three-button Logitech Spotlight
  remote, highlighting each button in turn while it is explained.
- Retro title cards, scrolling announcement ticker, TV-style transitions,
  classic lower-third captions, MattFlix branding.
- Continuous ~5-minute loop of data-driven segments (extensible list):
  1. Welcome to MattFlix
  2. Spotlight remote controls
  3. Navigating the classic program guide
  4. Changing channels and selecting programming
  5. Pause, shuffle, and performance/speed modes
  6. Bluetooth pairing and remote battery (coming soon unless verified)
  7. QuickLaunch triple-click gesture (coming soon unless verified)
  8. Troubleshooting common problems
  9. Promotional previews of other MattFlix channels
  10. Upcoming MattFlix features
  11. Today's Tasks summary (read-only, from the same `tasks.json` as CH 98)
- Reserve channel 99; direct two-digit selection (`9` then `9`); include in
  the classic program guide with animated preview; exclude from
  entertainment shuffle by default. Note `9` alone must still resolve to
  CH 09 after the digit timeout, same as `1` → CH 01.

## Feature 2 — CH 98 Daily Tasks

- Same deep-blue/gold/white presentation, Mr. Whiskers presenting.
- Shows Matty's daily tasks; full task text (household display).
- Checkbox list; ↑/↓ and `j`/`k` (remote top/bottom) move the highlight;
  Enter/Space (remote middle) toggles done with a paw-stamp animation;
  `R` refreshes. Scrolling ticker: date, done count, tomorrow preview.
- Data source: `tasks.json` in the **private** companion repository
  `https://github.com/Mattjhagen/catflix-tasks.git`, cloned on the MattFlix
  machine to `~/.local/share/catflix-tasks` (SSH clone
  `git@github.com:Mattjhagen/catflix-tasks.git` so push-back works).
  The MattFlix repo is public — tasks must never be committed there.
- Path resolution order: `$CATFLIX_TASKS_FILE`, then
  `$CATFLIX_TASKS_REPO/tasks.json` (default repo dir above), then
  `~/.config/catflix/tasks.json`, then `./tasks.json`.
- Sync: `git pull --ff-only` on channel open, hourly, and on `R`
  (background, timeout, silent failure uses cache, show last-updated).
  On toggle: write `tasks-state.json` atomically, then best-effort
  `git add`/`commit`/`push` in the background; failures keep local state
  and retry later. `CATFLIX_TASKS_NO_GIT=1` disables git entirely.
- Missing/empty/malformed `tasks.json` → friendly Mr. Whiskers screen
  explaining setup, never a crash.
- Reserve channel 98; two-digit selection; in guide; excluded from shuffle;
  CLI aliases `--channel tasks` and `--channel info` / `customer-info`;
  `--list-channels` includes both.

## Data schemas

`tasks.json` (written by Lyra each morning, read by MattFlix):

```json
{
  "date": "Thursday, December 25, 2026",
  "generated_at": "2026-12-25T07:00:00-06:00",
  "tasks": [
    {"id": "2026-12-25-fi-payment", "title": "Fix Google Fi payment",
     "detail": "Card declined", "due": "by Dec 25",
     "priority": "high", "done": false}
  ],
  "tomorrow": [{"title": "Fly.io payment deadline"}]
}
```

- `id`: stable string, never reused for a different task; carry-overs keep
  the same id. `title` required; `detail`, `due`, `priority`, `done`
  optional. `high`/`urgent` priority gets a marker.

`tasks-state.json` (written by MattFlix, read by Lyra):

```json
{
  "version": 1,
  "updated_at": "2026-12-25T15:04:05+00:00",
  "checked":   {"2026-12-25-fi-payment": "2026-12-25T15:04:05+00:00"},
  "unchecked": {}
}
```

Local check-off state overrides the file's `done` flag in both directions.

## Deliverables

1. `channels/tasks.py` (CH 98) and `channels/info.py` (CH 99).
2. Registry/guide/two-digit/CLI wiring in `channels/__init__.py` and
   `catflix.py`; shuffle still rotates CH 01–17 only; CH 00 untouched.
3. `tasks.json.example` with realistic sample data.
4. Tests matching existing style: registry + shuffle exclusion, two-digit
   parsing for 98/99 (and `9` timeout → CH 09), tasks parsing
   (valid/missing/malformed/empty), toggle state write, segment rotation
   timing, 80×30 render smoke, ASCII fallback, unimplemented features only
   in the coming-soon segment. **Full test suite must pass.**
5. README section: CH 98/99, controls, schema, private-repo setup
   (clone `git@github.com:Mattjhagen/catflix-tasks.git` to
   `~/.local/share/catflix-tasks`, seed `tasks.json` from the example).
6. `TASKS-CHANNEL-SPEC.md`: the Lyra contract (schema, paths, morning
   write, state read-back, id stability, git flow).
7. Animated GIF captures of CH 98 and CH 99 via `scripts/record_gifs.py`
   if feasible; otherwise an honest explanation of why not.
8. Local commit(s) on a feature branch. No push, no merge to `main`, no
   R510 changes without owner approval.

## Acceptance criteria

- `python3 catflix.py --channel 98` and `--channel 99` render correctly at
  80×30 (and `--ascii`), guide lists both with previews, typing `98`/`99`
  tunes directly, `9` alone still reaches CH 09.
- Shuffle never lands on 98/99/00 over many rotations.
- With a seeded private repo: tasks display, Enter checks off, state file
  updates, push-back commit appears in `catflix-tasks`; offline, the
  cached list still displays and check-offs persist locally.
- Full unittest suite green; report exact test counts.

## Required report-back format

Freebuff must report: files changed; exact test results (counts, pass/fail);
exact commands for the owner to (a) clone the private tasks repo to the
right path, (b) seed `tasks.json`, (c) run CH 98/CH 99, (d) verify
push-back; GIF paths or why not; any spec item unverified or unimplemented
and why; and confirmation that nothing was pushed, merged, or changed on
the R510.


## Update (Dec 24, 2026): MattFlix News

Matty asked for news (outages, and anything he gives Lyra) on the channel.
Implemented on this branch: optional `news` array in tasks.json
({id, headline, detail, source, ts, priority high/normal, expires});
CH 98 ticker interleaves headlines high-first, MATTFLIX NEWS panel under the
tasks at 80x30 (ticker-only + header count on short screens), rotating
high-priority Mr. Whiskers lower-third (~12s), CH 99 MattFlix News segment.
Expired/malformed entries are hidden/skipped; absent news = old behaviour.
Verify: seed tasks.json with high+normal+expired+malformed news, confirm
ticker order, panel, lower-third rotation, CH 99 segment, expiry hiding,
and that removing `news` restores prior behaviour exactly. Schema contract:
TASKS-CHANNEL-SPEC.md. Lyra writes news via morning write, outage watch,
and ad-hoc chat items; Freebuff must not write real news/tasks data.
