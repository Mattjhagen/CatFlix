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
changing, pause/shuffle/speed, today's-tasks summary read from the same
`tasks.json`, troubleshooting, channel previews, coming-soon). Segments are
data-driven in `channels/info.py` (`SEGMENTS`). Only implemented features are
presented as available; Bluetooth pairing, remote battery, and QuickLaunch
triple-click are labelled **coming soon** until they actually ship.
