#!/usr/bin/env bash
# Prepare or install the optional dedicated MattFlix tty4 cold-boot session.
#
# Default is a dry-run plan only. Nothing is changed without --apply.
# Run as the normal MattFlix user, never as root; sudo is used only for the
# small system-level unit files. The session runs MattFlix directly as the
# normal user without getty autologin or an unrestricted login shell.
# --rollback removes only the files and units created by this installer and
# preserves all other services, consoles, SSH, XRDP, LightDM and Bluetooth.
set -euo pipefail

SCRIPT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_USER="${CATFLIX_COLDBOOT_USER:-$(id -un)}"
HOME_DIR="${HOME:-/home/$TARGET_USER}"
SYSTEMD_DIR="${CATFLIX_SYSTEMD_DIR:-/etc/systemd/system}"
ZSHRC="${CATFLIX_ZSHRC:-$HOME_DIR/.zshrc}"
USER_CONFIG_DIR="${CATFLIX_CONFIG_DIR:-$HOME_DIR/.config/catflix}"
USER_HELPER_DIR="${CATFLIX_USER_HELPER_DIR:-$HOME_DIR/.local/libexec/catflix-boot}"
USER_UNIT_DIR="${CATFLIX_USER_UNIT_DIR:-$HOME_DIR/.config/systemd/user}"
BACKUP_ROOT="${CATFLIX_BACKUP_ROOT:-$HOME_DIR/.local/share/catflix-deployment-backups}"
SYSTEMCTL="${CATFLIX_SYSTEMCTL:-systemctl}"
SUDO="${CATFLIX_SUDO:-sudo}"
LEGACY_START_MARK="# >>> MattFlix cold-boot recovery (V2.5 tty4 only) >>>"
LEGACY_END_MARK="# <<< MattFlix cold-boot recovery (V2.5 tty4 only) <<<"
MODE="apply"
DRY_RUN=1

usage() {
    cat <<'EOF'
Usage: scripts/install-coldboot-recovery.sh [options]

  --dry-run    Print the planned changes without changing any file (default)
  --apply      Back up and install the dedicated tty4 session and user timer
  --rollback   Remove only the files/units created by this installer
  -h, --help   Show this help

The installer does not enable tty4 autologin and installs no login shell.
systemd starts mattflix-tty4.service as the normal MattFlix user with
PAMName=login on /dev/tty4. The user session runs MattFlix directly, keeps
QuickLaunch/Spotlight and the Bluetooth reconnect timer, and shows a minimal
idle screen after MattFlix exits. No shell is exposed.

The installer never stops tty4 or changes tty1/tty2/tty3/tty5/tty6,
LightDM, XRDP, SSH, Bluetooth configuration or R510. Changes take effect on
the next cold boot; the current tty4 session is preserved.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        --apply) MODE="apply"; DRY_RUN=0; shift ;;
        --rollback) MODE="rollback"; DRY_RUN=0; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ ${EUID:-$(id -u)} -eq 0 ]]; then
    echo "Run this installer as $TARGET_USER, not root." >&2
    exit 1
fi
if [[ -z $TARGET_USER || $TARGET_USER == "root" ]]; then
    echo "Refusing to configure root as the MattFlix user." >&2
    exit 1
fi
if ! TARGET_UID="$(id -u "$TARGET_USER" 2>/dev/null)" || [[ ! $TARGET_UID =~ ^[0-9]+$ || $TARGET_UID -eq 0 ]]; then
    echo "Cannot resolve a non-root UID for $TARGET_USER." >&2
    exit 1
fi

log() {
    printf '%s\n' "$*"
}

run_dry() {
    if [[ $DRY_RUN -eq 1 ]]; then
        log "[dry-run] $*"
    else
        "$@"
    fi
}

run_systemctl_system() {
    if [[ $DRY_RUN -eq 1 ]]; then
        log "[dry-run] systemctl $*"
        return 0
    fi
    if [[ -w $SYSTEMD_DIR ]]; then
        "$SYSTEMCTL" "$@"
    else
        "$SUDO" "$SYSTEMCTL" "$@"
    fi
}

run_systemctl_user() {
    if [[ $DRY_RUN -eq 1 ]]; then
        log "[dry-run] systemctl --user $*"
        return 0
    fi
    "$SYSTEMCTL" --user "$@"
}

render_system_template() {
    local src="$1" dst="$2"
    sed \
        -e "s|@TARGET_USER@|$TARGET_USER|g" \
        -e "s|@TARGET_HOME@|$HOME_DIR|g" \
        -e "s|@TARGET_UID@|$TARGET_UID|g" \
        "$src" > "$dst"
}

install_system_file() {
    local src="$1" dst="$2" template="${3:-1}"
    log "install system file: $dst"
    if [[ $DRY_RUN -eq 1 ]]; then
        return 0
    fi
    local tmp
    tmp="$(mktemp)"
    if [[ $template -eq 1 ]]; then
        render_system_template "$src" "$tmp"
    else
        cp "$src" "$tmp"
    fi
    if [[ -w $SYSTEMD_DIR ]]; then
        install -D -m 0644 "$tmp" "$dst"
    else
        "$SUDO" install -D -m 0644 "$tmp" "$dst"
    fi
    rm -f "$tmp"
}

remove_system_file() {
    local path="$1"
    if [[ $DRY_RUN -eq 1 ]]; then
        log "[dry-run] remove system file: $path"
        return 0
    fi
    if [[ -e $path || -L $path ]]; then
        if [[ -w "$(dirname "$path")" ]]; then
            rm -f "$path"
        else
            "$SUDO" rm -f "$path"
        fi
    fi
}

remove_system_dir_if_empty() {
    local dir="$1"
    if [[ $DRY_RUN -eq 1 ]]; then
        log "[dry-run] remove directory if empty: $dir"
        return 0
    fi
    if [[ -d $dir ]]; then
        if [[ -w "$(dirname "$dir")" ]]; then
            rmdir "$dir" 2>/dev/null || true
        else
            "$SUDO" rmdir "$dir" 2>/dev/null || true
        fi
    fi
}

strip_zshrc_block() {
    local src="$1" dst="$2"
    awk -v start="$LEGACY_START_MARK" -v end="$LEGACY_END_MARK" '
        $0 == start {skip=1; next}
        $0 == end {skip=0; next}
        !skip {print}
    ' "$src" > "$dst"
}

has_legacy_zshrc_block() {
    [[ -f $1 ]] && grep -Fq -- "$LEGACY_START_MARK" "$1"
}

strip_legacy_zshrc_block() {
    local file="$1"
    has_legacy_zshrc_block "$file" || return 0
    local tmp
    tmp="$(mktemp)"
    strip_zshrc_block "$file" "$tmp"
    log "remove legacy tty4 login-shell cold-boot block: $file"
    if [[ $DRY_RUN -eq 0 ]]; then
        cat "$tmp" > "$file"
    else
        log "[dry-run] strip legacy cold-boot block from: $file"
    fi
    rm -f "$tmp"
}

install_user_file() {
    local src="$1" dst="$2" mode="$3"
    log "install user file ($mode): $dst"
    if [[ $DRY_RUN -eq 1 ]]; then
        return 0
    fi
    install -D -m "$mode" "$src" "$dst"
}

remove_user_file() {
    local path="$1"
    if [[ $DRY_RUN -eq 1 ]]; then
        log "[dry-run] remove user file: $path"
        return 0
    fi
    rm -f "$path"
}

SESSION_SRC="$SCRIPT_ROOT/scripts/catflix-tty4-session"
TTY4_SRC="$SCRIPT_ROOT/deploy/cold-boot/mattflix-tty4.service"
VT_SRC="$SCRIPT_ROOT/deploy/cold-boot/mattflix-console-vt.service"
RECONNECT_SRC_SERVICE="$SCRIPT_ROOT/deploy/cold-boot/mattflix-spotlight-reconnect.service"
RECONNECT_SRC_TIMER="$SCRIPT_ROOT/deploy/cold-boot/mattflix-spotlight-reconnect.timer"
RECONNECT_SRC="$SCRIPT_ROOT/scripts/catflix-spotlight-reconnect"

for required in "$SESSION_SRC" "$TTY4_SRC" "$VT_SRC" "$RECONNECT_SRC_SERVICE" "$RECONNECT_SRC_TIMER" "$RECONNECT_SRC"; do
    if [[ ! -f $required ]]; then
        echo "Missing cold-boot source file: $required" >&2
        exit 1
    fi
done

TTY4_DST="$SYSTEMD_DIR/mattflix-tty4.service"
VT_DST="$SYSTEMD_DIR/mattflix-console-vt.service"
LEGACY_GETTY_DST="$SYSTEMD_DIR/getty@tty4.service.d/10-mattflix-autologin.conf"
RECONNECT_SERVICE_DST="$USER_UNIT_DIR/mattflix-spotlight-reconnect.service"
RECONNECT_TIMER_DST="$USER_UNIT_DIR/mattflix-spotlight-reconnect.timer"
STATE_FILE="$USER_CONFIG_DIR/coldboot.enabled"

if [[ $MODE == "apply" ]]; then
    log "MattFlix dedicated tty4 session plan"
    log "  user: $TARGET_USER (UID $TARGET_UID; MattFlix will never run as root)"
    log "  release: $SCRIPT_ROOT"
    log "  system unit directory: $SYSTEMD_DIR"
    log "  session: mattflix-tty4.service (PAMName=login, TTYPath=/dev/tty4, no getty autologin, no login shell)"
    log "  zsh startup file: $ZSHRC (unchanged; only legacy cold-boot block, if any, is removed)"
    if [[ $DRY_RUN -eq 0 ]]; then
        timestamp="$(date +%Y%m%d-%H%M%S)"
        backup_dir="$BACKUP_ROOT/coldboot-$timestamp"
        install -d -m 0700 "$backup_dir"
        if [[ -f $ZSHRC ]]; then
            cp -p "$ZSHRC" "$backup_dir/zshrc.before"
        fi
        if [[ -f $STATE_FILE ]]; then
            cp -p "$STATE_FILE" "$backup_dir/coldboot.enabled.before"
        fi
        mkdir -p "$BACKUP_ROOT"
        printf '%s\n' "$backup_dir" > "$BACKUP_ROOT/coldboot-latest"
        log "  backup: $backup_dir"
    fi

    # Never keep a tty4 getty autologin drop-in from the earlier plan.
    remove_system_file "$LEGACY_GETTY_DST"
    remove_system_dir_if_empty "$SYSTEMD_DIR/getty@tty4.service.d"

    install_system_file "$TTY4_SRC" "$TTY4_DST" 1
    install_system_file "$VT_SRC" "$VT_DST" 1
    install_user_file "$SESSION_SRC" "$USER_HELPER_DIR/catflix-tty4-session" 0755
    install_user_file "$RECONNECT_SRC" "$USER_HELPER_DIR/catflix-spotlight-reconnect" 0755
    install_user_file "$RECONNECT_SRC_SERVICE" "$RECONNECT_SERVICE_DST" 0644
    install_user_file "$RECONNECT_SRC_TIMER" "$RECONNECT_TIMER_DST" 0644
    if [[ $DRY_RUN -eq 0 ]]; then
        install -d -m 0700 "$USER_CONFIG_DIR"
        umask 077
        printf 'enabled\n' > "$STATE_FILE"
        chmod 0600 "$STATE_FILE"
    else
        log "[dry-run] enable state file (0600): $STATE_FILE"
    fi
    strip_legacy_zshrc_block "$ZSHRC"
    run_systemctl_system daemon-reload
    run_systemctl_system disable getty@tty4.service
    run_systemctl_system enable mattflix-tty4.service mattflix-console-vt.service
    run_systemctl_user daemon-reload
    run_systemctl_user enable --now mattflix-spotlight-reconnect.timer
    log "Dedicated tty4 session prepared. The current tty4 session is not stopped or changed."
    log "No unrestricted autologin is installed. No interactive shell starts on tty4."
    log "Changes take effect on the next cold boot."
    if [[ $DRY_RUN -eq 0 ]]; then
        log "Backup: $backup_dir"
    fi
    log "Rollback: $SCRIPT_ROOT/scripts/install-coldboot-recovery.sh --rollback"
    exit 0
fi

log "MattFlix dedicated tty4 session rollback"
run_systemctl_system disable --now mattflix-tty4.service mattflix-console-vt.service
run_systemctl_user disable --now mattflix-spotlight-reconnect.timer
remove_system_file "$LEGACY_GETTY_DST"
remove_system_dir_if_empty "$SYSTEMD_DIR/getty@tty4.service.d"
remove_system_file "$TTY4_DST"
remove_system_file "$VT_DST"
run_systemctl_system daemon-reload
remove_system_file "$RECONNECT_TIMER_DST"
remove_system_file "$RECONNECT_SERVICE_DST"
run_systemctl_user daemon-reload
remove_user_file "$USER_HELPER_DIR/catflix-tty4-session"
remove_user_file "$USER_HELPER_DIR/catflix-spotlight-reconnect"
if [[ $DRY_RUN -eq 0 ]]; then
    rmdir "$USER_HELPER_DIR" 2>/dev/null || true
fi
remove_user_file "$STATE_FILE"
strip_legacy_zshrc_block "$ZSHRC"
log "Rollback complete. Other virtual consoles, SSH, XRDP, LightDM, QuickLaunch and Bluetooth configuration were not changed."
