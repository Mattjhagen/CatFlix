# MattFlix Remote Configuration and Calibration

MattFlix supports four remote families through one profile manager:

- Logitech Spotlight (USB `046d:c53e` or Bluetooth `046d:b503`, existing verified behavior preserved)
- G60S Pro Bluetooth / 2.4 GHz air mouse (owner-calibrated; no hardware ID is guessed)
- MattFlix Remote on M5Stack Cardputer ADV (`mattflix-remote-v1`)
- Standard keyboards and numeric keypads (built-in terminal input, Num Lock safe keypad decoder)

Open **Settings > Remotes** on the Home screen to discover devices, test buttons, bind an observed device identity, add or remove custom assignments, inspect connection status, and restore defaults.

Profiles are stored privately in `~/.config/catflix/remotes.json` (mode `0600`, override with `MATTFLIX_REMOTES_CONFIG` or `CATFLIX_REMOTES_CONFIG`; `MATTFLIX_*` wins). The file contains only profile configuration: no media paths, viewing history, credentials, or secrets.

## Settings > Remotes wizard

1. **Discover devices** reads `/sys/class/input` without opening or grabbing devices. Spotlight interfaces are identified by their verified IDs. Every other keyboard-like device is shown only as an unclassified HID candidate with the vendor/product that sysfs reports.
2. **Profiles** are simultaneous. Enabled profiles are merged in priority order. A plain keyboard key with no assignment passes through unchanged.
3. **Test buttons** shows the raw key name, mapped action or pass-through result, and Spotlight events. It does not guess which physical device sent a terminal key.
4. **Edit assignments** selects an action, captures the next key or remote button, and stores the mapping. Backspace removes a selected assignment. Spotlight uses its verified contextual mapping by default; empty Spotlight bindings mean the legacy behavior is preserved exactly.
5. **Bind discovered device** is available for G60S Pro and Cardputer profiles. It saves the identity observed in discovery; it never fills in guessed vendor/product values.
6. **Connection / reconnection status** is shown for every profile. A bound device that disappears becomes `RECONNECTING`; when it returns, the reconnect count increments. Built-in keyboard and keypad profiles report connected through the terminal.
7. **Restore defaults** resets all profiles, identities, custom assignments, and duplicate-suppression timing.

Duplicate actions arriving within 100 ms (configurable with `MATTFLIX_REMOTE_DEDUPE_MS` / `CATFLIX_REMOTE_DEDUPE_MS`, range 0-1000) are suppressed across remotes, including the Cardputer protocol aliases and custom bindings. Spotlight double-click and QuickLaunch behavior are unchanged.

## G60S Pro physical evtest calibration

Do not guess G60S Pro hardware identifiers from a manual or web page. Use the identifiers that the owner's machine reports. No udev rule, permission change, or system setting is made by this procedure.

1. Connect exactly one remote, or unplug the other one. Pair a Bluetooth remote first.
2. Run `evtest` as the owner and select the event node by its printed device name. Use the actual name shown; do not assume an event number.
3. Press each physical button once. Record the reported `EV_KEY` code name (for example `KEY_UP`, `KEY_ENTER`, `BTN_SIDE`).
4. Release each button and confirm one press/release pair. Note any repeat or duplicate events.
5. Test the 2.4 GHz receiver and Bluetooth modes separately if both are present. A dongle and Bluetooth may appear as two different input devices.
6. Open MattFlix: **Settings > Remotes > Discover devices**. Select the G60S Pro profile and **Bind discovered device**. Pick the candidate whose name/vendor/product match the observed device. If the device is ambiguous, unplug all other HID devices and refresh discovery.
7. Open **Edit assignments**, choose an action, and press the physical button. Repeat for every required action. Unassigned keys keep their normal terminal shortcut behavior.
8. Open **Test buttons** and verify each action. Use **Restore defaults** at any time to remove all custom mappings and identities.

For Cardputer ADV, the same wizard and key capture apply. Its firmware contract is below.

## MattFlix Remote (M5Stack Cardputer ADV) firmware integration

Firmware repository: <https://github.com/Mattjhagen/MattFlix-Remote>

Protocol name: `mattflix-remote-v1`. Transport: standard USB HID or Bluetooth HID keyboard reports. Each press sends key-down then key-up, with no modifier keys. The firmware must not send long key-repeat bursts for navigation; MattFlix suppresses duplicate actions for 100 ms but relies on one event per physical press for predictable menu movement. The firmware must not use media-consumer reports until calibrated, because the current app protocol is keyboard HID based.

### Keyboard shortcut audit (before publishing the protocol)

Existing keyboard bindings in MattFlix at checkpoint `67dd547`:

| Area | Existing keys | Meaning |
| --- | --- | --- |
| Global/live | Up/Down, `k`/`j`, Left/Right | Channel/navigation or open guide |
| Global/live | `G`, `g` | Open Home |
| Global/live | `Z`, `z` | Last Channel |
| Global/live | Space | Pause/resume |
| Global/live | `P`, `p` | Playback chooser |
| Live | Digits `0-9`, Backspace, Enter, Esc | Numeric tuning / cancel |
| Live | `A`, `I`, `M`, `B`, `F`, `L`, `C`, `H`, `S`, `E`, `e`, `O`, `Y` | Ambient, rotation, additions, laser, colour, HUD, shuffle, profile, cinema browser, YouTube |
| Guide | `C`, `A`, `M`, `S`, `H`, `O`, `Y`, `Z`, digits | Category, ambient, shuffle, HUD, cinema browser, YouTube, Last Channel, tuning |
| Exit | `Q`, `q`, Ctrl-C | Quit MattFlix |
| Interactive apps | Arrows, Enter, Space, `R`, `B`, `D`, `I`, `G`, `F`, `W`, `/` | Context-specific list/browser controls |

No existing shortcut uses `F1`, `F6`, or `F7`. To avoid conflicts, `mattflix-remote-v1` uses only these new aliases where no safe existing key exists:

- **F1** = Guide (new, non-conflicting; opens the guide from live playback)
- **F6** = Channel up (new, non-conflicting; acts like Up: previous channel during playback, previous row in menus)
- **F7** = Channel down (new, non-conflicting; acts like Down: next channel during playback, next row in menus)

All other protocol actions reuse existing, non-conflicting keys:

| Remote action | HID keyboard key | Usage code | Existing shortcut? |
| --- | --- | --- | --- |
| Up | Up Arrow | `0x52` | Yes |
| Down | Down Arrow | `0x51` | Yes |
| Left | Left Arrow | `0x50` | Yes |
| Right | Right Arrow | `0x4F` | Yes |
| Select | Enter | `0x28` | Yes |
| Back | Esc | `0x29` | Yes |
| Home | `G` | `0x0A` | Yes (`G` = Home) |
| Guide | `F1` | `0x3A` | **No - new alias** |
| Last channel | `Z` | `0x1D` | Yes (`Z` = Last Channel) |
| Play / pause | Space | `0x2C` | Yes |
| Channel up | `F6` | `0x3F` | **No - new alias** |
| Channel down | `F7` | `0x40` | **No - new alias** |
| Digits 0-9 | `0`-`9` | `0x27`, `0x1E`-`0x26` | Yes (numeric tuning) |
| Playback chooser | `P` | `0x13` | Yes (`P` in live playback) |

The `cardputer` profile is enabled by default. Disabling it in **Settings > Remotes** turns off the F1/F6/F7 protocol aliases; existing keys such as `G` and `Z` continue to work as normal keyboard shortcuts. Custom assignments can override any protocol alias or add other keys. The firmware should stay on these keyboard HID usages until a later protocol revision is reviewed against the shortcut table.

Spotlight remains independent: its reader grabs only the verified Spotlight interfaces (`046d:c53e` or `046d:b503`), excludes the other Logitech receiver, and keeps Bluetooth preferred over USB. The generic remote layer does not open or grab any device.
