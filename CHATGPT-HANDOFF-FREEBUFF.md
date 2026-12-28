# MattFlix CH98/CH99 — Handoff for ChatGPT → Freebuff

> **Update Dec 24, 2026:** Superseded by
> `CONSOLIDATED-HANDOFF-CHATGPT-FREEBUFF.md` in this repo, which covers
> everything below plus MattFlix News and the approved
> appointments/travel/weather contract v2 (`BRIEFING-SCHEMA-PROPOSAL.md`).
> Use the consolidated handoff; do not deploy the v2 contract until it is
> agreed.

Paste everything below the line into ChatGPT. It tells ChatGPT what was already built (by Lyra/Muse, Dec 24, 2026) and gives it the exact build/verification instructions to pass on to Freebuff. Freebuff's job is NOT to rebuild from scratch — it is to pull the finished branch, verify it on the real machine, fill the two gaps, and report back.

---

You are coordinating a build handoff for my project MattFlix. Read this entire brief, then produce the exact instructions I should give Freebuff (my terminal coding agent) to finish and verify the work. Do not redesign anything. Do not invent features. Where this brief says something is done, treat it as done and have Freebuff verify it rather than redo it.

## The project

MattFlix (github.com/Mattjhagen/CatFlix) is a terminal cat TV: Python 3 + curses, standard library only, no network at runtime. 17 entertainment channels (CH 01-17), CH 00 reserved for a VulnWatch dashboard gateway, scrollable animated guide, two-digit channel selection, shuffle mode (non-numbered, rotates CH 01-17 only). It runs on my Kali mini PC; the cats watch the server monitors. A nested v2 implementation exists at ~/CatFlix/CatFlix (ignored by the outer repo) with Bluetooth/QuickLaunch/battery work — do not modify it.

## What was already built (Dec 24, 2026, by Lyra/Muse)

Branch: `feature/ch98-ch99-tasks-info` on github.com/Mattjhagen/CatFlix, pushed and verified. 100 tests pass (11 new). Not merged to main. R510 production services untouched.

### CH 98 · Daily Tasks (channels/tasks.py)
- Mr. Whiskers (animated feline presenter) presents my daily task list: deep blue background, golden-yellow headings, white text, checkbox rows with detail + due lines, gold highlight bar, paw-stamp animation on check-off, scrolling ticker (date, done count, tomorrow preview).
- Controls: Up/Down + j/k move highlight, Enter/Space toggle done, R refresh. On CH 98 arrows move the highlight instead of stepping channels; leave via guide (Left/Right) or typing a channel number. Footer says so.
- Data: reads tasks.json from, in order: $CATFLIX_TASKS_FILE, $CATFLIX_TASKS_REPO/tasks.json (default repo dir ~/.local/share/catflix-tasks), ~/.config/catflix/tasks.json, ./tasks.json.
- Git sync with the PRIVATE repo github.com/Mattjhagen/catflix-tasks (already created, already cloned on Kali at ~/.local/share/catflix-tasks, HTTPS + classic PAT stored via git credential helper — do not touch credentials): git pull --ff-only on channel open, hourly, and on R, in a background thread with timeout; silent failure shows cached list with last-updated time. On toggle: atomic tasks-state.json write, then best-effort background git add/commit/push ("MattFlix check-offs" commit); failures keep local state and retry. Never blocks UI, never crashes on git/file errors. Push-back verified end-to-end against a local bare remote.
- Missing/empty/malformed tasks.json shows a friendly Mr. Whiskers setup screen.
- Time-based rendering, pause/Eco compatible, fits 80x30, ASCII fallback consistent with existing channels.

### CH 99 · Customer Information Network (channels/info.py)
- ~5-minute (310s) data-driven looping segments, original content inspired by early-2000s satellite customer-information channels (deep blue/gold/white, retro title cards, lower-third captions, scrolling ticker, progress dots): welcome, Spotlight remote (ASCII three-button Logitech Spotlight remote, per-button highlight cycling), guide navigation, channel changing, pause/shuffle/speed, today's-tasks summary (read-only, same tasks.json), troubleshooting, channel previews, coming-soon.
- Verified: Bluetooth pairing, remote battery, and QuickLaunch are NOT in the outer codebase. They appear only in the clearly-labelled coming-soon segment. A test enforces this honesty rule. Never advertise unimplemented features as available.

### Wiring
- Both channels in the guide with animated previews; two-digit tuning 98/99 (9 alone resolves to CH 09 after timeout, same as 1 -> CH 01); excluded from shuffle; CLI --channel tasks|info|customer-info|98|99; --list-channels updated. Arrow-key channel stepping wraps CH 01 -> CH 99 in guide order.
- New files: channels/tasks.py, channels/info.py, tests/test_tasks_info.py, tasks.json.example, TASKS-CHANNEL-SPEC.md, MASTER-PROMPT-FREEBUFF.md. Modified: catflix.py, engine.py, sprites.py, channels/__init__.py, README.md, scripts/record_gifs.py, scripts/recordings/channels.json, tests/test_cli.py, tests/test_v2.py.
- tasks.json schema (full contract in TASKS-CHANNEL-SPEC.md): {date, generated_at, generated_by, tasks: [{id (stable string), title, detail, due, priority, done}], tomorrow: [strings]}. tasks-state.json: checked ids with timestamps. Lyra (Muse) writes tasks.json to the private repo every morning ~7:48 AM America/Chicago and reads check-offs back to close loops. That automation is already scheduled — Freebuff must not duplicate it.

## Known gaps Freebuff must fill

1. The two GIF captures (assets/gifs/daily-tasks.gif, assets/gifs/customer-info.gif) exist in Lyra's local commit and patch but could NOT be pushed through her tooling (binary). Freebuff must regenerate them on Kali with the repo's recorder (scripts/record_gifs.py / scripts/generate-previews.sh, channels.json already updated) or commit the GIFs from the patch, then push them to the branch.
2. Nothing has run on the real Kali hardware/console yet. Freebuff must verify on the actual machine, including the physical 80x30 console if available, and confirm the Spotlight remote mapping matches CH 98 controls (arrows = highlight, Enter/Space = toggle). If the remote sends different keys, report exactly what it sends; do not silently remap.

## Instructions to pass to Freebuff

1. On Kali: cd ~/CatFlix && git fetch && git checkout feature/ch98-ch99-tasks-info. Confirm clean tree first; preserve any uncommitted work — no reset, no force-push, no branch deletion, no rebase.
2. Run the full test suite; report exact pass/fail counts. All 100 must pass before anything else.
3. Regenerate or restore the two GIFs (assets/gifs/daily-tasks.gif, assets/gifs/customer-info.gif) using the repo recorder with sample tasks data; visually confirm deep-blue field, highlight bar, ticker. Commit and push to the same branch.
4. Run python3 catflix.py --channel 98 and --channel 99 on the real console. Verify: tasks from ~/.local/share/catflix-tasks/tasks.json display; check one task off with Enter; within a few seconds git -C ~/.local/share/catflix-tasks log --oneline -2 shows a "MattFlix check-offs" commit and the same commit appears on GitHub in catflix-tasks. Verify CH 99 loop segments advance and the tasks summary matches CH 98. Verify guide shows CH 98/99, two-digit tuning works, shuffle never lands on 98/99/00.
5. Test failure modes: rename tasks.json (setup screen appears, no crash), break the JSON (same), disconnect network (cached list, check-off persists locally and pushes later).
6. Constraints: standard library only; offline at runtime; 80x30 fit; ASCII fallback; exclude CH 98/99 from shuffle; never advertise Bluetooth/QuickLaunch/battery as available until implemented in the outer codebase; do not modify the nested ~/CatFlix/CatFlix v2; do not modify R510 production services; do not merge into main without my explicit approval; never print or commit tokens/credentials; tasks data only ever goes in the private catflix-tasks repo, never the public MattFlix repo.
7. Report back in this format: branch + commit SHAs; test counts; GIF paths and how captured; CH 98/99 on-hardware verification results (including remote key mapping); push-back verification evidence (commit hash); failure-mode results; anything unverified or deviating from this brief, stated plainly.

## Your job, ChatGPT

Turn the above into one clean, paste-ready prompt I can hand to Freebuff as-is. Keep every fact, path, command, and constraint. Do not add features, do not remove the honesty rule about unimplemented features, do not soften the no-merge/no-R510/no-credentials constraints. If anything in this brief is ambiguous, list your questions separately after the prompt instead of guessing inside it.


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
