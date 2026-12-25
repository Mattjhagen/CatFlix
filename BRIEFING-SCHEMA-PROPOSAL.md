# CatFlix Daily Briefing — Appointments & Travel Schema Proposal

Status: PROPOSAL for Matty's approval (Dec 24, 2026). Documented for ChatGPT and Freebuff before deploying changes. No code changes ship from this document alone.

## Principles

- Backward compatible: `tasks.json` and `tasks-state.json` contracts are preserved exactly. All additions are optional top-level arrays/fields; old CatFlix builds ignore unknown fields, new builds treat absence as "no appointments/news".
- Private: calendar details and addresses live ONLY in the private `Mattjhagen/catflix-tasks` repo. Nothing personal ever goes in the public CatFlix repo, its README, GIFs, or sample data (samples use fictional places).
- Never invent travel estimates. Distance/duration/departure appear only when a real routing source returned them for a verified destination address. Traffic appears only when the routing source genuinely provides live traffic.
- One automation: the existing daily briefing write (Lyra, ~7:48 AM America/Chicago) is expanded. No duplicate daily job.

## Proposed additions to tasks.json

```json
{
  "appointments": [
    {
      "id": "2026-12-30-clinic-zoom",
      "title": "Clinic appointment",
      "start": "2026-12-30T10:00:00-06:00",
      "end": "2026-12-30T11:00:00-06:00",
      "location_name": "Omaha Insomnia & Psychiatric Services",
      "address": "13917 Gold Cir, Omaha, NE 68144",
      "address_verified": true,
      "kind": "in_person",
      "travel": {
        "from_label": "Home",
        "distance_mi": 12.4,
        "duration_min": 24,
        "depart_by": "2026-12-30T09:26:00-06:00",
        "arrival_buffer_min": 10,
        "traffic": null,
        "routing_source": "OSRM (router.project-osrm.org)",
        "routed_at": "2026-12-30T07:48:00-06:00"
      }
    },
    {
      "id": "2026-12-27-worship",
      "title": "Worship Service",
      "start": "2026-12-27T10:00:00-06:00",
      "end": "2026-12-27T11:30:00-06:00",
      "location_name": "8333 Fort St, Omaha",
      "address": null,
      "address_verified": false,
      "kind": "in_person",
      "travel": null
    },
    {
      "id": "2026-12-30-telehealth",
      "title": "Telehealth visit",
      "start": "2026-12-30T13:00:00-06:00",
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
- `title`, `start` (ISO 8601 with offset): required. `end` optional/null.
- `kind`: `in_person` | `virtual` | `phone` | `unknown`. Virtual/phone never get travel.
- `location_name`: display string, optional. `address`: full destination address or null. Addresses exist only in the private repo.
- `address_verified`: true only when the address came from a verified source (calendar event location confirmed, organizer update, or Matty). Unverified or ambiguous locations (e.g. conflicting calendar entries) get `travel: null` — no estimate.
- `travel`: object or null. Present only when ALL of: kind is in_person, address_verified is true, and a routing source returned a route.
  - `from_label`: "Home" (Matty's approved departure location) or the previous appointment's `location_name` when appointments chain the same day with a feasible gap. The exact home address is never written to tasks.json; routing uses coordinates held by Lyra, display uses the label.
  - `distance_mi`, `duration_min`: numbers from the routing source, rounded to 0.1 mi / whole minutes.
  - `depart_by`: start − duration − `arrival_buffer_min` (default 10). ISO 8601 with offset.
  - `traffic`: null unless the source provides live traffic; when present: `{delay_min, summary}` from that source only.
  - `routing_source`: human-readable source name. `routed_at`: when the estimate was computed. Estimates are labelled with both on screen; stale estimates (>3h before departure for same-day travel) should be refreshed by an intraday rewrite when Lyra is active, else shown with their timestamp.
- Sorting: appointments by `start`. Past appointments (end or start+1h before now) may be dropped by the writer; the reader hides past ones.
- Malformed entries are skipped by the reader, never fatal — same rule as news.

## Display proposal (CH 98 / CH 99)

- CH 98: an "UP NEXT" line under the header for the next appointment: time, title, and when travel exists `leave 9:26 AM · 12.4 mi · 24 min (OSRM 7:48 AM)`. Full appointment list panel when space allows (same responsive rules as the news panel; ticker-only on short screens). Ticker gains `NEXT: <time> <title>` and, inside 2 hours of departure, `LEAVE BY <time>`.
- CH 99: "Today's Schedule" segment after Today's Tasks, before CatFlix News: appointments with travel lines; "No appointments today" when empty. Loop retimed to stay ~5 minutes.
- Privacy on screen: location_name shown; full address shown only if Matty opts in (default: name only, since the monitor is household-visible but guests happen).

## Writer responsibilities (Lyra, existing daily automation expanded)

1. Read check-offs, build tasks + news as today.
2. Read Matty's calendar for today (+ tomorrow preview): title, start/end, location. Resolve conflicts conservatively: conflicting entries are listed with `address_verified: false` and no travel, flagged in detail.
3. For verified in-person destinations, route from Home or previous appointment; record source + timestamp; traffic only if genuinely returned.
4. Commit one tasks.json. Intraday rewrites allowed for material changes (appointment moved, outage news, refreshed travel estimate).
5. Never write calendar data, addresses, or routing origins anywhere except the private repo.

## Freebuff implementation checklist (after Matty approves)

1. Reader: parse optional `appointments` with the skip-malformed rule; expiry/past hiding; UP NEXT line, panel, ticker items, CH 99 schedule segment; 80x30 + ASCII verified.
2. Tests: parsing valid/absent/malformed, travel null cases, depart-by display, past hiding, ticker content, segment presence.
3. Update TASKS-CHANNEL-SPEC.md, README, tasks.json.example (fictional sample only), MASTER-PROMPT-FREEBUFF.md, CHATGPT-HANDOFF-FREEBUFF.md.
4. Constraints unchanged: stdlib only, offline runtime, shuffle exclusion, no merge to main without approval, no R510 changes, no credentials, personal data only in private repo.
