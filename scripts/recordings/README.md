# CatFlix preview recordings

The GIFs in `assets/gifs/` are recorded directly from the real running CatFlix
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
   transition wipes, then appends a closing card built from CatFlix's own logo
   art with the text “Made for cats. Enjoyed by humans.”

`channels.json` holds every recording definition: output name, channel number,
seed, duration, FPS, terminal size and trailer segments.  Fish Tank uses seed
139 so the crab enters during the 12-second window; Christmas Fireplace uses
seed 14 so a mouse crosses the floor around 4.5 seconds.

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

# Smaller preview for a quick check
scripts/generate-previews.sh --only bird-watch --duration 3 --fps 10
```

Generated files are written to `assets/gifs/` by default.  The recorder uses a
private tmux socket (`-L catflix-gif-rec`), so it never touches your own tmux
sessions.  Open a generated GIF (or run the app with the matching `--channel`
and `--seed`) to compare it with the real channel.
