# MattFlix Version and Channel Registry — Actual State

**Date:** 2026-12-28
**Worktree:** `/home/matt/CatFlix-consolidation`
**Branch:** `feature/catflix-v2.5-live-tv` (not merged into `main`)
**Production release directory:** `/home/matt/CatFlix-release-v2.5` (verified commit `8fa4054`)

## 1. Version naming reconciliation

| Item | Actual value | Decision |
| --- | --- | --- |
| Application version (`catflix.VERSION`) | `2.6.0` | Keep. All four launchers report `MattFlix 2.6.0`. |
| Release / branch label | V2.5 | Keep. The live branch is `feature/catflix-v2.5-live-tv`; the live release directory is `/home/matt/CatFlix-release-v2.5`; existing V2.5 reports remain under their current names. |
| Release directory | `/home/matt/CatFlix-release-v2.5` | **Do not rename.** Launchers, QuickLaunch, cold-boot units and the rollback checkpoint point to this path. |
| Branch | `feature/catflix-v2.5-live-tv` | **Do not rename.** Remote tracking and deployment history use it. `main` is unchanged. |

The V2.5 label is the release/branch line and deployment directory name. The
application's internal version string is `2.6.0` (including the MattFlix
rebrand) and is the authoritative app version. Renaming live directories or
branches would break launchers, QuickLaunch, rollback steps and the documented
release path for no functional gain, so the names stay as they are.

Verify:

```bash
/home/matt/.local/bin/mattflix --version
# MattFlix 2.6.0
/home/matt/.local/bin/mattflix --list-channels | wc -l
# 72 lines (headings, channel entries, Shuffle, blank line and notes)
python3 -c 'import sys; sys.path.insert(0, "/home/matt/CatFlix-release-v2.5"); import catflix, channels; print(catflix.VERSION, len(channels.TUNABLE_CHANNELS), len(channels.ALL_KEYS))'
# 2.6.0 55 56
```

## 2. Actual channel registry

The registry is data-driven in `channels/__init__.py`. The authoritative
counts are:

- **55 tunable channels** (`TUNABLE_CHANNELS`): CH 00 plus 54 numbered
  channels.
- **1 Shuffle mode** (`shuffle`): not a numbered channel; listed as `S` and
  included in `ALL_KEYS` (56 total keys). Shuffle rotates CH 01–CH 18 by
  default and never includes CH 00.
- **54 numbered tunable channels** + Shuffle = **55 rows** in the normal
  guide (`MENU_ITEMS`); CH 00 VulnWatch is shown only with `--vulnwatch` or
  listed by `--list-channels`.
- **`--list-channels` output is 72 lines total**, not 72 channel rows. Lines:
  - 1 title line (`MattFlix channels:`)
  - 1 blank line
  - 1 column-heading line
  - 55 tunable channel rows (CH 00 and 54 numbered channels)
  - 1 Shuffle row
  - 1 blank line
  - 12 explanatory notes
  - Total: `1 + 1 + 1 + 55 + 1 + 1 + 12 = 72`.

Earlier handoff wording that said "72 channel rows" meant the 72 lines printed
by `--list-channels`. The actual registry is 55 tunable channels plus Shuffle.

### Registry by section

| Section | Count | Channel numbers | Keys |
| --- | ---: | --- | --- |
| VulnWatch | 1 | CH 00 | `vulnwatch` |
| Core entertainment/news (`CHANNELS`) | 18 | CH 01–CH 18 | `mice`, `aquarium`, `birds`, `bugs`, `space`, `fireplace`, `laser`, `winter`, `city`, `rainforest`, `deepsea`, `farm`, `maze`, `haunted`, `dinosaur`, `duckpond`, `arcade`, `news` |
| Extra (`EXTRA_CHANNELS`) | 1 | CH 19 | `fireplace247` |
| Story (`STORY_CHANNELS`) | 2 | CH 25–CH 26 | `bible`, `classics` |
| Ambient (`AMBIENT_CHANNELS`) | 12 | CH 20–CH 24, CH 27–CH 33 | `rainy_night`, `old_library`, `midnight_express`, `mountain_retreat`, `late_night_cafe`, `lighthouse`, `zen_garden`, `northern_lights`, `orbital_observatory`, `back_to_2002`, `quiet_sanctuary`, `ocean_sunset` |
| Live TV (`LIVE_CHANNELS`) | 4 | CH 34–CH 37 | `capitol_live`, `earth_from_space`, `wildlife_live`, `omaha_live` |
| Cinema (`CINEMA_CHANNELS`) | 13 | CH 38, CH 40–CH 46, CH 48–CH 52 | `cinema`, `cinema_comedy`, `cinema_scifi`, `cinema_classics`, `cinema_documentary`, `cinema_late_night`, `cinema_series`, `cinema_shorts`, `cinema_action_live`, `cinema_drama`, `cinema_thriller`, `cinema_family`, `cinema_animation` |
| Aviation (`AVIATION_CHANNELS`) | 1 | CH 47 | `aviation_live` |
| Utility (`UTILITY_CHANNELS`) | 3 | CH 97–CH 99 | `dailybrief`, `tasks`, `customerinfo` |
| **Tunable total** | **55** | CH 00, CH 01–CH 38, CH 40–CH 52, CH 97–CH 99 | |
| Shuffle (mode) | 1 | `S` (non-numbered) | `shuffle` |

CH 39 is reserved and not enabled. No tunable keys or numbers are duplicated.
CH 00, CH 19, CH 25–CH 26, CH 20–CH 24, CH 27–CH 33, CH 34–CH 37, CH 38,
CH 40–CH 46, CH 47, CH 48–CH 52 and CH 97–CH 99 are all directly tunable by
number or alias. Utility, live, cinema, aviation, story and extra channels are
excluded from automatic entertainment shuffle as documented in the code.

## 3. Validation commands

```bash
cd /home/matt/CatFlix-consolidation
python3 - <<'PY'
import catflix, channels
assert catflix.VERSION == "2.6.0"
assert len(channels.TUNABLE_CHANNELS) == 55
assert len(channels.CHANNELS) == 18
assert len(channels.EXTRA_CHANNELS) == 1
assert len(channels.STORY_CHANNELS) == 2
assert len(channels.AMBIENT_CHANNELS) == 12
assert len(channels.LIVE_CHANNELS) == 4
assert len(channels.CINEMA_CHANNELS) == 13
assert len(channels.AVIATION_CHANNELS) == 1
assert len(channels.UTILITY_CHANNELS) == 3
assert len(channels.ALL_KEYS) == 56
text = catflix.list_channels_text()
assert len(text.splitlines()) == 72
assert "39" not in {c["number"] for c in channels.TUNABLE_CHANNELS}
print("version and channel registry checks passed")
PY
```

No branch, directory, version constant, channel registry, launcher, R510
service or `main` branch was renamed or changed for this reconciliation.
