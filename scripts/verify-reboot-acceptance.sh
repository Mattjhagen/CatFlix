#!/usr/bin/env bash
# Read-only post-reboot acceptance check for the prepared MattFlix cold-boot setup.
# Run as the normal MattFlix user from SSH or the tty4 shell. No sudo, no writes.
set -u

TARGET_TTY="${CATFLIX_BOOT_TTY:-/dev/tty4}"
RELEASE_ROOT="${CATFLIX_RELEASE_ROOT:-/home/matt/CatFlix-release-v2.5}"
USER_NAME="$(id -un)"
PASS=0
FAIL=0
WARN=0

ok() { printf 'PASS: %s\n' "$*"; PASS=$((PASS + 1)); }
bad() { printf 'FAIL: %s\n' "$*"; FAIL=$((FAIL + 1)); }
warn() { printf 'WARN: %s\n' "$*"; WARN=$((WARN + 1)); }

echo "=== MattFlix post-reboot acceptance check ==="
echo "user=$USER_NAME tty=$TARGET_TTY release=$RELEASE_ROOT"

active_vt="$(cat /sys/class/tty/tty0/active 2>/dev/null || true)"
if [[ "$active_vt" == "tty4" ]]; then
    ok "physical console active VT is tty4"
else
    bad "physical console active VT is '${active_vt:-unknown}' (expected tty4)"
fi

geometry="$(stty -F "$TARGET_TTY" -a 2>/dev/null | head -1 || true)"
if [[ "$geometry" == *"rows 30"* && "$geometry" == *"columns 80"* ]]; then
    ok "tty4 geometry is 80x30"
else
    bad "tty4 geometry check: ${geometry:-unavailable}"
fi

root_apps="$(ps -eo user=,args= | awk '$1 == "root" && ($0 ~ /catflix\.py/ || $0 ~ /vulnwatch-catflix/) {print $0}')"
if [[ -z "$root_apps" ]]; then
    ok "no MattFlix/VulnWatch process is running as root"
else
    bad "MattFlix/VulnWatch runs as root: $root_apps"
fi

catflix_count="$(ps -eo user=,args= | awk -v u="$USER_NAME" '$1 == u && $0 ~ /\/catflix\.py( |$)/ {print $0}' | grep -c . || true)"
if [[ "$catflix_count" -le 1 ]]; then
    ok "at most one MattFlix catflix.py instance is running (count=$catflix_count)"
else
    bad "duplicate MattFlix instances detected (count=$catflix_count)"
fi

tty4_apps="$(ps -eo user=,tty=,args= | awk -v u="$USER_NAME" -v t="$(basename "$TARGET_TTY")" '$1 == u && $2 == t && ($0 ~ /catflix\.py/ || $0 ~ /vulnwatch-catflix/) {print $0}')"
if [[ -n "$tty4_apps" ]]; then
    ok "MattFlix/VulnWatch is running as $USER_NAME on tty4"
else
    bad "MattFlix/VulnWatch is not running as $USER_NAME on tty4"
fi

quicklaunch_lock="/run/user/$(id -u)/catflix-quicklaunch.lock"
listener="$(pgrep -u "$(id -u)" -af 'catflix-quicklaunch.*listen.*--tty /dev/tty4' 2>/dev/null || true)"
if [[ -n "$tty4_apps" ]]; then
    ok "tty4 is showing MattFlix; QuickLaunch listener can resume after q (currently ${listener:-not running})"
elif [[ -n "$listener" ]]; then
    ok "QuickLaunch listener is active on tty4"
else
    bad "neither MattFlix nor a QuickLaunch listener is active on tty4 (lock path: $quicklaunch_lock)"
fi

if [[ -f /home/matt/.config/catflix/quicklaunch.enabled ]]; then
    ok "QuickLaunch enable state file exists (0600 expected)"
else
    bad "QuickLaunch enable state file is missing"
fi

if grep -q 'catflix-quicklaunch.zsh' /home/matt/.zshrc 2>/dev/null; then
    ok "QuickLaunch shell integration is present in ~/.zshrc"
else
    bad "QuickLaunch shell integration is missing from ~/.zshrc"
fi

if grep -q 'MattFlix cold-boot recovery' /home/matt/.zshrc 2>/dev/null; then
    ok "cold-boot recovery block is present in ~/.zshrc"
else
    bad "cold-boot recovery block is missing from ~/.zshrc"
fi

for path in \
    /etc/systemd/system/getty@tty4.service.d/10-mattflix-autologin.conf \
    /etc/systemd/system/mattflix-console-vt.service \
    /home/matt/.config/catflix/coldboot.enabled \
    /home/matt/.local/libexec/catflix-boot/catflix-coldboot.zsh \
    /home/matt/.local/libexec/catflix-boot/catflix-spotlight-reconnect; do
    if [[ -e "$path" ]]; then
        ok "present: $path"
    else
        bad "missing: $path"
    fi
done

if systemctl is-enabled getty@tty4.service >/dev/null 2>&1; then
    ok "getty@tty4.service is enabled"
else
    bad "getty@tty4.service is not enabled"
fi
if systemctl is-enabled mattflix-console-vt.service >/dev/null 2>&1; then
    ok "mattflix-console-vt.service is enabled"
else
    bad "mattflix-console-vt.service is not enabled"
fi

user_systemctl=(systemctl)
if [[ -z ${XDG_RUNTIME_DIR-} ]]; then
    export XDG_RUNTIME_DIR="/run/user/$(id -u)"
fi
if "${user_systemctl[@]}" --user is-active --quiet mattflix-spotlight-reconnect.timer 2>/dev/null; then
    ok "mattflix-spotlight-reconnect.timer is active for $USER_NAME"
else
    warn "mattflix-spotlight-reconnect.timer is not active for $USER_NAME"
fi

state_last="$(python3 - <<'PY' 2>/dev/null || true
import json, pathlib
p = pathlib.Path.home() / ".config/catflix/state.json"
try:
    d = json.loads(p.read_text())
    print(d.get("last_channel", ""))
except Exception:
    print("")
PY
)"
if [[ -n "$state_last" ]]; then
    ok "saved last channel is '$state_last' (visual confirmation required on tty4)"
else
    warn "saved last channel unavailable in state.json"
fi

spotlight_connected="$(bluetoothctl devices Connected 2>/dev/null | grep -c ' SPOTLIGHT' || true)"
if [[ "$spotlight_connected" -ge 1 ]]; then
    ok "trusted SPOTLIGHT Bluetooth device is connected"
else
    warn "SPOTLIGHT Bluetooth device is not connected (MattFlix should continue without blocking)"
fi

if timeout 8 ssh -o BatchMode=yes -o ConnectTimeout=4 r510 'hostname' >/dev/null 2>&1; then
    ok "R510 read-only SSH is reachable"
else
    warn "R510 is unavailable (MattFlix should continue with local channels)"
fi

for svc in ssh xrdp xrdp-sesman lightdm bluetooth; do
    if systemctl is-active --quiet "$svc"; then
        ok "service active: $svc"
    else
        bad "service not active: $svc"
    fi
done

if ss -ltn 2>/dev/null | grep -q ':3389 '; then
    ok "XRDP port 3389 is listening"
else
    bad "XRDP port 3389 is not listening"
fi

if systemctl is-active --quiet getty@tty1.service; then
    ok "getty@tty1.service remains active (other virtual console preserved)"
else
    warn "getty@tty1.service is not active (check tty1 manually)"
fi

echo "=== Summary: PASS=$PASS WARN=$WARN FAIL=$FAIL ==="
if [[ "$FAIL" -gt 0 ]]; then
    exit 1
fi
exit 0
