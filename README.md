# CatFlix

**Terminal entertainment for cats.** CatFlix turns a terminal into a full-screen, black-background show of bright moving mice, birds, fish, bugs, laser dots, snow, and city cats. It is designed for a real cat watching from across the room: blue, yellow, and white objects, large sprites, smooth animation, and no flicker.

- Python 3 and `curses`, standard library only.
- Works on Linux and macOS. No network, accounts, APIs, root access, or extra packages.
- Eight channels, including automatic shuffle.
- Unattended **Cat Mode** for 15 minutes by default, or any length you choose.
- ASCII-only mode for basic Linux consoles.
- Terminal state is restored after `Q`, `Esc`, or `Ctrl+C`.

## Launch

From this folder:

```sh
./run.sh
python3 catflix.py
```

From any folder, use the `CatFlix` command. It is installed as a symlink in `~/.local/bin/CatFlix` (or `~/bin/CatFlix`) pointing at `catflix.py`:

```sh
CatFlix
```

If you copy the project somewhere else, recreate the link:

```sh
chmod +x ~/CatFlix/catflix.py
ln -sfn ~/CatFlix/catflix.py ~/.local/bin/CatFlix
```

Make sure `~/.local/bin` is on your `PATH`.

### CLI examples

```sh
python3 catflix.py                          # animated logo, then the retro TV channel menu
python3 catflix.py --channel mice           # straight to Mouse Hunt after the logo
python3 catflix.py --channel aquarium
python3 catflix.py --channel shuffle        # random scene every 30-90 seconds
python3 catflix.py --cat-mode               # unattended, no text, 15-minute default
python3 catflix.py --cat-mode --duration 30 # 30-minute cat session
python3 catflix.py --cat-mode --duration 0  # continuous cat mode
python3 catflix.py --fps 30                 # target frame rate
python3 catflix.py --ascii                  # ASCII-only graphics
python3 catflix.py --channel laser --laser-color red
python3 catflix.py --no-logo --channel city # skip the startup logo
python3 catflix.py --list-channels
```

`--duration` is measured in minutes. `0` means continuous playback. Without `--duration`, normal mode runs until you quit, and Cat Mode uses 15 minutes. If `--cat-mode` is combined with `--channel mice` (or another scene), that scene starts first and the show still rotates from there.

## Controls

| Key | Action |
| --- | --- |
| `1`–`7` | Select a channel: Mouse Hunt, Bird Watch, Aquarium, Bug Invasion, Laser Chase, Winter Wonderland, Cat City |
| `8` | Select CatFlix Shuffle |
| `Space` | Pause or resume |
| `+` / `-` | Increase or decrease animation speed (0.25x–4.0x) |
| `B` | Spawn 4 extra bugs |
| `M` | Release 5 extra mice |
| `F` | Spawn 4 extra fish |
| `L` | Toggle the animated laser dot (in Laser Chase it turns the main dot on or off) |
| `C` | Cycle laser colour: blue → yellow → white → red |
| `H` | Hide or show the interface (normal mode only; Cat Mode never shows text) |
| `S` | Enable shuffle mode |
| `E` | Trigger an Easter egg now: Nyan Cat, UFO abduction, or rubber duck |
| `Q` / `Esc` | Quit gracefully |
| `Ctrl+C` | Quit gracefully; the terminal is restored |

In the retro TV menu: `↑`/`↓` or `j`/`k` browse, `1`–`8` tune in directly, `Enter` watches the selected channel, `S` starts shuffle, and `Q`/`Esc` quits.

`B`, `M`, and `F` work on every channel. Native scenes add to their own world (for example, `F` adds real fish in Aquarium and `M` adds real cats' prey in Cat City and Mouse Hunt); on other channels the visitors appear as an animated overlay. Counts are capped so key mashing cannot run away with CPU or memory.

## Channels

1. **Mouse Hunt** — mice scurry, stop, twitch their whiskers, dash away, vanish behind crates, and pop up at holes or the screen edge. Cheese occasionally moves.
2. **Bird Watch** — flapping birds fly across the sky, land on branches, look around, take off, and drop drifting feathers.
3. **Aquarium** — colourful fish (including a slow giant fish), rising bubbles, swaying seaweed, rocks, and an occasional crab.
4. **Bug Invasion** — crawling spiders, fluttering butterflies, beetles and ants walking around every edge, and flies that suddenly change direction.
5. **Laser Chase** — a bright dot with a soft glow and trail, smooth acceleration, random targets, pauses, and sharp direction changes. Works in blue, yellow, white, and red.
6. **Winter Wonderland** — falling snow, pine trees with slow lights, mice running through snow, birds flying between trees, and a mouse who occasionally wears a Santa hat.
7. **Cat City** — a miniature skyline, street lamps and cinema marquee; cats walk, chase mice, pounce, play with yarn, sleep, stretch, jump, and stop for short comic encounters.
8. **CatFlix Shuffle** — picks a random scene every 30–90 seconds. It never repeats the current scene immediately, avoids the two previous choices, and uses a fresh interval and order every time. Transitions are a moving TV-static wipe, not a blank screen. In normal mode a short **"Previously on CatFlix..."** joke appears after automatic switches.

### Extra fun

- An animated startup logo with a blinking CatFlix mascot and a mouse running along the bottom. Any key skips it.
- A retro television channel-selector with rabbit-ear antenna, knobs, VU meter, power light, and a live mini preview of each channel.
- Occasional Easter eggs in every scene: Nyan Cat with a rainbow ribbon, a UFO beaming up a mouse, and an oversized ASCII rubber duck. Press `E` to summon one.
- "Previously on CatFlix..." shuffle jokes. Use `--no-jokes` to turn them off; they never appear in Cat Mode.
- Every session uses procedural placement and random timing, so the same scene is never quite the same.

## Cat Mode

`CatFlix --cat-mode` is the unattended mode:

- No logo, menu, status bar, hints, jokes, or speech captions. The whole terminal is animation.
- Rotates scenes automatically, even if you name a starting channel.
- Randomises creature behaviour and hides Cat City encounter text behind symbols only.
- Stays silent and uses the same low-CPU frame pacing as normal mode.
- Runs for **15 minutes by default**. Change it with `--duration MINUTES`; `--duration 0` runs continuously.
- `Q`, `Esc`, and `Ctrl+C` still quit gracefully. Other controls still work if you press them, but no text is shown. `H` is ignored.

## Cat-friendly rendering

- Black background, high-contrast objects, and a palette built around blue, yellow, and white, with cyan, green, pink, and red accents.
- Large multi-row sprites (cats, birds, fish, spiders, butterflies, the rubber duck) rather than single-character dots.
- Smooth **double-buffered** output: every scene draws into a `Frame` grid, then `CursesRenderer` writes the finished frame to curses' virtual screen and calls `doupdate()` once.
- Target **30 FPS** by default. `--fps` accepts 1–60. The loop sleeps between frames to keep CPU use low.
- Adapts to the terminal size every frame and on `KEY_RESIZE`. Channels rebuild their layout, clamp moving objects, and never crash on very small terminals.
- Slow, gentle light changes. There are no full-screen strobes or rapid flashes.
- `--ascii` maps every non-ASCII glyph to a single ASCII character before drawing, for basic Linux consoles.

A terminal of at least **100×30** (width × height) is recommended. **80×24** works with a compact menu and a shorter HUD hint. Smaller sizes still run.

For the best view, use a dark terminal profile with a black background:

```sh
TERM=xterm-256color CatFlix
```

## Command-line options

| Option | Meaning |
| --- | --- |
| `-c`, `--channel NAME` | Start at `mice`, `birds`, `aquarium`, `bugs`, `laser`, `winter`, `city`, or `shuffle` (also accepts numbers and aliases such as `mouse`, `fish`, `snow`, `cats`, `8`) |
| `--cat-mode` | Unattended, text-free, auto-rotating mode |
| `--duration MINUTES` | Session length; `0` is continuous; Cat Mode default is `15` |
| `--fps N` | Target FPS, 1–60 (default `30`) |
| `--ascii` | ASCII-only glyphs |
| `--laser-color COLOR` | `blue`, `yellow`, `white`, or `red` (default `blue`) |
| `--no-logo` | Skip the startup logo |
| `--no-jokes` | Hide "Previously on CatFlix..." banners |
| `--seed N` | Seed the random generator for repeatable shows |
| `--list-channels` | Print the channel table and exit |
| `--version` | Print the version and exit |

## VulnWatch shortcut

When `CatFlix` is on your `PATH`, the VulnWatch TUI can open it directly:

- Press `c` in VulnWatch to open CatFlix in a new tmux window (or in the same terminal when tmux is unavailable).
- Press `Esc` in CatFlix to leave; the window closes and you are back in VulnWatch on the same view.

The VulnWatch shortcut runs `CatFlix --no-logo`, so `Esc` always quits from the TV menu or a channel. Set `VULNWATCH_CATFLIX_BIN` to choose a different CatFlix executable, or `VULNWATCH_CATFLIX_ARGS` to change the arguments (for example `--cat-mode`). See the VulnWatch README for details.

## Architecture

```text
CatFlix/
├── catflix.py          CLI, startup logo, retro TV menu, HUD, controls, main loop
├── engine.py           Frame buffer, curses/headless renderers, BaseChannel, extras, Easter eggs, shuffle controller
├── sprites.py          Sprite art, ASCII fallbacks, mirroring, sprite drawing helpers
├── channels/
│   ├── __init__.py     Channel registry, aliases, factory
│   ├── mice.py         Mouse Hunt
│   ├── birds.py        Bird Watch
│   ├── aquarium.py     Aquarium
│   ├── bugs.py         Bug Invasion
│   ├── laser.py        Laser Dot + Laser Chase
│   ├── winter.py       Winter Wonderland
│   └── city.py         Cat City
├── tests/
│   ├── test_engine.py
│   ├── test_channels.py
│   └── test_cli.py
├── README.md
└── run.sh
```

Key design points:

- `Frame` stores one character and one style ID per cell. All drawing, including ASCII fallback, happens off-screen.
- `CursesRenderer` maps 13 named styles to bright curses colours when the terminal has 16 or more colours, and falls back to bold/dim attributes on basic terminals or monochrome terminals. It writes style runs with `addnstr`, `noutrefresh()`, and `doupdate()`.
- `BaseChannel` provides time, an `ExtraLayer` for `B`/`M`/`F` visitors, resize hooks, and update/draw hooks. Each channel overrides the hooks for its own scene.
- `ShowController` owns the current channel, manual switches, shuffle timing, transitions, the optional laser overlay, and Easter eggs. It never imports channels at module load time, so channels can import `engine` safely.
- `CatFlixApp` handles keys, pause/speed, Cat Mode restrictions, toast messages, session duration, frame pacing, and terminal resizes.

## Tests and checks

Run the complete suite from the project root:

```sh
python3 -m unittest discover -v
```

The 46 tests cover:

- frame clipping, copying, boxes, fills, and strict ASCII-only output;
- shuffle intervals (30–90 s), no immediate repeats, random ordering, transition wipes, and "Previously on CatFlix..." visibility rules;
- every channel at sizes from 6×4 to 140×44, in Unicode and ASCII, including live resizes and spawning caps;
- channel-specific behaviour: mice hiding/twitching, birds landing and dropping feathers, fish/bubbles/plants/big fish/crab, all bug types, laser motion/pauses/colours, Santa mouse, and every Cat City state and encounter;
- CLI parsing, aliases, invalid values, durations, channel list, and non-TTY refusal;
- key controls, Cat Mode text suppression, logo/menu/HUD drawing, and screen size limits;
- real pseudo-terminal runs of the CLI: key controls and quit, Ctrl+C terminal restoration, Cat Mode automatic exit without UI text, the default logo → TV menu → channel → Esc flow, and ASCII laser mode.

A quick syntax check is also useful:

```sh
python3 -m py_compile catflix.py engine.py sprites.py channels/*.py tests/*.py
bash -n run.sh
```

## Notes

- CatFlix does not open sockets, call APIs, or write data files. It only reads the terminal and draws to it.
- `TERM` must be set to a terminal type curses knows, such as `xterm-256color`. If curses cannot start, CatFlix prints a short hint instead of a traceback.
- If you run CatFlix from a script, it needs an interactive terminal; when stdin or stdout is not a TTY it exits with status 2 and a message.
- The screen is restored with `curses.wrapper` on normal exit and `Ctrl+C`, including alternate-screen exit and cursor visibility.
