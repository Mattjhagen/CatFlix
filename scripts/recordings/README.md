# MattFlix preview recordings

The GIFs in `assets/gifs/` are recorded directly from the real running MattFlix
application.  They are not simplified documentation animations.

## How the recordings are made

`scripts/generate-previews.sh` invokes `scripts/record_gifs.py`, which:

1. Launches the actual `catflix.py --channel N --no-logo --fps 30` process in a
   fresh tmux PTY at 120×36 characters, using the seed and duration from
   `channels.json`.
2. Samples `tmux capture-pane -p -e` at 15 FPS for the full duration of each
   channel.  This captures the complete terminal screen: scenery, every moving
   object, and the golden TV overlay (brand, channel title, live status, mode
   indicator, telemetry, and key hints).
3. Renders each sampled screen with Pillow using DejaVu Sans Mono and the same
   colour palette as the terminal, quantises every frame to one shared palette,
   and writes an animated GIF with an infinite loop.
4. For `catflix-trailer.gif`, records the real startup logo, sends real tuning
   keys to the running app to capture all six channels and the actual static
   transition wipes, then appends a closing card built from MattFlix's own logo
   art with the text “Made for cats. Enjoyed by humans.”

`channels.json` holds every recording definition: output name, channel number,
seed, duration, FPS, terminal size and trailer segments.  Fish Tank uses seed
139 so the crab enters during the 12-second window; Christmas Fireplace uses
seed 14 so a mouse crosses the floor around 4.5 seconds.

The v2.5 live television entries are `capitol-live` (CH 34), `earth-from-space`
(CH 35), `wildlife-live` (CH 36) and `omaha-live` (CH 37).  They use only
the local synthetic video test source (`CATFLIX_LIVE_TEST_SOURCE=1`) and
clearly labelled synthetic test captions (`CATFLIX_LIVE_TEST_CAPTIONS=1`), so
the README GIFs contain no public broadcast, webcam or network content.  Live
recordings never start FFmpeg or a real decoder when those environment values
are set.

The v2.5 cinema entries are `cinema` (CH 38 scheduled synthetic movie, 5 s)
and `cinema-browser` (CH 38 on-demand browser after pressing `O`, 6 s).  They
use `CATFLIX_CINEMA_TEST_SOURCE=1` and private `/tmp` cinema state/cache
directories, so the README GIFs contain only original synthetic test footage
and no R510, real movie, real filename or real subtitle data.

The v2.2 entries are `catflix-news` (CH 18, 10 s live news),
`customer-info` (CH 99, 26 s offline instructional loop with retro title card,
Mr. Whiskers, Spotlight remote and Top/Middle highlights with the reversed Middle/Bottom mapping), and
`retro-guide` (CH 6, 9 s; `open_guide` sends Right to open the real
full-screen classic satellite guide, then timed `key_events` send real
Down/Right/Left keys to scroll channels and half-hour columns).
Recording specs can also set `news_offline` to add `--news-offline`.  Since v2.2
the recorder parses ANSI background colours, carries them across wrapped
`capture-pane` lines and fills trailing cells, so the dark-blue guide/news
backgrounds reach every edge of the rendered GIF.  `key_events` entries are
`{"at": seconds, "key": "Right"}` objects; tmux named keys are sent as real
terminal input during capture.

## Dependencies

- Python 3.9+
- [Pillow](https://python-pillow.org/) for rendering and GIF encoding
  (`python3 -m pip install --user Pillow`; no root needed)
- `tmux` (already present on this machine)
- DejaVu Sans Mono regular + bold fonts.  Override the paths with
  `CATFLIX_GIF_FONT` / `CATFLIX_GIF_FONT_BOLD` if your system stores them
  elsewhere.

**VHS is not installed on this machine and was not installed system-wide.**
The working pipeline above uses only tmux, Python, and the already-installed
Pillow.  Install VHS yourself only if you want to prototype alternative tapes;
the checked-in generator does not depend on it.

## Regenerating

```bash
# Every channel GIF plus the trailer
scripts/generate-previews.sh

# A single channel (output name, channel key, or channel number)
scripts/generate-previews.sh --only fish-tank
scripts/generate-previews.sh --only mouse-hunt,space-cats,trailer
scripts/generate-previews.sh --only catflix-news,retro-guide
scripts/generate-previews.sh --only customer-info
scripts/generate-previews.sh --only rainy-night,old-library,lighthouse,ocean-sunset

# Smaller preview for a quick check
scripts/generate-previews.sh --only bird-watch --duration 3 --fps 10
```

Generated files are written to `assets/gifs/` by default.  The recorder uses a
private tmux socket (`-L catflix-gif-rec`), so it never touches your own tmux
sessions.  Open a generated GIF (or run the app with the matching `--channel`
and `--seed`) to compare it with the real channel.

## Static screenshots

`scripts/capture_v22_screens.py --out assets/v22` captures real live PNGs of the
classic satellite guide and CH 18 at 80×30 and 120×40, CH 99 at 80×30
(`customer-info-80x30.png`), the guide with CH 18 selected, the guide with CH 99
selected via a live `9`, `9` key sequence (`guide-ch99-80x30.png`), and the
classic channel banner after a live Down key, using the same private tmux/ANSI
renderer.  Run
`scripts/generate-previews.sh --only catflix-news,retro-guide,customer-info`
to rebuild the README GIFs.  CH 18 captures use the live public feeds; pass
`--news-offline` in `catflix.py` manually or set `news_offline` in a recording
spec for a deterministic offline recording.  CH 99 is offline and uses no
network data; its captures contain only original MattFlix content.
