# CatFlix CH 98 / CH 99 — Tasks Channel Contract

The contract between **Lyra** (Muse, writes the daily list), **CatFlix**
(CH 98 displays it, Matty checks items off), and the **private companion
repository** that carries the data both ways.

- Private tasks repo: <https://github.com/Mattjhagen/catflix-tasks.git>
  (SSH clone URL: `git@github.com:Mattjhagen/catflix-tasks.git`)
- The CatFlix repo is public. **Tasks never go in it.** Only
  `tasks.json.example` (fictional sample data) lives there.
- On the CatFlix machine the tasks repo is cloned to
  `~/.local/share/catflix-tasks` (override: `CATFLIX_TASKS_REPO`, or point
  `CATFLIX_TASKS_FILE` at a specific `tasks.json`).

## Files in the private repo

### `tasks.json` — written by Lyra each morning, read by CatFlix

```json
{
  "date": "Thursday, December 25, 2026",
  "generated_at": "2026-12-25T07:00:00-06:00",
  "tasks": [
    {
      "id": "2026-12-25-fi-payment",
      "title": "Fix Google Fi payment",
      "detail": "Card declined; service on hold after today",
      "due": "by Dec 25",
      "priority": "high",
      "done": false
    }
  ],
  "tomorrow": [
    { "title": "Fly.io payment deadline" }
  ],
  "news": [
    {
      "id": "2026-12-24-dotcomm-outage",
      "headline": "Douglas County systems still restoring after ransomware",
      "detail": "Online tax payments resumed; new vehicle registration still unavailable",
      "source": "Omaha outage watch",
      "ts": "2026-12-24T15:00:00-06:00",
      "priority": "high",
      "expires": "2026-12-29"
    }
  ]
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `date` | yes | Human-readable day, shown in the header and ticker. |
| `generated_at` | yes | ISO 8601 with offset. |
| `tasks[].id` | yes | **Stable string.** Date-prefixed slug recommended (`2026-12-25-fi-payment`). Never reuse an id for a different task; check-off state is keyed by it. If a task carries over to the next day, keep the same id so an existing check-off still applies. |
| `tasks[].title` | yes | One line, full text (household display, no redaction). |
| `tasks[].detail` | no | Second line: context, phone number, amount, etc. |
| `tasks[].due` | no | Short due label shown before the detail (`10:00 AM`, `by Dec 31`). |
| `tasks[].priority` | no | `high`/`urgent` gets a `!` marker; anything else is plain. |
| `tasks[].done` | no | Lyra may pre-mark items already known done. Local check-off state overrides this both ways. |
| `tomorrow[]` | no | Preview titles for the ticker (`{"title": ...}` or plain strings). |
| `news[]` | no | Headlines (outages, deadlines, anything Matty asked Lyra to watch). Absent = no news, exactly the old behaviour. |
| `news[].id` | yes | Stable string, date-prefixed slug recommended. |
| `news[].headline` | yes | One line. Entries without a headline (or non-objects) are skipped, never fatal. |
| `news[].detail` | no | Second line shown in the CH 99 news segment. |
| `news[].source` | no | Attribution shown after the headline (`Omaha outage watch`). |
| `news[].ts` | no | ISO 8601 timestamp; newer sorts first within a priority band. |
| `news[].priority` | no | `high` or `normal` (default). High sorts first, gets `!`, ticker `NEWS:` label, and the rotating Mr. Whiskers lower-third on CH 98. |
| `news[].expires` | no | ISO date (visible through that whole day) or datetime (hidden from that moment). Expired items never display. |

**Who writes news:** Lyra, in the same `tasks.json`. Sources: the morning
write, the Omaha outage watch (material changes), and ad-hoc items Matty
gives Lyra in chat ("put that on the channel"). Lyra may rewrite
`tasks.json` intraday to add/update/expire news; ids stay stable so updates
replace rather than duplicate. Display: CH 98 ticker (interleaved after the
task count, high first, max 5 + "+N more"), a CATFLIX NEWS panel under the
tasks when the screen is tall enough (80x30 included; short screens are
ticker-only with a headline count in the header), a rotating high-priority
lower-third (~12s each), and a CatFlix News segment in the CH 99 loop
("No news is good news" when empty).

Order tasks as they should be read top to bottom (most important first).
Keep the list honest: only real, current items — never invent tasks.

### `tasks-state.json` — written by CatFlix, read by Lyra

```json
{
  "version": 1,
  "updated_at": "2026-12-25T15:04:05+00:00",
  "checked":   { "2026-12-25-fi-payment": "2026-12-25T15:04:05+00:00" },
  "unchecked": { "2026-12-25-clinic-confirm": "2026-12-25T15:06:40+00:00" }
}
```

- `checked[id]` = Matty checked it off on the TV at that UTC time.
- `unchecked[id]` = Matty deliberately unchecked it (overrides `done: true`).
- CatFlix writes this file atomically, then best-effort
  `git add tasks-state.json && git commit && git push` in the background.
  Offline or auth failure keeps the local file and retries on the next
  toggle or `R` refresh. The UI never blocks on git.

## Daily flow

1. **Morning (Lyra):** build today's list from tracked items, deadlines,
   appointments, and needs-you items (same source as the Muse Dash).
   Read `tasks-state.json` first: anything checked since yesterday is done —
   close the loop on those tracked items and do not re-list them as open.
   Commit the new `tasks.json` to `catflix-tasks` (message like
   `Tasks for 2026-12-25`). Lyra needs the Muse GitHub App granted access
   to the `catflix-tasks` repository to do this.
2. **On the TV (CatFlix):** CH 98 runs `git pull --ff-only` when the channel
   opens, hourly while open, and on `R`. Silent failure = show the cached
   list; the header shows when it was last loaded.
3. **Check-off (Matty):** ↑/↓ (or `j`/`k`, or remote top/bottom) moves the
   highlight; Enter/Space (remote middle) toggles. State is saved locally
   immediately and pushed in the background.
4. **Read-back (Lyra):** on the next pass, pull `tasks-state.json`; treat
   `checked` ids as completed by Matty, stop reminding about them, and
   reflect them in the next morning's list.

## Failure behaviour (by design)

- Missing `tasks.json` → friendly setup screen naming the expected path.
- Malformed JSON → friendly error screen; Lyra repairs on next write.
- Empty task list → "ALL CLEAR TODAY" screen.
- No git / no network / push rejected → local cache + local state, sync
  retried later. Nothing crashes, nothing blocks.
- `CATFLIX_TASKS_NO_GIT=1` disables all git work (tests, offline demos).

## CH 99

The Customer Information Network loops ~5 minutes of original help segments
(welcome, Spotlight remote with per-button highlight, guide, channel
changing, pause/shuffle/speed, today's-tasks summary and CatFlix News segment read from the same
`tasks.json`, troubleshooting, channel previews, coming-soon). Segments are
data-driven in `channels/info.py` (`SEGMENTS`). Only implemented features are
presented as available; Bluetooth pairing, remote battery, and QuickLaunch
triple-click are labelled **coming soon** until they actually ship.

## Appointments, travel & weather (contract v2 — approved, not yet deployed)

Full contract: `BRIEFING-SCHEMA-PROPOSAL.md` v2 (approved by Matty
Dec 24, 2026). **Do not deploy until the revised contract is agreed.**
Consolidated handoff: `CONSOLIDATED-HANDOFF-CHATGPT-FREEBUFF.md`.

Summary:

- Optional `appointments[]` in `tasks.json` (backward compatible; absent =
  none). Each entry: stable `id`, `source` (`"muse"` primary writer, or
  `"caldav"` read-only fallback), `title`, `start`/`end` ISO with offset,
  `location_name`, `address` (private repo only), `address_verified`,
  `kind`, optional `arrival_buffer_min` (default 10), optional `travel`,
  optional `reminders`.
- `travel` only for in-person + verified address + real routing result:
  `from_label` (never coordinates/address of home), `distance_mi`,
  `duration_min`, `depart_by` (start − duration − buffer),
  `estimate_kind` `"basic"` (e.g. OSRM, `traffic: null`, labelled
  "basic estimate, no live traffic") vs `"traffic_aware"` (genuine live
  traffic only, labelled "live traffic"), `routing_source`, `routed_at`.
  Never invent estimates or traffic.
- Departure reminders default 30/15/5 minutes before `depart_by`
  (banner/lower-third/ticker escalation; optional bell
  `CATFLIX_REMINDER_BELL=1`, off by default; none without verified travel).
- Dedup Muse vs CalDAV: key = normalized title + start within 15 min +
  normalized location; Muse entry wins entirely, CalDAV fills gaps;
  CalDAV ids are `caldav-<12 hex of SHA-256(normalized title|start|location)>`.
- Optional iCloud CalDAV fallback: credentials machine-local at
  `~/.config/catflix/calendar.env`, read-only, never logged/printed/
  committed; absent = silently disabled; fallback appointments are
  in-memory only, never written back by CatFlix.
- Privacy mode (`CATFLIX_PRIVACY=1` or machine-local settings): hides
  appointment titles (`Appointment 10:00 AM`) and location/address;
  travel/depart-by/reminders still show; tasks/news unaffected.
- Weather: separate `weather.json` in the private repo (different update
  cadence; avoids briefing merge conflicts), National Weather Service
  `api.weather.gov` (no key, User-Agent required, hourly max). Lyra
  primary writer; optional local fetch fallback, repo-fresher-wins.
  Zone/gridpoint/station + city-level label only — exact coordinates stay
  machine-local. Stale (>3h) labelled; expired alerts never display.
- One daily automation (Lyra ~7:48 AM America/Chicago), expanded, never
  duplicated; intraday rewrites for material changes. Never commit
  credentials, private departure coordinates, or personal data to the
  public CatFlix repo.
