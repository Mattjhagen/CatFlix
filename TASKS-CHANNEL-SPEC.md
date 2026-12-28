# MattFlix CH 97 / CH 98 / CH 99 — Daily Briefing, Dashboard and Information Contract

The contract between **Lyra** (Muse, writes the daily list, appointments,
travel and weather), **MattFlix** (CH 97 broadcasts the briefing, CH 98 shows
the interactive dashboard and Matty checks items off, CH 99 explains the
service) and the **private companion repositories** that carry the data.

Status: consolidated in `feature/catflix-consolidation` on top of v2.2.
Nothing is deployed or merged to `main`; physical deployment still requires
approval.

- Private tasks repo: <https://github.com/Mattjhagen/catflix-tasks.git>
  (SSH clone URL: `git@github.com:Mattjhagen/catflix-tasks.git`)
- The MattFlix repo is public. **Tasks never go in it.** Only
  `tasks.json.example` (fictional sample data) lives there.
- On the MattFlix machine the tasks repo is cloned to
  `~/.local/share/catflix-tasks` (override: `CATFLIX_TASKS_REPO`, or point
  `CATFLIX_TASKS_FILE` at a specific `tasks.json`).

## Files in the private repo

### `tasks.json` — written by Lyra each morning, read by MattFlix

```json
{
  "date": "Tuesday, January 5, 2027",
  "generated_at": "2027-01-05T07:48:00-06:00",
  "tasks": [
    {
      "id": "2027-01-05-fi-payment",
      "title": "Fix Google Fi payment (fictional sample)",
      "detail": "Card declined; service on hold after today",
      "due": "by Jan 5",
      "priority": "high",
      "done": false
    }
  ],
  "tomorrow": [
    { "title": "Fly.io payment deadline" }
  ],
  "news": [
    {
      "id": "2027-01-05-example-outage",
      "headline": "Example: county systems restoring after outage (fictional)",
      "detail": "Online payments resumed; some services still limited",
      "source": "Example Wire",
      "url": "https://example.invalid/news/outage",
      "published_at": "2027-01-05T07:00:00-06:00",
      "ts": "2027-01-05T07:00:00-06:00",
      "priority": "high",
      "primary": true,
      "expires": "2027-01-09"
    }
  ],
  "appointments": [
    {
      "id": "2027-01-05-example-dentist",
      "source": "muse",
      "title": "Example dentist appointment (fictional)",
      "start": "2027-01-05T10:00:00-06:00",
      "end": "2027-01-05T11:00:00-06:00",
      "location_name": "Example Dental Clinic",
      "address": "123 Example Ave, Example City, NE 00000",
      "address_verified": true,
      "kind": "in_person",
      "arrival_buffer_min": 10,
      "travel": {
        "from_label": "Home",
        "distance_mi": 4.2,
        "duration_min": 13,
        "depart_by": "2027-01-05T09:37:00-06:00",
        "estimate_kind": "basic",
        "traffic": null,
        "routing_source": "OSRM (router.project-osrm.org) - fictional sample",
        "routed_at": "2027-01-05T07:48:00-06:00"
      },
      "reminders": [
        {"minutes_before_departure": 30},
        {"minutes_before_departure": 15},
        {"minutes_before_departure": 5}
      ]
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
| `news[].source` | no | Provenance shown after the headline (`Example Wire`). Required when private editorial controls validate. |
| `news[].url` | no | Public source URL. Required by the validated editorial controls; entries without a valid public http(s) URL are rejected in controlled mode. |
| `news[].published_at` | no | Offset-aware ISO publication timestamp. Used for freshness and dedupe when controls validate; `ts` is accepted as a fallback legacy timestamp. |
| `news[].primary` / `corroborated` | no | Optional booleans used only to prefer primary or corroborated reporting locally; never fabricated. |
| `news[].ts` | no | ISO 8601 timestamp; newer sorts first within a priority band. Preserved for backward compatibility. |
| `news[].priority` | no | `high` or `normal` (default). High sorts first, gets `!`, ticker `NEWS:` label, and the rotating Mr. Whiskers lower-third on CH 98. |
| `news[].expires` | no | ISO date (visible through that whole day) or datetime (hidden from that moment). Expired items never display. |

**Who writes news:** Lyra, in the same `tasks.json`. Sources: the morning
write, the Omaha outage watch (material changes), and ad-hoc items Matty
gives Lyra in chat ("put that on the channel"). Lyra may rewrite
`tasks.json` intraday to add/update/expire news; ids stay stable so updates
replace rather than duplicate. Display: CH 98 ticker (interleaved after the
task count, high first, max 5 + "+N more"), a MATTFLIX NEWS panel under the
tasks when the screen is tall enough (80x30 included; short screens are
ticker-only with a headline count in the header), a rotating high-priority
lower-third (~12s each), and a MattFlix News segment in the CH 99 loop
("No news is good news" when empty).

Order tasks as they should be read top to bottom (most important first).
Keep the list honest: only real, current items — never invent tasks.

### `tasks-state.json` — written by MattFlix, read by Lyra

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
- MattFlix writes this file atomically, then best-effort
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
2. **On the TV (MattFlix):** CH 98 runs `git pull --ff-only` when the channel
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

## CH 97 Daily Briefing and CH 98 dashboard

- **CH 97** is `channels/dailybrief.py` (key `dailybrief`, station `BRF`). It
  rotates four segments — priorities, appointments/travel, five-day weather
  and headlines — with animated presenters Mittens and Barometer Bea,
  speech bubbles, ticker, reminder/alert lower-third, `R` reload and an
  animated guide preview. All values come from the same private files as
  CH 98; missing, malformed or stale states are labelled explicitly.
- **CH 98** is `channels/tasks.py` (key `tasks`, station `TASK`). It keeps
  checkboxes and persistent `tasks-state.json` state, and adds `UP NEXT`,
  departure reminders, verified travel, weather, an appointments panel on
  taller screens and sourced news. It reloads on open, hourly/pull callback
  and `R`.
- **CH 99** is `channels/customer_info.py` (key `customerinfo`, station
  `INFO`). The legacy Muse `channels/info.py` remains in the repository but
  is unregistered; direct tests import it as legacy history.
- Shared readers in `briefing.py` never invent travel times, traffic,
  forecasts or alerts. A basic route is labelled `OSRM basic estimate, no
  live traffic`; traffic-aware routing appears only with real traffic.
  Weather stale beyond 3 hours is labelled; expired alerts are hidden.

## Personalized news controls (local, read-only)

`insights.py` reads the private `catflix-insights` checkout when configured
(`CATFLIX_INSIGHTS_DIR`, default `~/.local/share/catflix-insights`;
`CATFLIX_INSIGHTS_DISABLED=1` disables it). All three JSON files are strictly
validated with the standard library: exact keys, schema version, source
filename/source ID, dates, duplicate IDs, approvals, UTC expiry, exclusions,
revocations across sources, all mandatory privacy exclusions and
sensitive-topic defenses. Only approved, unexpired, unrevoked, privacy-safe
topics from allowed sources rank already-retrieved public stories locally.
Topic dedup prevents double weight. At most
`floor(total_stories * max_personalized_fraction)` stories, never more than
half even on one story, are selected primarily for matching insights.
Controlled news requires a valid public URL, provenance, offset-aware
published timestamp within `max_age_hours`, and removes duplicate coverage
while preferring primary/corroborated reporting. Missing, malformed or
disabled controls fail closed to unpersonalized news. The reader never
performs network I/O, writes files, exports conversations, sends profiles
to external AI/search, or shows private topics/reasons on screen, logs,
GIFs or public docs.

## Appointments, travel & weather (contract v2 — implemented locally, not deployed)

Full contract: `BRIEFING-SCHEMA-PROPOSAL.md` v2 (approved by Matty
Dec 24, 2026). Implemented in this consolidation branch; **no deployment or
main merge without approval**. Consolidated handoff:
`CHATGPT-HANDOFF-LATEST.md`.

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
  in-memory only, never written back by MattFlix. **Not implemented in this
  milestone:** `briefing.py` consumes verified appointments already present
  in private `tasks.json` and fails closed when absent; live CalDAV network
  fetching requires separate approval.
- Privacy mode (`CATFLIX_PRIVACY=1` or machine-local settings): hides
  appointment titles (`Appointment 10:00 AM`) and location/address;
  travel/depart-by/reminders still show; tasks/news unaffected.
- Weather: separate `weather.json` in the private repo (different update
  cadence; avoids briefing merge conflicts), National Weather Service
  `api.weather.gov` (no key, User-Agent required, hourly max). Lyra
  primary writer; optional local fetch fallback, repo-fresher-wins.
  Zone/gridpoint/station + city-level label only — exact coordinates stay
  machine-local. Stale (>3h) labelled; expired alerts never display.
  `weather.json` adds an optional `forecast[]` list of up to five days;
  missing days are shown as unavailable. **Not implemented in this
  milestone:** live NWS network fetching; `briefing.py` reads verified
  `weather.json` data and shows `WEATHER UNAVAILABLE` when missing or
  malformed.
- One daily automation (Lyra ~7:48 AM America/Chicago), expanded, never
  duplicated; intraday rewrites for material changes. Never commit
  credentials, private departure coordinates, or personal data to the
  public MattFlix repo.
