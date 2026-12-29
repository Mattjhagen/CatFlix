# MattFlix dedicated tty4 session (prepared, not applied)

This directory contains the reversible files for the dedicated MattFlix
physical console session. Nothing here is active until the owner approves and
runs the installer.

The design does **not** enable getty autologin and does **not** start a login
shell on tty4. See `V2.5-DEDICATED-SESSION-SECURITY.md` in the repository root
for the security review, exact configuration, validation and rollback.

- `mattflix-tty4.service` — systemd service started as the normal MattFlix user
  (`matt`, never root) with `PAMName=login`, `TTYPath=/dev/tty4` and
  `StandardInput=tty`. It conflicts with `getty@tty4.service`, registers a
  logind TTY session on `seat0`/VT4 for fullscreen player return, and opens no
  shell.
- `mattflix-console-vt.service` — switches the physical console to `tty4` once
  after boot, leaving LightDM/Xorg `:0`, XRDP, SSH and all other gettys alone.
- `mattflix-spotlight-reconnect.service` and `.timer` — user timer that
  reconnects a paired, trusted `SPOTLIGHT` Bluetooth device only when present
  and exits cleanly when Bluetooth is unavailable.

The session helper is `scripts/catflix-tty4-session`. It runs the normal
`mattflix` launcher directly once on boot (last-channel resume through the
existing controller), keeps QuickLaunch/Spotlight active while idle, and shows
a minimal no-shell screen after `q`. Enter or a verified Spotlight Top
triple-click starts MattFlix again. Press Ctrl+Alt+F1 for an authenticated
login console. It never runs as root or in SSH, tmux, XRDP, X11 or Wayland.

Preview the system-level changes without changing anything:

```bash
/home/matt/CatFlix-consolidation/scripts/install-coldboot-recovery.sh --dry-run
```

Apply only after explicit owner approval:

```bash
/home/matt/CatFlix-consolidation/scripts/install-coldboot-recovery.sh --apply
```

Rollback removes only the files, markers and units created by this installer:

```bash
/home/matt/CatFlix-consolidation/scripts/install-coldboot-recovery.sh --rollback
```

See `V2.5-DEDICATED-SESSION-SECURITY.md` and
`V2.5-ACCEPTANCE-CONTINUATION.md` in the repository root for the current
verification record and proposed system changes.
