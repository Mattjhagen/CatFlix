# MattFlix Shared Storytelling Engine and V2.4 Story Channels

Status: **implemented on `feature/catflix-v2.4-storytelling`; offline, tested and not deployed. Not merged into `main`.**

Base: latest `origin/main` at merge commit `5b55ba8`. Worktree: `/home/matt/CatFlix-consolidation`. The original `/home/matt/CatFlix` checkout was **not modified**; its original `story.py` remains untracked there.

## Shared engine (`story.py`)

Standard-library only, importing engine primitives. Independent of any one channel.

- Data model: `DialogueLine`, `Actor`, `StoryScene`, `StoryEpisode`, `Beat`; `line.kind` distinguishes `dialogue`, `narration`, `scripture` and `quote`, with `reference`, `source` and `translation` provenance.
- `DialogueEngine`: typewriter reveal at 150 WPM default, minimum 2 s post-bubble hold, pagination, pause/resume, next/previous, restart scene, restart episode, adjustable reading speed (`set_reading_wpm` / `adjust_reading_wpm`), and beat/scene callbacks.
- Text helpers: `wrap_text`, `split_pages`, `paginate_text`, `reading_seconds`, `build_beats`.
- Collision-aware `layout_bubble` / `layout_bubbles` / `render_bubble` with anchored tails, narration/scripture/quote styling, character-specific speaker colours (`SPEAKER_PALETTE`, `speaker_style`), source strips and ASCII borders.
- `draw_backdrop` with layered animated ASCII environments for story worlds: Bethlehem/road/stable/shepherds/angel host/wise men/reflection; Galilee hillside/beatitudes/salt and light/Lord's Prayer/lilies/narrow gate/builders; David's sheep, Israelite camp, valley of Elah, Saul's court, brook, Goliath and victory; cave/cave turn/ascent/outside sun/return; Athens agora/court/defense/verdict, and prison cell; sophist studio; Rome street/burning, two cities, Augustine's study, pilgrim road/wicket gate/slough/cross hill/vanity fair/river crossing/celestial city.
- `Actor` supports `x_to`, `motion`, `walking`, elevation and facing; `_actor_x` provides smooth cinematic movement; `actor_art`/`draw_actor` support speaking, blinking and gesture marks (`raise`, `point`, `teach`, `pray`, `wave`, `hold`, `kneel`, `bow`).
- Scene transitions use deterministic `wipe`, `curtain` or `iris` styles when the scene changes.
- `StoryChannel` base class: header/footer/source strips, compact layouts, episode/scene sync, transitions, title cards when no bubble collides, and key controls. `draw_story_preview` renders animated previews for `bible` and `classics`.
- Reading controls: `Space` pause/resume, `N` or `Enter` next beat, `B` replay previous beat, `R` restart scene, `[`/`]` speed +/- 15 WPM, optional `CATFLIX_STORY_WPM` environment variable. Global guide/channel keys remain available (`Left`/`Right` opens guide; Up/Down on keyboard still changes channels).

## CH 25 Bible Stories TV (`channels/bible_stories.py`)

- Number `25`, key `bible`, station `BIBLE`, aliases `25`, `ch25`, `bible`, `bible stories`, `bible stories tv`, `scripture`.
- Episodes: **The Birth of Jesus** (8 scenes, 47 lines), **David and Goliath** (7 scenes, 40 lines), **The Sermon on the Mount** (8 scenes, 48 lines).
- All scripture quotations use the exact public-domain King James Version (1769) with book/chapter/verse references and a `SCRIPTURE - KJV - <reference>` source strip.
- Connecting narration and dramatic business are original, always marked `ORIGINAL NARRATION - NOT A DIRECT QUOTE` or `ORIGINAL DIALOGUE - BIBLE STORIES TV`.

## CH 26 The Classics (`channels/classics.py`)

- Number `26`, key `classics`, station `CLAS`, aliases `26`, `ch26`, `classics`, `the classics`, `plato`, `socrates`, `augustine`, `pilgrim`.
- Episodes: **Plato's Allegory of the Cave** (7 scenes, 41 lines), **The Trial of Socrates** (6 scenes, 37 lines), **Plato's Sophist** (6 scenes, 34 lines), **Augustine's City of God** (6 scenes, 37 lines), **The Pilgrim's Progress** (7 scenes, 43 lines).
- Quotations use public-domain translations/editions: Plato in Benjamin Jowett, Augustine in Marcus Dods, Bunyan's 1678 text. Each quote names work, translator/edition and reference in the source strip. Dramatized narration and original dialogue are labelled separately and never presented as quotations.

## Integration and validation

- Registry order: CH 01–18, CH 19, CH 25, CH 26, CH 97–99. Story channels are excluded from `SCRIPTED_KEYS`/`SHUFFLE_KEYS`, included in guide and manual navigation, and support `25`/`26` numeric tuning (digit `2` waits briefly for `25`/`26` before resolving CH 02).
- Guide station IDs, placeholder episode schedules, animated previews, menu previews, `MODE_LABELS` and story controls are integrated. CH 25/26 work offline in Eco mode and 80×30 ASCII.
- README GIFs recorded from the real renderer: `assets/gifs/bible-stories.gif`, `assets/gifs/classics.gif`, plus `cozy-fireplace.gif` and `fireplace-247.gif`.
- `tests/test_story.py` (5 existing synthetic engine tests) preserved; `tests/test_story_v24.py` adds 11 tests covering registry/aliases/order, episode depth and ASCII safety, quote-vs-narration provenance, speaker bubbles, typewriter, WPM env/speed keys, pause/replay/advance, character motion, transitions, compact/resize rendering, previews, guide schedules, numeric/guide tuning and disabled channels.
- Full regression suite: **321 tests OK**.

## Known limits

- Content libraries are initial episodes only (3 Bible, 5 Classics); adding episodes only needs `StoryEpisode` data in the channel modules.
- ASCII art is used throughout; `ascii_only` frames are tested at 80×30 and compact sizes.
- No changes were made to `/home/matt/CatFlix`, the physical console, R510, private task repositories, display services or `main`. Not deployed.


## Ambient Collection continuation

See `AMBIENT-HANDOFF.md` for the v2.4 Ambient Collection (14 ambient channels, shared `ambient.py` engine, guide Ambient category, Ambient Mode, previews, GIFs and tests). No production/main changes.
