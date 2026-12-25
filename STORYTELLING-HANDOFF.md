# CatFlix Shared Storytelling Engine — Preparation Handoff

Status: **prepared on `feature/catflix-consolidation`; not registered as channels and not deployed.**

## What was preserved and copied

The existing untracked WIP `/home/matt/CatFlix/story.py` was copied unchanged into this branch as `story.py`. The original `/home/matt/CatFlix` checkout was **not modified**; its `story.py` remains untracked there.

`story.py` is the shared, standard-library-only cinematic storytelling engine for Bible Stories TV, The Classics, CatFlix News/weather presenters and future educational channels. It imports only `engine.py` primitives and is independent of any one channel.

### Engine capabilities

- `DialogueLine`, `Actor`, `StoryScene`, `StoryEpisode`, `Beat` data model; `line.kind` distinguishes `dialogue`, `narration`, `scripture` and `quote`, with `reference` and `source` provenance.
- `DialogueEngine`: 150 WPM default typewriter reveal, minimum 2 s post-bubble hold, pagination, pause/resume (`Space`), next (`N`), replay previous (`B`), restart scene/episode, and beat/scene callbacks.
- Text helpers: `wrap_text`, `split_pages`, `paginate_text`, `reading_seconds`, `build_beats`.
- Collision-aware `layout_bubble` / `layout_bubbles` / `render_bubble` with anchored tails, narration/scripture/quote styling, source strips and ASCII borders.
- `draw_backdrop` with layered ASCII environments for both story worlds: stable/Bethlehem/shepherds/wise men/road scenes, Galilee hillside/beatitudes/lilies/builders/narrow gate, cave/outside-sun scenes and Athens court/agora/trial/verdict scenes.
- `draw_actor` / `actor_art`, transitions, header/footer/source strips, compact layouts and `StoryChannel` base class (paging, scene transitions, title cards, preview, ASCII-safe).
- `draw_story_preview` for keys `bible` and `classics` with animated backdrops, mini typewriter excerpt and label fallbacks.

### Tests

`tests/test_story.py` adds 5 synthetic-fixture tests: text/pagination, dialogue timing/pause/navigation, bubble layout/render at 80×30 and 120×40 ASCII, ASCII-safe backdrops, and `StoryChannel`/preview rendering. No private data is used.

## Approved channel map boundary

This consolidation keeps the approved live map unchanged:

- CH 00 reserved for remote VulnWatch.
- CH 01–CH 18 entertainment/news.
- CH 97 Daily Briefing Broadcast, CH 98 Interactive Daily Dashboard, CH 99 Customer Information Network.
- CH 97/98 are never in automatic shuffle; CH 99 remains out of shuffle by default.

**CH 25 Bible Stories TV and CH 26 The Classics are preparation targets only.** No registry entry, guide row, alias, schedule placeholder or channel module is added yet, so the approved lineup and existing tests stay intact. Adding them requires owner approval of the extended map and channel numbers.

## Suggested next implementation steps (after approval)

1. Create `channels/bible_stories.py` (proposed CH 25, key `bible`, station `BIBLE`) and `channels/classics.py` (proposed CH 26, key `classics`, station `CLAS`), subclassing `story.StoryChannel`.
2. Use only public-domain source texts (e.g. KJV scripture, classical dialogues) with exact references and source badges. Keep original narration clearly labelled as original, never as quoted source text. Never fabricate quotes, citations or historical claims.
3. Register the approved numbers in `channels/__init__.py` (likely as additional non-shuffle story channels; keep `CHANNELS` CH 01–18 and shuffle unchanged), add aliases, schedule station/title entries and guide preview routing to `story.draw_story_preview`.
4. Add tests for episode content provenance, bubble non-overlap at 80×30 ASCII and larger SSH sizes, Eco 12 FPS pacing, scene transitions, guide previews, numeric tuning (`25`, `26`), offline playback, and missing/malformed content handling.
5. Capture fresh preview GIFs using public-domain excerpts only; never record private data. Update README/handoff and commit as its own milestone; deploy only after explicit approval.

## Known limits

- Content libraries for Bible Stories TV and The Classics are not included yet; only the reusable engine, base channel and preview scaffolding are prepared.
- The engine uses ASCII art throughout; `ascii_only` frames are tested at 80×30 and 120×40.
- No changes were made to `/home/matt/CatFlix`, the physical console, R510, private task repositories, display services or `main`.
