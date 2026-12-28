# MattFlix Daily Briefing — Appointments, Travel & Weather Contract (v2)

Status: **APPROVED by Matty Dec 24, 2026, with the additions in this v2;
implemented locally in `feature/catflix-consolidation` for review.**
Documented for ChatGPT and Freebuff. **Not deployed; no main merge or
physical console change without approval.** The implementation consumes
verified data already in private `tasks.json`/`weather.json`; live CalDAV
and live NWS fetching are not enabled in this milestone. Fictional examples
and synthetic tests only live in the public repository.

## Principles (unchanged from v1, preserved in full)

- Backward compatible: `tasks.json` and `tasks-state.json` contracts are
  preserved exactly. All additions are optional top-level arrays/fields;
  old MattFlix builds ignore unknown fields, new builds treat absence as
  "no appointments/news/weather".
- Private: calendar details and addresses live ONLY in the private
  `Mattjhagen/catflix-tasks` repo. Nothing personal ever goes in the public
  MattFlix repo, its README, GIFs, or sample data. All examples in this
  document are fictional. Never commit credentials, private departure
  coordinates, or personal data to the public repo.
- Never invent travel estimates. Distance/duration/departure appear only
  when a real routing source returned them for a verified destination
  address. Traffic appears only when the routing source genuinely provides
  live traffic.
- One automation: the existing daily briefing write (Lyra/Muse, ~7:48 AM
  America/Chicago) is the single daily job, expanded — never duplicated.
  Intraday rewrites are allowed for material changes (appointment moved,
  outage news, refreshed travel estimate, severe weather alert).
- **Muse (Lyra) remains the primary writer** of appointments and travel
  information. Direct calendar access (below) is a read-only fallback that
  fills gaps, never the source of truth.

## Appointments in tasks.json

```json
{
  "appointments": [
    {
      "id": "2027-01-05-dentist",
      "source": "muse",
      "title": "Dentist appointment",
      "start": "2027-01-05T10:00:00-06:00",
      "end": "2027-01-05T11:00:00-06:00",
      "location_name": "Example Dental Clinic",
      "address": "123 Example Ave, Omaha, NE 68102",
      "address_verified": true,
      "kind": "in_person",
      "arrival_buffer_min": 10,
      "travel": {
        "from_label": "Home",
        "distance_mi": 4.2,
        "duration_min": 13,
        "depart_by": "2027-01-05T09:37:00-06:00",
        "arrival_buffer_min": 10,
        "estimate_kind": "basic",
        "traffic": null,
        "routing_source": "OSRM (router.project-osrm.org)",
        "routed_at": "2027-01-05T07:48:00-06:00"
      },
      "reminders": [
        { "minutes_before_departure": 30 },
        { "minutes_before_departure": 15 },
        { "minutes_before_departure": 5 }
      ]
    },
    {
      "id": "caldav-9f2c41aa07b3",
      "source": "caldav",
      "title": "Community meeting",
      "start": "2027-01-05T18:00:00-06:00",
      "end": "2027-01-05T19:00:00-06:00",
      "location_name": "Example Community Hall",
      "address": null,
      "address_verified": false,
      "kind": "in_person",
      "travel": null
    },
    {
      "id": "2027-01-05-telehealth",
      "source": "muse",
      "title": "Telehealth visit",
      "start": "2027-01-05T13:00:00-06:00",
      "end": null,
      "location_name": "Video call",
      "address": null,
      "address_verified": false,
      "kind": "virtual",
      "travel": null
    }
  ]
}
```

### Field rules

- `id`: stable string, same convention as tasks. Required.
- `source`: `"muse"` (written by Lyra, primary) or `"caldav"` (read by
  MattFlix from the optional direct calendar fallback). Required in v2;
  absent means `"muse"` for backward compatibility.
- `title`, `start` (ISO 8601 with offset): required. `end` optional/null.
- `kind`: `in_person` | `virtual` | `phone` | `unknown`. Virtual/phone
  never get travel or departure reminders.
- `location_name`: display string, optional. `address`: full destination
  address or null. Addresses exist only in the private repo.
- `address_verified`: true only when the address came from a verified
  source (calendar event location confirmed, organizer update, or Matty).
  Unverified or ambiguous locations (e.g. conflicting calendar entries)
  get `travel: null` — no estimate. CalDAV-fallback entries are
  `address_verified: false` unless the location text is a complete postal
  address AND a routing source successfully geocodes/routes it; even then
  the entry stays `source: "caldav"` and Muse's version wins on dedup.
- `arrival_buffer_min`: optional per appointment, default **10** (preserved
  from v1). The travel object echoes the buffer actually used.
- `travel`: object or null. Present only when ALL of: kind is in_person,
  address_verified is true, and a routing source returned a route.
  - `from_label`: "Home" (Matty's approved departure location) or the
    previous appointment's `location_name` when appointments chain the same
    day with a feasible gap. The exact home address/coordinates are never
    written to tasks.json or committed anywhere; routing uses coordinates
    held by the writer (Lyra, or machine-local config for the fallback),
    display uses the label only.
  - `distance_mi`, `duration_min`: numbers from the routing source,
    rounded to 0.1 mi / whole minutes.
  - `depart_by`: start − duration − `arrival_buffer_min` (default 10).
    ISO 8601 with offset.
  - `estimate_kind`: **`"basic"`** or **`"traffic_aware"`** — required
    whenever travel is present.
    - `"basic"`: free-flow driving estimate from a non-traffic router
      (e.g. OSRM). `traffic` MUST be null. On-screen label:
      `OSRM basic estimate, no live traffic` (source name substituted).
    - `"traffic_aware"`: estimate from a source that genuinely provides
      live traffic. `traffic` is `{delay_min, summary}` from that source
      only, and `duration_min` is the traffic-adjusted duration.
      On-screen label: `live traffic`.
    - A basic estimate must never be presented as traffic-aware, and
      traffic data must never be fabricated, inferred, or carried over
      from a different source or time.
  - `routing_source`: human-readable source name. `routed_at`: when the
    estimate was computed. Estimates are labelled with source, kind, and
    timestamp on screen; stale estimates (>3h before departure for
    same-day travel) should be refreshed by an intraday rewrite when Lyra
    is active, else shown with their timestamp.
- `reminders`: optional array of `{minutes_before_departure}`. Default when
  travel exists and the field is absent: **30, 15, and 5 minutes before
  `depart_by`**. An empty array disables reminders for that appointment.
  No travel → no departure reminders, ever.
- Sorting: appointments by `start`. Past appointments (end or start+1h
  before now) may be dropped by the writer; the reader hides past ones.
- Malformed entries are skipped by the reader, never fatal — same rule as
  news.

## Deduplication: Muse vs direct calendar

Both sources may describe the same real appointment. Rules:

- **Dedup key:** normalized title + start-time window + normalized
  location. Normalization: lowercase, collapse whitespace, strip
  punctuation and common prefixes ("appointment:", "appt"). Start times
  match if within **15 minutes** of each other. Location matches if either
  side is empty, or normalized location_name/address share a significant
  token sequence (street number + first street-name token, or identical
  normalized name).
- **Precedence:** on a dedup match, the `source: "muse"` entry wins
  entirely (title, address, verification, travel, reminders). The CalDAV
  entry is suppressed, not merged field-by-field — Muse's entry is the
  curated one. CalDAV entries with no Muse match fill gaps and display
  normally.
- **Stable CalDAV ids:** `caldav-` + first 12 hex chars of SHA-256 over
  `normalized_title|start_iso|normalized_location`. Deterministic across
  restarts and machines; never derived from credentials or calendar URLs.
- Dedup runs in the reader at display time (so it works even when the
  fallback is the only live source) and Muse additionally avoids writing
  duplicates it already knows about. Displayed count reflects post-dedup.

## Optional direct iCloud CalDAV fallback (Freebuff implements)

- Matty may configure credentials on Kali at
  `~/.config/catflix/calendar.env`. The file is machine-local, created by
  Matty, never committed, never copied into the repo, never logged,
  printed, echoed in errors, or included in diagnostics/screenshots.
- Access is **read-only**: fetch today's (+ tomorrow preview) events only.
  No writes, no deletes, no calendar modification of any kind.
- MattFlix must work fully without the file: absent/unreadable/invalid
  credentials = fallback silently disabled, Muse-written data only, no
  error screen, at most a discreet sync-note in the ticker.
- Fallback events become `source: "caldav"` appointments in memory only.
  They are NOT written back into the private repo by MattFlix (Muse remains
  primary writer); they exist to cover gaps when Muse's write is stale or
  an event was added after the morning write.
- Credential handling: read env file at startup/refresh, keep values in
  memory only, redact from all logs and exception messages, file
  permissions expected 600 (warn in ticker sync-note if world-readable,
  without printing contents).
- Network use is optional and bounded: short timeout, cached results,
  offline = last cached fallback set with stale labelling, never blocks
  the UI or the cats' channels.

## Privacy mode

Optional, off by default. Enabled by env `CATFLIX_PRIVACY=1` or a
`"privacy_mode": true` field in a machine-local settings file
(`~/.config/catflix/settings.json`) — machine-local so the household
display choice never travels with the data repo.

When on, household-visible displays (CH 98, CH 99, guide previews) hide:

- Appointment titles → `Appointment 10:00 AM` (start time only).
- Location names and full addresses → hidden entirely, or area-only if a
  coarse area is available without identifying the venue
  (e.g. `Omaha`); never street address, never venue name.
- Travel still shows: distance, duration, depart-by, estimate kind,
  reminders — the useful logistics without the identifying details.
- Tasks and news are unaffected (Matty approved full task text for the
  household); privacy mode scopes to appointments only unless Matty later
  specifies otherwise.
- Reminder banners in privacy mode read `Leave in 15 minutes` with no
  title or destination.

## Departure reminders (30 / 15 / 5)

- Derived from `travel.depart_by` minus each `reminders` offset
  (default 30/15/5). Only for appointments with verified travel.
- Display: at each threshold, a banner/lower-third on CH 98
  (`LEAVE IN 15 MIN — Dentist appointment, depart 9:37 AM`) and a ticker
  takeover item until departure time passes; CH 99 shows the banner over
  the current segment. Escalation: 30 = ticker + lower-third once,
  15 = persistent lower-third, 5 = persistent banner. After `depart_by`,
  banner clears (appointment remains in list until past).
- Optional audible bell: config `CATFLIX_REMINDER_BELL=1`, **off by
  default** (cats). Single terminal bell per threshold, never repeated
  strobing/flashing visuals.
- Privacy mode substitutions apply to reminder text (above).
- Reminders are computed by the reader from depart_by; no separate
  scheduling service, works offline from cached tasks.json.

## Weather contract (separate, National Weather Service)

**Decision: separate `weather.json` in the private tasks repo**, not a
tasks.json object. Justification: weather updates on a different cadence
(hourly/alerts) than the daily briefing; a separate file lets either writer
refresh weather intraday without rewriting tasks/appointments (no merge
conflicts with check-off state or briefing edits), keeps tasks.json stable
for old readers, and lets MattFlix cache/label staleness independently.
Backward compatible: absent weather.json = no weather display, exactly
today's behaviour.

```json
{
  "generated_at": "2027-01-05T07:48:00-06:00",
  "source": "National Weather Service (api.weather.gov)",
  "zone_label": "Omaha, NE",
  "current": {
    "temp_f": 28,
    "conditions": "Light snow",
    "wind": "NW 15 mph",
    "observed_at": "2027-01-05T07:35:00-06:00",
    "station": "KOMA"
  },
  "today": { "high_f": 34, "low_f": 19, "precip_chance_pct": 60, "summary": "Snow showers likely" },
  "tomorrow": { "high_f": 38, "low_f": 22, "precip_chance_pct": 20, "summary": "Partly sunny" },
  "alerts": [
    {
      "id": "nws-2027-01-05-winter-weather-advisory",
      "event": "Winter Weather Advisory",
      "headline": "Winter Weather Advisory until 6 PM CST",
      "severity": "moderate",
      "expires": "2027-01-05T18:00:00-06:00"
    }
  ]
}
```

Rules:

- Source is the National Weather Service API (`api.weather.gov`): no API
  key, but a descriptive `User-Agent` header is required by NWS. Respect
  NWS caching headers; poll at most hourly, alerts on the same cadence.
- **Writer:** Lyra primary (morning write + intraday for alerts/material
  changes), same private repo. Freebuff may implement an optional local
  fetch fallback on Kali (machine-local config for gridpoint/zone) that
  refreshes the local cache only — it must not fight Lyra's file: if
  weather.json in the repo is fresher than the local cache, repo wins.
- **Privacy:** only forecast zone / gridpoint / station identifiers and a
  coarse `zone_label` (city-level) are stored. Exact home coordinates live
  only in machine-local config, never in either repo. Public repo samples
  are fictional.
- **Staleness:** display shows `observed_at`/`generated_at`; data older
  than 3 hours is labelled `weather as of <time>` in the ticker; alerts
  past `expires` never display. Offline = cached with stale label, never
  fabricated conditions.
- **Display:** CH 98 header gains current temp/conditions; ticker gains
  today hi/lo + precip chance and any active alert headline (high
  priority treatment); CH 99 gains a short weather line in the schedule or
  news segment. Alert display never strobes.
- Malformed weather.json = no weather display, never fatal.

## Display summary (CH 98 / CH 99)

- CH 98: "UP NEXT" line under the header (time, title or privacy
  substitution, and when travel exists
  `leave 9:37 AM · 4.2 mi · 13 min · OSRM basic estimate, no live traffic · routed 7:48 AM`).
  Appointment panel when space allows (same responsive rules as news;
  ticker-only on short screens). Ticker: `NEXT: <time> <title>`, inside
  2 hours of departure `LEAVE BY <time>`, reminder takeovers per above,
  weather items per weather contract.
- CH 99: "Today's Schedule" segment after Today's Tasks, before MattFlix
  News; "No appointments today" when empty. Loop retimed to stay
  ~5 minutes.
- Full address on screen only if Matty opts in AND privacy mode is off
  (default: location name only).

## Writer responsibilities (Lyra, existing daily automation expanded)

1. Read check-offs, build tasks + news as today.
2. Read Matty's calendar for today (+ tomorrow preview). Resolve conflicts
   conservatively: conflicting entries listed `address_verified: false`,
   `travel: null`, flagged. Write `source: "muse"` appointments.
3. Route verified in-person destinations from Home or previous
   appointment; record estimate_kind, source, timestamp; traffic only
   when genuinely returned by a traffic-aware source.
4. Write weather.json from NWS (morning + intraday alerts).
5. Commit tasks.json (+ weather.json when changed) to the private repo.
   Intraday rewrites for material changes only.
6. Never write calendar data, addresses, coordinates, or credentials
   anywhere except the private repo (addresses) or machine-local config
   (coordinates/credentials) as specified.

## Freebuff implementation checklist (only after revised contract agreed)

1. Reader: optional `appointments` parsing, skip-malformed, past hiding,
   dedup (key/precedence/stable CalDAV ids), privacy mode, estimate_kind
   labelling, reminders 30/15/5 with banner escalation + optional bell
   off by default, UP NEXT/panel/ticker, CH 99 schedule segment;
   80x30 + ASCII verified.
2. CalDAV fallback: read-only, env-file credentials never exposed,
   absent = silently disabled, in-memory only, bounded network, cached.
3. Weather: weather.json reader + staleness/alert expiry; optional local
   NWS fetch fallback with User-Agent, hourly max, repo-fresher-wins.
4. Tests: parsing valid/absent/malformed, dedup match/non-match/precedence,
   privacy substitutions, estimate_kind labels + traffic rules, reminder
   thresholds, travel-null cases, weather staleness/alert expiry, ticker
   content, segment presence.
5. Update TASKS-CHANNEL-SPEC.md, README, tasks.json.example +
   weather.json.example (fictional only), handoff docs.
6. Constraints unchanged: stdlib only, offline-capable runtime, shuffle
   exclusion, no merge to main without Matty's approval, no R510 changes,
   no credentials/coordinates/personal data in the public repo, Muse
   remains primary writer.
