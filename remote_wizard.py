"""Settings > Remotes configuration wizard for MattFlix.

The wizard is an owner-only local UI: discovery is read-only sysfs inspection,
button testing observes normal terminal or Spotlight events, and assignments
are written to the private remote profile file.  It never opens or grabs an
unknown device and never invents G60S Pro or Cardputer hardware identifiers.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from engine import (
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    RED,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
    display_width,
)
from remotes import (
    ACTION_LABELS,
    CARDPUTER_FIRMWARE_URL,
    CARDPUTER_PROTOCOL_VERSION,
    VALID_ACTIONS,
    RemoteDevice,
    RemoteManager,
    evtest_calibration_lines,
    key_name_for,
    protocol_table,
)

# Keep the name available for callers that import it from this module.
EVTEST_LINES = evtest_calibration_lines()


def _clip(text: Any, width: int) -> str:
    clean = str(text or "")
    if width <= 0:
        return ""
    while clean and display_width(clean) > width:
        clean = clean[:-1]
    return clean


class RemoteWizardScreen:
    """Small modal wizard used by MattFlixApp Settings > Remotes."""

    def __init__(self, manager: RemoteManager) -> None:
        self.manager = manager
        self.view = "profiles"
        self.selected = 0
        self.profile_id: Optional[str] = None
        self.action_selected = 0
        self.pending_action = ""
        self.discover_target = ""
        self.message = ""
        self.devices: List[RemoteDevice] = []
        self.last_test = "Press a remote or keyboard button."
        self.last_spotlight = ""
        self.refresh()

    # -- data helpers --------------------------------------------------------
    def refresh(self) -> None:
        self.devices = self.manager.discover_devices()
        self.manager.refresh_status(self.devices)

    def _rows(self) -> List[Tuple[str, str]]:
        if self.view == "profiles":
            rows: List[Tuple[str, str]] = []
            for profile in self.manager.list_profiles():
                status = self.manager.status_text(profile.profile_id)
                enabled = "ON" if profile.enabled else "OFF"
                rows.append((f"{profile.name.upper()} [{enabled}]", status))
            rows.extend(
                [
                    ("DISCOVER DEVICES", f"{len(self.devices)} FOUND - PRESS ENTER"),
                    ("TEST BUTTONS", "PRESS ENTER"),
                    ("RESTORE DEFAULTS", "ALL PROFILES - PRESS ENTER"),
                    ("CLOSE REMOTES", "PRESS ENTER"),
                ]
            )
            return rows
        if self.view == "profile" and self.profile_id:
            profile = self.manager.profile(self.profile_id)
            if profile is None:
                return []
            rows = [
                ("ENABLE PROFILE", "ON" if profile.enabled else "OFF"),
                ("TEST BUTTONS", "PRESS ENTER"),
            ]
            if profile.kind == "spotlight":
                rows.append(("EDIT ASSIGNMENTS", "LEGACY CONTEXTUAL MAPPING (PRESERVED)"))
            else:
                rows.append(("EDIT ASSIGNMENTS", f"{len(profile.bindings)} CUSTOM - PRESS ENTER"))
                rows.append(
                    (
                        "BIND DISCOVERED DEVICE",
                        "PRESS ENTER" if profile.kind in ("g60s_pro", "cardputer") else "NOT NEEDED",
                    )
                )
            rows.extend(
                [
                    ("RESTORE PROFILE DEFAULTS", "PRESS ENTER"),
                    ("BACK", "PRESS ENTER"),
                ]
            )
            return rows
        if self.view == "assign" and self.profile_id:
            profile = self.manager.profile(self.profile_id)
            if profile is None:
                return []
            rows = []
            for key_name, action in sorted(profile.bindings.items()):
                label = ACTION_LABELS.get(action, action).upper()
                rows.append((key_name, f"{label} - ENTER REASSIGNS, BACKSPACE REMOVES"))
            rows.extend(
                [
                    ("ADD ASSIGNMENT", "PRESS ENTER"),
                    ("RESTORE PROFILE DEFAULTS", "PRESS ENTER"),
                    ("BACK", "PRESS ENTER"),
                ]
            )
            return rows
        if self.view == "choose_action":
            return [(ACTION_LABELS.get(action, action).upper(), "") for action in VALID_ACTIONS]
        if self.view == "discover":
            rows = []
            for device in self.devices:
                status = device.kind.upper().replace("_", " ")
                detail = f"{status} · {device.transport}"
                if device.vendor or device.product:
                    detail += f" · {device.vendor}:{device.product}"
                rows.append((device.name.upper(), detail))
            rows.append(("REFRESH DISCOVERY", "PRESS ENTER"))
            rows.append(("BACK", "PRESS ENTER"))
            return rows
        return []

    def _set_view(self, view: str, selected: int = 0) -> None:
        self.view = view
        self.selected = max(0, int(selected))
        self.message = ""

    # -- input ---------------------------------------------------------------
    def handle_key(self, key: int) -> Optional[Dict[str, str]]:
        if self.view == "capture":
            if key in (27, curses_key("KEY_LEFT")):
                self._set_view("assign", self.action_selected)
                return None
            key_name = key_name_for(key)
            if not key_name or key_name in ("KEY_RESIZE",):
                return None
            if self.profile_id and self.manager.assign_button(self.profile_id, key_name, self.pending_action):
                label = ACTION_LABELS.get(self.pending_action, self.pending_action)
                self.message = f"{key_name} -> {label}"
            else:
                self.message = "ASSIGNMENT NOT SAVED"
            self._set_view("assign", self.action_selected)
            return None
        if self.view == "test":
            if key == 27:
                self._set_view("profile" if self.profile_id else "profiles")
                return None
            key_name = key_name_for(key)
            if not key_name:
                self.last_test = "Key was ignored."
                return None
            translation = self.manager.preview_key(key)
            if translation.action:
                result = "ACTION: " + ACTION_LABELS.get(translation.action, translation.action).upper()
                result += f" ({translation.source_profile})"
            else:
                result = "PASS-THROUGH STANDARD SHORTCUT"
            self.last_test = f"{key_name} -> {result}"
            return None
        rows = self._rows()
        if not rows:
            self._set_view("profiles")
            return None
        if key in (curses_key("KEY_UP"), ord("k"), ord("K")):
            self.selected = (self.selected - 1) % len(rows)
            return None
        if key in (curses_key("KEY_DOWN"), ord("j"), ord("J")):
            self.selected = (self.selected + 1) % len(rows)
            return None
        if key == curses_key("KEY_HOME"):
            self.selected = 0
            return None
        if key == curses_key("KEY_END"):
            self.selected = len(rows) - 1
            return None
        if key == 27:
            return self._go_back()
        if key in (curses_key("KEY_BACKSPACE"), 127, 8):
            if self.view == "assign" and self.profile_id:
                profile = self.manager.profile(self.profile_id)
                bindings = sorted(profile.bindings) if profile else []
                if self.selected < len(bindings):
                    self.manager.remove_binding(self.profile_id, bindings[self.selected])
                    self.message = "ASSIGNMENT REMOVED"
                    self.selected = max(0, min(self.selected, max(0, len(bindings) - 1)))
            return None
        if key in (10, 13, curses_key("KEY_ENTER"), ord(" ")):
            return self._activate()
        return None

    def handle_spotlight(self, kind: str) -> Optional[Dict[str, str]]:
        mapped = {
            "next": curses_key("KEY_DOWN"),
            "back": curses_key("KEY_UP"),
            "pointer_single": 10,
            "pointer_double": 27,
        }.get(str(kind or ""))
        if self.view == "capture" and str(kind or ""):
            profile = self.manager.profile(self.profile_id or "")
            special = {
                "next": "SPOTLIGHT_NEXT",
                "back": "SPOTLIGHT_BACK",
                "pointer_single": "SPOTLIGHT_TOP",
                "pointer_double": "SPOTLIGHT_TOP_DOUBLE",
            }.get(str(kind or ""))
            if profile is not None and special and self.pending_action:
                name = special
                if self.manager.assign_button(profile.profile_id, name, self.pending_action):
                    self.message = f"{name} -> {ACTION_LABELS.get(self.pending_action, self.pending_action)}"
                self._set_view("assign", self.action_selected)
            return None
        if self.view == "test":
            self.last_test = f"SPOTLIGHT_{str(kind or '').upper()} observed"
            self.last_spotlight = str(kind or "")
            return None
        if mapped is not None:
            return self.handle_key(mapped)
        return None

    def _go_back(self) -> Optional[Dict[str, str]]:
        self.message = ""
        if self.view in ("profile", "discover", "test"):
            self._set_view("profiles")
            self.profile_id = None
            self.discover_target = ""
            return None
        if self.view in ("assign", "choose_action", "capture"):
            self._set_view("profile")
            return None
        return {"action": "close"}

    def _activate(self) -> Optional[Dict[str, str]]:
        if self.view == "profiles":
            profiles = self.manager.list_profiles()
            if self.selected < len(profiles):
                self.profile_id = profiles[self.selected].profile_id
                self._set_view("profile")
                return None
            index = self.selected - len(profiles)
            if index == 0:
                self.refresh()
                self._set_view("discover")
            elif index == 1:
                self.profile_id = None
                self._set_view("test")
            elif index == 2:
                self.manager.restore_all_defaults()
                self.refresh()
                self.message = "DEFAULTS RESTORED"
            elif index == 3:
                return {"action": "close"}
            return None
        if self.view == "profile" and self.profile_id:
            profile = self.manager.profile(self.profile_id)
            if profile is None:
                self._set_view("profiles")
                return None
            if self.selected == 0:
                self.manager.toggle_enabled(self.profile_id)
                self.message = "PROFILE " + ("ENABLED" if profile.enabled else "DISABLED")
                self.refresh()
            elif self.selected == 1:
                self._set_view("test")
            elif profile.kind == "spotlight":
                if self.selected == 2:
                    self.message = "SPOTLIGHT USES ITS VERIFIED CONTEXTUAL MAPPING"
                elif self.selected == 3:
                    self.manager.restore_profile_defaults(self.profile_id)
                    self.refresh()
                    self.message = "PROFILE DEFAULTS RESTORED"
                elif self.selected == 4:
                    self._set_view("profiles")
            else:
                if self.selected == 2:
                    self._set_view("assign")
                elif self.selected == 3:
                    if profile.kind in ("g60s_pro", "cardputer"):
                        self.discover_target = self.profile_id
                        self.refresh()
                        self._set_view("discover")
                    else:
                        self.message = "BUILT-IN KEYBOARD/KEYPAD USES TERMINAL INPUT"
                elif self.selected == 4:
                    self.manager.restore_profile_defaults(self.profile_id)
                    self.refresh()
                    self.message = "PROFILE DEFAULTS RESTORED"
                elif self.selected == 5:
                    self._set_view("profiles")
            return None
        if self.view == "discover":
            if self.selected >= len(self.devices):
                if self.selected == len(self.devices):
                    self.refresh()
                    self.message = "DEVICE DISCOVERY REFRESHED"
                else:
                    self._set_view("profile" if self.profile_id else "profiles")
                return None
            device = self.devices[self.selected]
            if self.discover_target:
                if self.manager.bind_identity(self.discover_target, device):
                    self.message = f"BOUND {device.name.upper()}"
                    self.refresh()
                    self._set_view("profile")
                else:
                    self.message = "THIS DEVICE CANNOT BE BOUND TO THAT PROFILE"
            else:
                self.message = "OPEN A G60S PRO OR CARDPUTER PROFILE TO BIND A CANDIDATE"
            return None
        if self.view == "assign" and self.profile_id:
            profile = self.manager.profile(self.profile_id)
            if profile is None:
                self._set_view("profiles")
                return None
            bindings = sorted(profile.bindings.items())
            if self.selected < len(bindings):
                key_name, action = bindings[self.selected]
                self.pending_action = action
                self.action_selected = self.selected
                self.view = "capture"
                self.message = f"PRESS A BUTTON FOR {ACTION_LABELS.get(action, action).upper()}"
            elif self.selected == len(bindings):
                self.action_selected = 0
                self._set_view("choose_action")
            elif self.selected == len(bindings) + 1:
                self.manager.restore_profile_defaults(self.profile_id)
                self.refresh()
                self.message = "PROFILE DEFAULTS RESTORED"
                self._set_view("profile")
            elif self.selected == len(bindings) + 2:
                self._set_view("profile")
            return None
        if self.view == "choose_action":
            self.pending_action = VALID_ACTIONS[self.selected]
            self.view = "capture"
            self.message = f"PRESS A BUTTON FOR {ACTION_LABELS.get(self.pending_action, self.pending_action).upper()}"
            return None
        return None

    # -- rendering -----------------------------------------------------------
    def render(self, frame: Any) -> None:
        w, h = frame.w, frame.h
        ascii_only = bool(getattr(frame, "ascii_only", False))
        frame.clear()
        frame.bg_style = None
        brand = "> MATTFLIX" if ascii_only else "▶ MATTFLIX"
        x = frame.text(1, 0, brand, YELLOW, max_width=max(1, w - 2))
        frame.text(x + 2, 0, "SETTINGS / REMOTES", CYAN, max_width=max(1, w - x - 3))
        frame.hline(1, 1, w - 2, "=" if ascii_only else "─", DIM)

        if self.view == "test":
            self._render_test(frame)
            return
        if self.view == "capture":
            title = "REMOTES · PRESS A BUTTON" if not ascii_only else "REMOTES - PRESS A BUTTON"
            frame.text(2, 3, _clip(title, w - 4), YELLOW, max_width=max(1, w - 4))
            frame.text(2, 5, _clip(f"ASSIGN: {ACTION_LABELS.get(self.pending_action, self.pending_action).upper()}", w - 4), WHITE, max_width=max(1, w - 4))
            frame.text(2, 7, _clip("Press a key or a remote button. Esc cancels.", w - 4), SKY, max_width=max(1, w - 4))
            if self.message:
                frame.text(2, 9, _clip(self.message, w - 4), GREEN, max_width=max(1, w - 4))
            return
        rows = self._rows()
        if not rows:
            rows = [("NO REMOTE SETTINGS", "")]
        self.selected = max(0, min(len(rows) - 1, self.selected))
        top = 3
        row_height = 1
        detail_y = min(h - 5, top + len(rows) + 2)
        visible = max(1, detail_y - top - 1)
        start = 0
        if self.selected >= visible:
            start = self.selected - visible + 1
        marker = ">" if ascii_only else "▶"
        for offset, (label, value) in enumerate(rows[start:start + visible]):
            idx = start + offset
            y = top + offset
            line = f"{label}" + (f"  ·  {value}" if value else "")
            if idx == self.selected:
                frame.fill(1, y, max(1, w - 2), 1, " ", SELECT_BAR)
                frame.text(2, y, _clip(f"{marker} {line}", w - 4), SELECT_BAR, max_width=max(1, w - 4))
            else:
                frame.text(2, y, _clip(f"  {line}", w - 4), WHITE, max_width=max(1, w - 4))

        detail = ""
        if self.view == "profiles":
            detail = "Simultaneous profiles are active; duplicate actions are suppressed for 100 ms."
        elif self.view == "profile" and self.profile_id:
            profile = self.manager.profile(self.profile_id)
            if profile is not None:
                if profile.kind == "g60s_pro":
                    detail = "G60S Pro: no hardware ID is guessed. Run evtest, then bind the observed device."
                elif profile.kind == "cardputer":
                    detail = f"Cardputer {CARDPUTER_PROTOCOL_VERSION}: {CARDPUTER_FIRMWARE_URL}"
                elif profile.kind == "spotlight":
                    detail = "Spotlight behavior is preserved: Middle=Up/previous, Bottom=Down/next, Top=contextual."
                else:
                    detail = "Built-in keyboard/keypad shortcuts pass through; bindings are optional."
        elif self.view == "assign":
            detail = "Enter reassigns; Backspace removes. Restore defaults removes all custom bindings."
        elif self.view == "choose_action":
            detail = "Choose an action, then press the physical button for it."
        elif self.view == "discover":
            detail = "Read-only sysfs discovery. Select a device from a profile to bind its observed identity."
        if detail and detail_y < h - 3:
            frame.text(2, detail_y, _clip(detail, w - 4), SKY, max_width=max(1, w - 4))
        if self.message and detail_y + 1 < h - 2:
            frame.text(2, detail_y + 1, _clip(self.message, w - 4), GREEN, max_width=max(1, w - 4))
        if w >= 70 and h >= 26 and self.view == "profiles":
            frame.text(2, h - 4, _clip("Protocol: " + ", ".join(sorted(set(f"{k}->{a}" for k, a in [
                ("F1", "guide"), ("F6", "channel +"), ("F7", "channel -"), ("G", "home"),
                ("Z", "last"), ("Space", "pause"), ("0-9", "tune"),
            ]))), w - 4), DIM, max_width=max(1, w - 4))
        hint = "UP/DOWN CHOOSE  ENTER SELECT  ESC BACK" if not ascii_only else "^v CHOOSE  ENTER SELECT  ESC BACK"
        frame.text(2, h - 2, _clip(hint, w - 4), CYAN, max_width=max(1, w - 4))

    def _render_test(self, frame: Any) -> None:
        w, h = frame.w, frame.h
        title = "REMOTES · BUTTON TEST" if not getattr(frame, "ascii_only", False) else "REMOTES - BUTTON TEST"
        frame.text(2, 3, _clip(title, w - 4), YELLOW, max_width=max(1, w - 4))
        if self.profile_id:
            profile = self.manager.profile(self.profile_id)
            if profile is not None:
                frame.text(2, 4, _clip(f"PROFILE: {profile.name.upper()}", w - 4), SKY, max_width=max(1, w - 4))
        frame.text(2, 6, _clip(self.last_test, w - 4), WHITE, max_width=max(1, w - 4))
        if self.last_spotlight:
            frame.text(2, 7, _clip(f"SPOTLIGHT EVENT: {self.last_spotlight}", w - 4), CYAN, max_width=max(1, w - 4))
        frame.text(2, 9, _clip("Press keys or remote buttons. Existing shortcuts are shown as PASS-THROUGH.", w - 4), DIM, max_width=max(1, w - 4))
        frame.text(2, 10, _clip("Custom assignments and duplicate suppression are shown here too.", w - 4), DIM, max_width=max(1, w - 4))
        yield_y = 12
        for line in evtest_calibration_lines()[1:5]:
            if yield_y >= h - 3:
                break
            frame.text(2, yield_y, _clip(line, w - 4), SKY, max_width=max(1, w - 4))
            yield_y += 1
        frame.text(2, h - 2, _clip("PRESS BUTTONS TO TEST  ESC BACK", w - 4), CYAN, max_width=max(1, w - 4))


def curses_key(name: str) -> int:
    import curses

    return int(getattr(curses, name, -1))


__all__ = ["RemoteWizardScreen"]
