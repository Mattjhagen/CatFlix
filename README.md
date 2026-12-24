# CatFlix

### All the entertainment. None of the subscription fees. Just paws.

CatFlix turns a terminal into a full-screen television for cats: seventeen numbered channels, a golden TV overlay, bright moving objects, layered ASCII scenery, and smooth, gentle animation. It is built for a real cat watching from across the room — and for the humans who enjoy the show too.

- Python 3 and `curses`; **no runtime dependencies beyond the standard library**.
- Works on Linux and macOS. No network, accounts, APIs, root access, or extra packages.
- Seventeen numbered channels: **Mouse Hunt, Fish Tank, Bird Watch, Bug Invasion, Space Cats, Christmas Fireplace**, the three bonus scenes, and eight channels added in v2.0: **Rainforest, Deep Sea, Farm Life, Mouse Maze, Haunted House, Dinosaur World, Duck Pond, CatFlix Arcade**.
- Shuffle is a non-numbered mode (`S` key) and never occupies a numbered channel. Automatic shuffle rotates CH 01–CH 17 only.
- **CH 00 is reserved** for the remote VulnWatch dashboard and is never included in standalone shuffle.
- A scrollable, animated **channel guide** with two-digit channel selection.
- Every channel has a complete animated ASCII environment and the same golden television interface.
- Unattended **Cat Mode** for 15 minutes by default, or any length you choose.
- ASCII-only mode for basic Linux consoles.
- Terminal state is restored after `Q`, `Esc`, or `Ctrl+C`.

<p align="center">
  <img src="assets/gifs/catflix-trailer.gif" alt="CatFlix trailer: startup logo, live previews across the channel lineup with TV-static transitions, and the closing message Made for cats. Enjoyed by humans." width="860">
</p>

*Trailer: the real startup logo, live previews across the channel lineup (including CH 10–CH 17) with the actual transition wipes, and the closing card — “Made for cats. Enjoyed by humans.”*

## The channels

Every GIF below is a full-screen recording of the real running app at 120×36 characters, captured with `scripts/generate-previews.sh`. The gallery scales down those exact files; click any image to open the full-size recording. Nothing is cropped, redrawn, or simplified for the README.

<table>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/mouse-hunt.gif"><img src="assets/gifs/mouse-hunt.gif" alt="CH 01 Mouse Hunt — a miniature room with mouse holes, cheese, crates, animated mice, and twitching whiskers" width="100%"></a>
      <br><strong>CH 01 · Mouse Hunt</strong><br>
      A miniature room with mouse holes, cheese, crates, a snowy window, a portrait, books, a rug, and unpredictable chase sequences. Mice scurry, stop, twitch their whiskers, dash, and hide.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/fish-tank.gif"><img src="assets/gifs/fish-tank.gif" alt="CH 02 Fish Tank — sandy floor, rocks, coral, swaying seaweed, schools of fish, crabs, and rising bubbles" width="100%"></a>
      <br><strong>CH 02 · Fish Tank</strong><br>
      A complete underwater aquarium: sandy floor, rocks, branching, fan, and tube coral, swaying seaweed, coordinated schools of tiny fish, larger fish, a visiting crab, and rising bubbles.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/bird-watch.gif"><img src="assets/gifs/bird-watch.gif" alt="CH 03 Bird Watch — woodland trees, branches, clouds, flying birds, nests with baby birds, and falling feathers" width="100%"></a>
      <br><strong>CH 03 · Bird Watch</strong><br>
      A woodland watch: leafy trees, branches, drifting clouds, a warm sun, flying and perched birds, nests with bobbing baby birds, wildflowers, and falling feathers.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/bug-invasion.gif"><img src="assets/gifs/bug-invasion.gif" alt="CH 04 Bug Invasion — a garden with flowers, grass, spiderwebs, crawling insects, butterflies, and fireflies" width="100%"></a>
      <br><strong>CH 04 · Bug Invasion</strong><br>
      A miniature garden full of tall wildflowers, grass blades, leafy bushes, two spiderwebs, crawling spiders, beetles and ants, fluttering butterflies, darting flies, and glowing fireflies.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/space-cats.gif"><img src="assets/gifs/space-cats.gif" alt="CH 05 Space Cats — planets, Saturn-like rings, starfields, comets, spaceships, UFOs, and floating astronaut cats" width="100%"></a>
      <br><strong>CH 05 · Space Cats</strong><br>
      Outer space with a twinkling starfield, nebula dust, a Saturn-like ringed planet, a small pink planet, a curved horizon, space station, astronaut cats, rockets, comets, shooting stars, aliens, floating mice, and a UFO beaming one up.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/christmas-fireplace.gif"><img src="assets/gifs/christmas-fireplace.gif" alt="CH 06 Christmas Fireplace — a furnished living room with a brick fireplace, flames, embers, stockings, tree, presents, snowy window, sleeping cat, and mice" width="100%"></a>
      <br><strong>CH 06 · Christmas Fireplace</strong><br>
      A fully furnished living room: brick walls, a brick fireplace with animated flames and glowing embers, stockings, a wreath, candles, garland, a decorated tree, wrapped presents, a curtained window with falling snow, a sleeping cat, and occasional mice.
    </td>
  </tr>
</table>

### New in v2.0: CH 10–CH 17

These eight channels use the same real-app recorder and golden TV overlay. Every GIF is a full-screen capture of the running app at 120×36.

<table>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/rainforest.gif"><img src="assets/gifs/rainforest.gif" alt="CH 10 Rainforest — layered jungle, parrots, butterflies, frogs, rain, and a waterfall" width="100%"></a>
      <br><strong>CH 10 · Rainforest</strong><br>
      Distant trees and vines, a flowing waterfall and splash pool, falling rain, flying parrots, fluttering butterflies, and frogs that hop between perches.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/deep-sea.gif"><img src="assets/gifs/deep-sea.gif" alt="CH 11 Deep Sea — bioluminescent jellyfish, squid, anglerfish, bubbles, and currents" width="100%"></a>
      <br><strong>CH 11 · Deep Sea</strong><br>
      Glowing jellyfish with trailing tentacles, jetting squid, an anglerfish with a bobbing lure, rising bubbles from vents, drifting currents, swaying kelp, and rocks.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/farm-life.gif"><img src="assets/gifs/farm-life.gif" alt="CH 12 Farm Life — barn, chickens, rabbits, butterflies, crops, and moving tractors" width="100%"></a>
      <br><strong>CH 12 · Farm Life</strong><br>
      A red barn, drifting clouds, fence, swaying crops, chickens that walk and peck, hopping rabbits, butterflies, and tractors driving across the field.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/mouse-maze.gif"><img src="assets/gifs/mouse-maze.gif" alt="CH 13 Mouse Maze — a procedural solvable maze with autonomous mice collecting cheese" width="100%"></a>
      <br><strong>CH 13 · Mouse Maze</strong><br>
      A new solvable maze generated with a randomized depth-first search. Autonomous mice use breadth-first search to collect cheese, and fresh layouts appear over time.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/haunted-house.gif"><img src="assets/gifs/haunted-house.gif" alt="CH 14 Haunted House — a haunted mansion, bats, friendly ghosts, spiders, fog, and moonlight" width="100%"></a>
      <br><strong>CH 14 · Haunted House</strong><br>
      A moonlit mansion with slowly glowing windows, flying bats, friendly drifting ghosts, dangling and crawling spiders, spiderwebs, crooked trees, gravestones, and fog.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/dinosaur-world.gif"><img src="assets/gifs/dinosaur-world.gif" alt="CH 15 Dinosaur World — prehistoric plants, walking dinosaurs, flying reptiles, and volcanoes" width="100%"></a>
      <br><strong>CH 15 · Dinosaur World</strong><br>
      Long-necked dinosaurs, stegosaurus, T-rex, triceratops and raptors walk past ferns and cycads while pterosaurs glide and volcanoes glow and erupt gently.
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="assets/gifs/duck-pond.gif"><img src="assets/gifs/duck-pond.gif" alt="CH 16 Duck Pond — ducks, ducklings, frogs, lily pads, dragonflies, fish, and ripples" width="100%"></a>
      <br><strong>CH 16 · Duck Pond</strong><br>
      Mallard ducks paddle with ducklings trailing behind, frogs hop between lily pads, dragonflies dart, fish swim below the surface, reeds sway, and ripples expand.
    </td>
    <td align="center" width="50%">
      <a href="assets/gifs/catflix-arcade.gif"><img src="assets/gifs/catflix-arcade.gif" alt="CH 17 CatFlix Arcade — original retro arcade animation with moving sprites, collectibles, and effects" width="100%"></a>
      <br><strong>CH 17 · CatFlix Arcade</strong><br>
      An original retro arcade-inspired autonomous game: a pixel cat ship catches falling stars and gems, dodges bouncing hazards, and triggers colorful particle bursts.
    </td>
  </tr>
</table>

### Channel lineup

| Key | Channel | Name | Environment |
| --- | --- | --- | --- |
| `1` | CH 01 | **Mouse Hunt** | Miniature room: mouse holes, cheese, crates, window, portrait, shelf, rug, animated mice, twitching whiskers, chasing and hiding. |
| `2` | CH 02 | **Fish Tank** | Sandy floor, rocks, coral, swaying seaweed, fish schools, big fish, crabs, shells, and rising bubbles. |
| `3` | CH 03 | **Bird Watch** | Woodland trees, branches, clouds, sun, flying/perched birds, nests with baby birds, wildflowers, and falling feathers. |
| `4` | CH 04 | **Bug Invasion** | Garden with flowers, grass, bushes, spiderwebs, spiders, butterflies, ants, beetles, flies, and fireflies. |
| `5` | CH 05 | **Space Cats** | Planets, ringed planet, starfields, nebula, horizon, space station, astronaut cats, rockets, comets, shooting stars, aliens, and UFOs. |
| `6` | CH 06 | **Christmas Fireplace** | Brick fireplace, flames, embers, stockings, wreath, candles, garland, tree, presents, snowy window, sleeping cat, mice, and a rare Santa sleigh. |
| `7` | CH 07 | **Laser Chase** *(bonus)* | A bright, glowing dot with smooth acceleration, random targets, pauses, and sharp turns in four colours. |
| `8` | CH 08 | **Winter Wonderland** *(bonus)* | Snowfall, pine trees with slow lights, birds, running mice, and a mouse in a Santa hat. |
| `9` | CH 09 | **Cat City** *(bonus)* | Miniature skyline, street lamps, cinema marquee, patrolling cats, chasing, napping, stretching, and comic encounters. |
| `10` | CH 10 | **Rainforest** | Layered jungle trees and vines, parrots, butterflies, frogs, rain, a waterfall, and a splash pool. |
| `11` | CH 11 | **Deep Sea** | Bioluminescent jellyfish, squid, anglerfish, bubbles, underwater currents, kelp, vents, and rocks. |
| `12` | CH 12 | **Farm Life** | Barn, chickens, rabbits, butterflies, swaying crops, clouds, fence, and moving tractors. |
| `13` | CH 13 | **Mouse Maze** | Procedurally generated solvable mazes, autonomous mice, cheese collection, and randomized layouts. |
| `14` | CH 14 | **Haunted House** | Haunted mansion, bats, friendly ghosts, spiders, spiderwebs, drifting fog, gravestones, pumpkins, and moonlight. |
| `15` | CH 15 | **Dinosaur World** | Prehistoric ferns and cycads, walking dinosaurs, flying reptiles, and animated volcanoes with lava and ash. |
| `16` | CH 16 | **Duck Pond** | Ducks with trailing ducklings, frogs, lily pads, dragonflies, fish, reeds, and expanding water ripples. |
| `17` | CH 17 | **CatFlix Arcade** | Original retro arcade-inspired autonomous action with moving sprites, collectibles, and colorful effects. |
| `98` | CH 98 | **Daily Tasks** | Mr. Whiskers presents today's task list from Lyra (private `catflix-tasks` repo). Check items off with the remote; state syncs back. Never in shuffle. |
| `99` | CH 99 | **Customer Information** | The looping early-2000s-style help channel: Spotlight remote, guide, channel changing, modes, troubleshooting, previews. Never in shuffle. |
| `S` (not numbered) | — | **CatFlix Shuffle** | A new random scene every 30–90 seconds from CH 01–CH 17. Shuffle never occupies a channel number. |
| — | CH 00 | **VulnWatch** *(reserved)* | Reserved for the actual remote VulnWatch dashboard. Never assigned to shuffle and never included in automatic shuffle. Shown in the guide only with `--vulnwatch`. |

The six original channels and the eight v2.0 channels are the primary lineup. The three bonus scenes remain available on keys `7`–`9` and in automatic shuffle. CLI aliases include `fish`, `fish tank`, `aquarium`, `bird`, `bug`, `space`, `space cats`, `fire`, `xmas`, `christmas`, `snow`, `cats`, `rainforest`/`rain`/`jungle`, `deepsea`/`deep sea`/`ocean`, `farm`/`farm life`, `maze`/`mouse maze`, `haunted`/`haunted house`, `dinosaur`/`dino`, `duckpond`/`duck pond`/`pond`, `arcade`/`game`, and `shuffle` for shuffle. `--channel 0` is rejected because CH 00 is reserved.

### Golden television interface

Every channel draws the same television chrome over the scene:

- **Upper-left:** golden `▶ CATFLIX` branding.
- **Upper-right:** channel number and title, for example `CH 01 · Mouse Hunt` or `CH 06 · Christmas Fireplace`.
- **Lower-left:** live status, for example `● LIVE · Space Cats` or `● LIVE · Christmas Special`.
- **Lower-right:** mode indicator — `PURR MODE ENABLED`, `ZEN MODE ENABLED`, `TWEET MODE ENABLED`, `BUZZ MODE ENABLED`, `COSMIC MODE ENABLED`, `COZY MODE ENABLED`, and so on.
- **Between them:** compact speed/time/laser telemetry when space allows, plus a control hint. Narrow terminals drop the extra details cleanly instead of wrapping.

`H` hides the overlay for a pure full-screen view, and Cat Mode never shows text at all.

## Install

### Linux

Requirements: Python 3.9+ with the standard `curses` module and a 256-colour terminal. No pip packages are needed to run CatFlix.

```sh
git clone https://github.com/Mattjhagen/CatFlix.git
cd CatFlix
chmod +x catflix.py run.sh
mkdir -p ~/.local/bin
ln -sfn "$PWD/catflix.py" ~/.local/bin/CatFlix
```

Make sure `~/.local/bin` is on your `PATH`, then run `CatFlix` from any folder. If your Python lives somewhere unusual, put `PYTHON=/path/to/python3` in the environment when using `run.sh`.

### macOS

Requirements: Python 3.9+ (from python.org or Homebrew) and Terminal/iTerm2 with a dark profile. The standard-library `curses` module is included with Python; no pip packages are required.

```sh
git clone https://github.com/Mattjhagen/CatFlix.git
cd CatFlix
chmod +x catflix.py run.sh
mkdir -p ~/.local/bin
ln -sfn "$PWD/catflix.py" ~/.local/bin/CatFlix
export PATH="$HOME/.local/bin:$PATH"
```

If `TERM` is unusual, start it explicitly with `TERM=xterm-256color CatFlix`.

## Quick start

```sh
./run.sh                                  # animated logo, then the retro TV channel menu
python3 catflix.py                        # same, using Python directly
CatFlix                                   # global command from the symlink above

python3 catflix.py --channel mice         # CH 01 · Mouse Hunt
python3 catflix.py --channel fish         # CH 02 · Fish Tank
python3 catflix.py --channel birds        # CH 03 · Bird Watch
python3 catflix.py --channel bugs         # CH 04 · Bug Invasion
python3 catflix.py --channel space        # CH 05 · Space Cats
python3 catflix.py --channel fireplace    # CH 06 · Christmas Fireplace
python3 catflix.py --channel 10           # CH 10 · Rainforest
python3 catflix.py --channel rainforest   # CH 10 · Rainforest
python3 catflix.py --channel deepsea      # CH 11 · Deep Sea
python3 catflix.py --channel farm         # CH 12 · Farm Life
python3 catflix.py --channel maze         # CH 13 · Mouse Maze
python3 catflix.py --channel haunted      # CH 14 · Haunted House
python3 catflix.py --channel dinosaur     # CH 15 · Dinosaur World
python3 catflix.py --channel duckpond     # CH 16 · Duck Pond
python3 catflix.py --channel arcade       # CH 17 · CatFlix Arcade
python3 catflix.py --channel tasks        # CH 98 · Daily Tasks (or --channel 98)
python3 catflix.py --channel info         # CH 99 · Customer Information (or --channel 99)
python3 catflix.py --channel shuffle      # automatic channel surfing (S)
python3 catflix.py --cat-mode             # unattended, text-free, 15 minutes by default
python3 catflix.py --cat-mode --duration 30
python3 catflix.py --cat-mode --duration 0   # continuous Cat Mode
python3 catflix.py --ascii                # ASCII-only graphics
python3 catflix.py --no-logo --channel space
python3 catflix.py --list-channels
```

`--duration` is in minutes. `0` means continuous. Without `--duration`, normal mode runs until you quit, while Cat Mode defaults to 15 minutes. If `--cat-mode` is combined with a channel, that channel starts first and the show still rotates from there.

## Keyboard controls

| Key | Action |
| --- | --- |
| `1`–`9` | Tune directly to CH 01–CH 09. `2`–`8` tune immediately; `1` and `9` wait briefly (about 0.75 s) for a possible second digit, then resolve to CH 01 / CH 09. |
| `10`–`17`, `98`, `99` | Two-digit channel selection with a short input timeout: `10`–`17` entertainment, `98` Daily Tasks, `99` Customer Information. |
| `0` | Reserved for CH 00. Ignored in standalone mode; in `--vulnwatch` integration mode it returns to the VulnWatch gateway. It never selects shuffle. |
| `↑` / `↓` | Previous / next channel during playback (guide order, wraps). On CH 98 they move the task highlight instead. |
| `←` / `→` | Open the channel guide |
| `S` | Toggle shuffle mode on or off. Turning it off returns to the last single channel. |
| `Space` | Pause or resume |
| `+` / `-` | Increase or decrease animation speed (0.25×–4.0×) |
| `B` | Spawn 4 extra bugs |
| `M` | Release 5 extra mice |
| `F` | Spawn 4 extra fish |
| `L` | Toggle the animated laser dot (in Laser Chase it toggles the main dot) |
| `C` | Cycle laser colour: blue → yellow → white → red |
| `H` | Hide or show the television overlay (normal mode only; Cat Mode never shows text) |
| `E` | Trigger an Easter egg now: Nyan Cat, UFO abduction, or rubber duck |
| `Q` / `Ctrl+C` | Quit gracefully; the terminal is restored |
| `Esc` | Close the guide (returns to the previously watched channel) or quit when no guide is open |

**Channel guide controls:** `↑`/`↓` or `j`/`k` select a channel (the list scrolls), `PageUp`/`PageDown`/`Home`/`End` jump through the list, digits jump the highlight (two-digit input supported), `Enter` watches the selected channel, `Esc` closes the guide and returns to the previously watched channel, `S` toggles shuffle and closes the guide, `Space` pauses/resumes, `H` toggles the HUD, and `Q` quits. The guide shows an animated preview for the highlighted channel and scrolls through any number of rows.

**Retro TV menu:** `↑`/`↓` or `j`/`k` browse, `←`/`→` also move through the list, `1`–`9` tune directly, two-digit `10`–`17` tune directly with the short timeout, `S` selects shuffle, `Enter` watches the selected row, and `Q`/`Esc` quits.

`B`, `M`, and `F` work on every channel. Native scenes add to their own world (for example `F` adds real fish in Fish Tank, `M` adds real mice in Mouse Hunt and Christmas Fireplace, and `M` adds real mice for Cat City cats to chase); on other channels the visitors appear as an animated overlay. Counts are capped so key-mashing cannot run away with CPU or memory.

## CH 98 Daily Tasks and CH 99 Customer Information

Two utility channels in the early-2000s satellite-TV style — deep blue,
golden headings, white text, scrolling ticker, and Mr. Whiskers, the feline
customer-service presenter. Both are in the guide, tune directly with `98` /
`99`, and are **never** part of shuffle (which rotates CH 01–CH 17 only).

**CH 99 · Customer Information** loops about five minutes of original help
segments: welcome, the three-button Logitech Spotlight remote (each button
highlights in turn), the program guide, channel changing, pause/shuffle/
speed modes, a read-only summary of today's tasks, troubleshooting, channel
previews, a CatFlix News segment, and a clearly-labelled coming-soon segment (Bluetooth pairing,
remote battery, and QuickLaunch triple-click are not available yet).

**News:** `tasks.json` may carry an optional `news` array (outages,
deadlines, anything Matty asked Lyra to watch). Headlines scroll in the
CH 98 ticker (high priority first), appear in a CATFLIX NEWS panel under the
tasks when the screen allows (80x30 included), rotate through a Mr.
Whiskers lower-third when high priority, and get their own segment on
CH 99. Expired items hide automatically; absent `news` changes nothing.

**CH 98 · Daily Tasks** shows the day's list from Lyra. `↑`/`↓` or `j`/`k`
move the highlight, `Enter`/`Space` checks an item off (paw stamp included),
and `R` refreshes. Leave with `←`/`→` (guide) or by typing another channel.

![CH 98 · Daily Tasks](assets/gifs/daily-tasks.gif)

![CH 99 · Customer Information](assets/gifs/customer-info.gif)

The list lives in a **private** companion repository —
<https://github.com/Mattjhagen/catflix-tasks.git> — because this CatFlix repo
is public and tasks are personal. One-time setup on the CatFlix machine:

```sh
git clone git@github.com:Mattjhagen/catflix-tasks.git ~/.local/share/catflix-tasks
cp tasks.json.example ~/.local/share/catflix-tasks/tasks.json
cd ~/.local/share/catflix-tasks
git add tasks.json && git commit -m "Seed tasks" && git push
```

Use the SSH clone URL so CatFlix can push check-offs back. Lyra commits a
fresh `tasks.json` each morning (the Muse GitHub App needs access to the
`catflix-tasks` repository for that); CH 98 pulls on open, hourly, and on
`R`, and pushes `tasks-state.json` after each check-off — all in the
background, all best-effort: offline, the cached list still shows and
check-offs persist locally. Overrides: `CATFLIX_TASKS_REPO`,
`CATFLIX_TASKS_FILE`, `CATFLIX_TASKS_NO_GIT=1`. Full schema and the Lyra
contract: [TASKS-CHANNEL-SPEC.md](TASKS-CHANNEL-SPEC.md).

## Cat Mode

`CatFlix --cat-mode` is the unattended mode for real cats:

- No logo, menu, status bar, hints, jokes, or speech captions. The whole terminal is animation.
- Rotates scenes automatically, even if you name a starting channel.
- Randomises creature behaviour and hides Cat City encounter text behind symbols only.
- Stays silent and uses the same low-CPU frame pacing as normal mode.
- Runs for **15 minutes by default**. Change it with `--duration MINUTES`; `--duration 0` runs continuously.
- `Q`, `Esc`, and `Ctrl+C` still quit gracefully. Other controls still work if you press them, but no text is shown. `H` is ignored.

## CH 06 · Christmas Fireplace special

![CatFlix — Christmas Fireplace](assets/catflix-christmas-fireplace.png)

Christmas Fireplace is the slow, cozy special: brick walls and a brick fireplace, layered dancing flames, glowing embers, drifting sparks, four stockings, a wreath with a bow, candles, evergreen garland, a decorated tree with slowly changing ornaments, wrapped presents, a curtained window with mullions and falling snow, a patterned rug, and a sleeping cat whose breathing and floating `Z`s drift through the warm light. Occasional floor mice cross the room, a rare mouse wears a Santa hat, and Santa's sleigh sometimes passes outside the window.

Press `6` or run `python3 catflix.py --channel fireplace` to open it. Its overlay reads `CH 06 · Christmas Fireplace`, `LIVE · Christmas Special`, and `COZY MODE ENABLED`. It is also part of automatic shuffle. The pace is deliberately gentle: no rapid flashing.

### Mouse Hunt reference screenshot

![CatFlix — Mouse Hunt](assets/catflix-mouse-hunt.png)

*Original Mouse Hunt reference screenshot supplied by the project owner. The live channel has since been expanded with the room background shown in the GIF above.*

## Preview recordings (README GIFs)

All GIFs in `assets/gifs/` are recorded **directly from the real running application** — no separate simplified animations are used for documentation.

| Recording | Duration | Frames captured | File size |
| --- | --- | --- | --- |
| `mouse-hunt.gif` | 8.1 s | 135 | 0.57 MB |
| `fish-tank.gif` | 10.8 s | 180 | 1.27 MB |
| `bird-watch.gif` | 8.1 s | 135 | 0.72 MB |
| `bug-invasion.gif` | 8.1 s | 135 | 1.31 MB |
| `space-cats.gif` | 8.1 s | 135 | 0.92 MB |
| `christmas-fireplace.gif` | 8.1 s | 135 | 0.50 MB |
| `rainforest.gif` | 8.1 s | 135 | 2.82 MB |
| `deep-sea.gif` | 8.1 s | 135 | 1.47 MB |
| `farm-life.gif` | 8.1 s | 135 | 1.43 MB |
| `mouse-maze.gif` | 8.1 s | 135 | 0.27 MB |
| `haunted-house.gif` | 8.1 s | 135 | 1.14 MB |
| `dinosaur-world.gif` | 8.1 s | 135 | 1.52 MB |
| `duck-pond.gif` | 8.1 s | 135 | 1.07 MB |
| `catflix-arcade.gif` | 8.1 s | 135 | 0.63 MB |
| `catflix-trailer.gif` | 14.5 s | startup logo + eleven live previews + closing card | 2.91 MB |

The recorder launches `catflix.py --channel N --no-logo --fps 30` in a tmux PTY at 120×36, captures the full rendered screen with `tmux capture-pane -p -e` at 15 FPS, renders every frame with Pillow using DejaVu Sans Mono, quantises to one shared palette, and writes a looping GIF with optimized delta frames. The complete screen — scenery, every moving object, and the golden TV overlay — is preserved. Fish Tank uses seed 139 so the crab enters during the 12-second window; Christmas Fireplace uses seed 14 so a floor mouse appears around 4.5 seconds.

### Regenerating the GIFs

```sh
scripts/generate-previews.sh                       # all six channels + trailer
scripts/generate-previews.sh --only fish-tank      # one channel by name, key, or number
scripts/generate-previews.sh --only mouse-hunt,space-cats,trailer
scripts/generate-previews.sh --only bird-watch --duration 3 --fps 10
```

Dependencies for the recorder only (CatFlix itself needs none of these):

- Python 3.9+ with Pillow: `python3 -m pip install --user Pillow`
- `tmux`
- DejaVu Sans Mono regular and bold (override paths with `CATFLIX_GIF_FONT` and `CATFLIX_GIF_FONT_BOLD`)

**VHS is not installed on this machine and nothing was installed system-wide.** The checked-in generator uses tmux + Pillow, which were already available. Recording definitions live in `scripts/recordings/channels.json`; details are in `scripts/recordings/README.md`. The recorder uses a private tmux socket (`-L catflix-gif-rec`) and never touches your own tmux sessions.

## Cat-friendly rendering

- Black background, high-contrast objects, and a palette built around blue, yellow, and white, with cyan, green, pink, orange, and red accents.
- Large multi-row sprites and detailed multi-line ASCII scenery, with layered backgrounds and foregrounds in every channel.
- Smooth **double-buffered** output: every scene draws into a `Frame` grid, then `CursesRenderer` writes the finished frame to curses' virtual screen and calls `doupdate()` once.
- Target **30 FPS** by default. `--fps` accepts 1–60. The loop sleeps between frames to keep CPU use low.
- Adapts to the terminal size every frame and on `KEY_RESIZE`. Channels rebuild their layout, clamp moving objects, and never crash on very small terminals.
- Slow, gentle light changes. There are no full-screen strobes or rapid flashes. Christmas Fireplace is deliberately the slowest, most relaxing channel.
- `--ascii` maps every non-ASCII glyph to a single ASCII character before drawing, for basic Linux consoles. Every channel works in ASCII mode too.

A terminal of at least **120×36** is recommended for the full view shown in the recordings. **100×30** and **80×24** work with a compact overlay; smaller sizes still run.

For the best view, use a dark terminal profile with a black background:

```sh
TERM=xterm-256color CatFlix
```

## Command-line options

| Option | Meaning |
| --- | --- |
| `-c`, `--channel NAME` | Start at `mice`, `fish`/`aquarium`, `birds`, `bugs`, `space`, `fireplace`, `laser`, `winter`, `city`, `rainforest`, `deepsea`, `farm`, `maze`, `haunted`, `dinosaur`, `duckpond`, `arcade`, or `shuffle` (also accepts numbers `1`–`17` and aliases such as `mouse`, `fish tank`, `bird`, `bug`, `space cats`, `fire`, `xmas`, `snow`, `cats`, `rain`, `jungle`, `deep sea`, `ocean`, `farm life`, `mouse maze`, `haunted house`, `dino`, `dinosaur world`, `duck pond`, `pond`, `game`) |
| `--vulnwatch` | Integration mode: show the reserved CH 00 VulnWatch gateway row in the guide. This is a UI reservation only; it does not connect to R510 or start a dashboard. |
| `--vulnwatch-status TEXT` | Optional status text shown on the CH 00 guide row when `--vulnwatch` is set. |
| `--cat-mode` | Unattended, text-free, auto-rotating mode |
| `--duration MINUTES` | Session length; `0` is continuous; Cat Mode default is `15` |
| `--fps N` | Target FPS, 1–60 (default `30`) |
| `--ascii` | ASCII-only glyphs |
| `--laser-color COLOR` | `blue`, `yellow`, `white`, or `red` (default `blue`) |
| `--no-logo` | Skip the startup logo |
| `--no-jokes` | Hide “Previously on CatFlix...” banners |
| `--seed N` | Seed the random generator for repeatable shows |
| `--list-channels` | Print the channel table and exit |
| `--version` | Print the version and exit |

## CH 00 and VulnWatch compatibility

CatFlix runs locally on Kali. VulnWatch runs remotely on the Dell R510 and is displayed on Kali through SSH. This repository keeps those concerns separate:

- **CH 00 is reserved** for the actual remote VulnWatch dashboard. It is not in `CHANNELS`, not a shuffle slot, and never appears in automatic shuffle.
- Automatic shuffle only rotates `CH 01`–`CH 17`. `--channel 0` is rejected, and pressing `0` standalone is ignored.
- With `--vulnwatch`, the guide shows a `CH 00 · VulnWatch` gateway row. Selecting it in the guide (or pressing `0` during playback) exits CatFlix with the return-to-VulnWatch signal, so the caller can resume foreground ownership. This repository does **not** open SSH connections, start a monitoring instance, or launch CatFlix on the R510.
- Standalone CatFlix has no network or VulnWatch dependency and works offline.
- The nested v2 project at `/home/matt/CatFlix/CatFlix` contains prior VulnWatch integration work and the original Classic Mouse Hunt mode. It is preserved unchanged and is ignored by this repository's Git. Production R510 SSH display was not verified in this session.
- `CatFlix` on `PATH` resolves to `~/.local/bin/CatFlix → /home/matt/CatFlix/catflix.py`.

## Architecture

```text
CatFlix/
├── catflix.py                   CLI, startup logo, retro TV menu, TV overlay, controls, main loop
├── engine.py                    Frame buffer, curses/headless renderers, BaseChannel, extras, Easter eggs, shuffle controller
├── sprites.py                   Sprite art, ASCII fallbacks, mirroring, drawing helpers
├── channels/
│   ├── __init__.py              Channel registry (CH 01–17, non-numbered shuffle, CH 00 reservation), aliases, factory
│   ├── mice.py                  CH 01 · Mouse Hunt
│   ├── aquarium.py              CH 02 · Fish Tank
│   ├── birds.py                 CH 03 · Bird Watch
│   ├── bugs.py                  CH 04 · Bug Invasion
│   ├── space.py                 CH 05 · Space Cats
│   ├── fireplace.py             CH 06 · Christmas Fireplace
│   ├── laser.py                 CH 07 · Laser Chase (bonus)
│   ├── winter.py                CH 08 · Winter Wonderland (bonus)
│   ├── city.py                  CH 09 · Cat City (bonus)
│   ├── rainforest.py            CH 10 · Rainforest
│   ├── deepsea.py               CH 11 · Deep Sea
│   ├── farm.py                  CH 12 · Farm Life
│   ├── maze.py                  CH 13 · Mouse Maze
│   ├── haunted.py               CH 14 · Haunted House
│   ├── dinosaur.py              CH 15 · Dinosaur World
│   ├── duckpond.py              CH 16 · Duck Pond
│   └── arcade.py                CH 17 · CatFlix Arcade
├── assets/
│   ├── catflix-mouse-hunt.png
│   ├── catflix-christmas-fireplace.png
│   └── gifs/
│       ├── mouse-hunt.gif
│       ├── fish-tank.gif
│       ├── bird-watch.gif
│       ├── bug-invasion.gif
│       ├── space-cats.gif
│       ├── christmas-fireplace.gif
│       ├── rainforest.gif
│       ├── deep-sea.gif
│       ├── farm-life.gif
│       ├── mouse-maze.gif
│       ├── haunted-house.gif
│       ├── dinosaur-world.gif
│       ├── duck-pond.gif
│       ├── catflix-arcade.gif
│       └── catflix-trailer.gif
├── scripts/
│   ├── generate-previews.sh     Rebuild README GIFs from the real app
│   ├── record_gifs.py           tmux + ANSI + Pillow GIF recorder
│   └── recordings/
│       ├── channels.json        Channel lineups, seeds, durations, terminal size, trailer segments
│       └── README.md            Recorder design, dependencies, usage
├── tests/
│   ├── test_engine.py
│   ├── test_channels.py
│   ├── test_cli.py
│   └── test_v2.py               New channels, guide, two-digit input, CH 00, sizes, memory/CPU
├── README.md
├── CATFLIX-HANDOFF-LATEST.md
└── run.sh
```

Key design points:

- `Frame` stores one character and one style ID per cell. All drawing, including ASCII fallback, happens off-screen.
- `CursesRenderer` maps 13 named styles to bright curses colours when the terminal has 16 or more colours, and falls back to bold/dim attributes on basic terminals or monochrome terminals. It writes style runs with `addnstr`, `noutrefresh()`, and `doupdate()`.
- `BaseChannel` provides time, an `ExtraLayer` for `B`/`M`/`F` visitors, resize hooks, and update/draw hooks. Each channel overrides the hooks for its own scene. Space Cats and the other new scenes use layered draw passes (background, planets/scenery, foreground objects) and time-based sine motion for smooth movement.
- `ShowController` owns the current channel, manual switches, shuffle timing, transitions, the optional laser overlay, and Easter eggs. It never imports channels at module load time, so channels can import `engine` safely.
- `CatFlixApp` handles keys, arrow navigation, pause/speed, Cat Mode restrictions, toast messages, session duration, frame pacing, and terminal resizes.

## Tests and checks

Run the complete suite from the project root:

```sh
python3 -m unittest discover -v
```

The 88 tests cover:

- frame clipping, copying, boxes, fills, and strict ASCII-only output;
- shuffle intervals (30–90 s), no immediate repeats, random ordering, transition wipes, “Previously on CatFlix...” visibility rules, and shuffle exclusion of CH 00 and the non-numbered shuffle mode;
- the seventeen numbered channels in order, the eight v2.0 channels and their aliases, and `0` rejected as a reserved channel number;
- every channel at sizes from 6×4 to 160×50, in Unicode and ASCII, including live resizes and spawning caps;
- channel-specific behaviour: mice hiding/twitching, birds landing/dropping feathers with trees and nests, fish/bubbles/plants/coral/schools/big fish/crab, all bug types plus garden flowers/fireflies, Space Cats starfields/planets/astronaut cats/UFO abduction, laser motion/pauses/colours, Christmas Fireplace flames/ornaments/embers/sparks/snow/ZZZ/floor mice/Santa mouse/sleigh, Santa mouse in winter, and every Cat City state and encounter;
- new channel behaviour: rainforest rain/parrots/butterflies/hopping frogs/waterfall, deep-sea jellyfish/squid/anglerfish lure/bubbles/currents, farm tractors/pecking chickens/hopping rabbits, procedural solvable mazes with autonomous cheese collection and regeneration, haunted bats/ghosts/dangling spiders/fog/slow window glow, walking dinosaurs/pterosaurs/erupting volcanoes/rising ash, ducks with trailing ducklings/frogs/dragonflies/fish/expanding ripples, and arcade collectibles/hero movement/particles/score;
- the scrollable guide at 40×12, 80×24, 120×40 and 160×50, animated previews, scrolling at least 99 future channels, CH 00 hidden standalone and shown with `--vulnwatch`, and ASCII fallback;
- navigation controls: Up/Down live channel switching, Left/Right opening the guide, guide selection, Enter watching, Escape returning to the previous channel, Space pause, H HUD, S toggling shuffle on/off, and two-digit input with a short timeout;
- CLI parsing, aliases (including two-digit channels and new names), invalid values (including `0`), durations, channel list, and non-TTY refusal;
- real pseudo-terminal runs of the CLI: key controls and quit, Ctrl+C terminal restoration, Cat Mode automatic exit without UI text, the default logo → TV menu → channel → Esc flow, ASCII mode, two-digit channel tuning, guide navigation, and 40×12/80×24/120×40/160×50 terminal sizes;
- bounded memory and CPU cost for all eight new channels, with bounded particle/ripple/bubble/ash collections after long runs.

Quick syntax checks:

```sh
python3 -m py_compile catflix.py engine.py sprites.py channels/*.py tests/*.py scripts/record_gifs.py
bash -n run.sh scripts/generate-previews.sh
```

## Contributing

Contributions are welcome — especially new channels, visual polish, and cat-friendly improvements.

1. Fork the repo and create a branch.
2. Keep CatFlix's runtime **standard-library only and offline**.
3. To add a channel, create `channels/<name>.py` with a class deriving from `BaseChannel` (use `create()` at the bottom), register it in `channels/__init__.py`, and add it to `CHANNELS` (which also adds it to automatic shuffle). Keep CH 00 reserved for VulnWatch and keep shuffle as a non-numbered mode.
4. Preserve the golden TV overlay labels, Cat Mode text suppression, ASCII fallback, small-terminal guards, and terminal restoration.
5. Add or update tests in `tests/` and run `python3 -m unittest discover`.
6. If you change visuals, regenerate affected previews with `scripts/generate-previews.sh --only <name>` and commit the updated GIFs. Do not simplify documentation animations or hand-draw replacement GIFs.
7. Avoid committing caches, virtual environments, or the `CatFlix.zip` archive.

## License

No license file is currently included in this repository. Contact the project owner before redistributing.

## Notes

- CatFlix does not open sockets, call APIs, or write data files. It only reads the terminal and draws to it. `--vulnwatch` is a guide reservation flag only and does not connect to the R510.
- `TERM` must be set to a terminal type curses knows, such as `xterm-256color`. If curses cannot start, CatFlix prints a short hint instead of a traceback.
- If you run CatFlix from a script, it needs an interactive terminal; when stdin or stdout is not a TTY it exits with status 2 and a message.
- The screen is restored with `curses.wrapper` on normal exit and `Ctrl+C`, including alternate-screen exit and cursor visibility.
