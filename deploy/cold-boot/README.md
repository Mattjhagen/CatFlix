# MattFlix V2.5 cold-boot recovery (prepared, not applied)

This directory contains the minimal, reversible boot files for the dedicated
MattFlix appliance behavior. Nothing here is active until the owner approves
and runs the installer.

- `getty@tty4.service.d/10-mattflix-autologin.conf` — automatic login only on
  physical `tty4` as the normal user (not root).
- `mattflix-console-vt.service` — switches the physical console to `tty4` once
  after boot, leaving LightDM/Xorg `:0`, XRDP, SSH and all other gettys alone.
- `mattflix-spotlight-reconnect.service` and `.timer` — user timer that
  reconnects a paired, trusted `SPOTLIGHT` Bluetooth device only when present
  and exits cleanly when Bluetooth is unavailable.

The shell auto-start helper is `scripts/catflix-coldboot.zsh`. It runs the
normal `mattflix` launcher once on a physical `tty4` login shell; the existing
controller starts local MattFlix with `--resume-last`, so the last watched
channel resumes. It never runs as root or in SSH, tmux, XRDP, X11 or Wayland.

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

See `V2.5-COLD-BOOT-RECOVERY.md` in the repository root for the full
verification record and proposed system changes.
