# MattFlix Ambient Collection Handoff (v2.4)

Branch: `feature/catflix-v2.4-storytelling` in `/home/matt/CatFlix-consolidation`.
No merge to `main`, no deployment, no physical console, R510 or production launcher changes.

## Delivered

- **Shared engine:** `ambient.py` provides deterministic helpers for rain, snow, fireflies, leaves, clouds, stars, hills, water reflections/ripples, pines, windows, lamps, bookshelves, lighthouses, aurora, planets, steam and koi; 12 new scene drawers; `AmbientChannel` base; animated previews.
- **14 ambient channels in the guide's dedicated Ambient category:**
  - Existing: CH 06 Cozy Fireplace, CH 19 Fireplace 24/7.
  - New: CH 20 Rainy Night, CH 21 The Old Library, CH 22 Midnight Express, CH 23 Mountain Retreat, CH 24 Late Night Cafe, CH 27 Lighthouse, CH 28 Zen Garden, CH 29 Northern Lights, CH 30 Orbital Observatory, CH 31 Back to 2002, CH 32 Quiet Sanctuary, CH 33 Ocean Sunset.
- **Preserved numbering:** new channels use gaps 20–24 and 27–33; no existing channel was renumbered.
- **Registry and schedule:** `AMBIENT_CHANNELS`, numeric/name aliases, `guide_items(category="ambient")`, `ambient_channel_items()`/`ambient_channel_keys()`, station IDs and placeholder ambient program titles. Ambient channels are excluded from automatic shuffle and included in guide, manual circular navigation and animated previews.
- **Ambient Mode:**
  - Live: `A` toggles Ambient Mode; `I` cycles rotation 15 / 30 / 60 minutes / never.
  - Guide: `A` toggles the Ambient category; `M` starts Ambient Mode on the selected ambient channel (or current/first ambient channel).
  - Branding/HUD hides automatically after the ~4 second tuning indicator. Rotation runs circularly through enabled ambient channels, skips disabled channels, and pauses while the guide is open or playback is paused.
  - CLI: `--ambient-mode`, `--ambient-rotate {15,30,60,never}`.
- **Technical:** 80×30 ASCII and larger terminals, Eco-mode compatible, offline, deterministic frames, slow motion with no rapid flashing, animated guide previews, low per-frame cost (about 1–5 ms per scene draw at 80×30 in local measurements).
- **Tests:** `tests/test_ambient_v24.py` covers registry/aliases/guide category, deterministic ASCII safety at 80×30/40×15/132×40, motion limits, previews, channel factory, guide rendering, Ambient Mode toggles, auto-hide, rotation intervals/wrap/disabled handling, guide category toggles and CLI options. Existing v2.4 and full regression expectations were updated for the added guide rows.
- **README GIFs:** original real-app recordings in `assets/gifs/` for all 12 new ambient channels (rainy-night, old-library, midnight-express, mountain-retreat, late-night-cafe, lighthouse, zen-garden, northern-lights, orbital-observatory, back-to-2002, quiet-sanctuary, ocean-sunset). Existing `cozy-fireplace.gif` and `fireplace-247.gif` remain.
- **Docs:** README channel list, Ambient gallery, channel table, controls/CLI examples and feature tree updated.

## Validation

- Focused: `python3 -m unittest tests.test_ambient_v24 -q` — 13 tests OK.
- Full: `python3 -m unittest discover -s tests -q` — 334 tests OK (run before GIF/docs edits; rerun after docs if code changes).
- Compile: `python3 -m py_compile ambient.py channels/__init__.py channels/ambient_collection.py channels/rainy_night.py channels/old_library.py catflix.py schedule.py`.

## Known limits

- Ambient scenes are original stylized ASCII/ANSI animations; seasonal variations are driven by the shared engine helpers where applicable, not a separate channel-per-season.
- Physical console calibration, R510 and production launcher were deliberately not touched.
