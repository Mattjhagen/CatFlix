#!/usr/bin/env bash
# Prepare or install the optional MattFlix cold-boot recovery configuration.
#
# Default is a dry-run plan only. Nothing is changed without --apply.
# Run as the normal MattFlix user, never as root; sudo is used only for the
# small system-level unit files. --rollback removes only the files and units
# created by this installer and preserves all other services and consoles.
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
START_MARK="# >>> MattFlix cold-boot recovery (V2.5 tty4 only) >>>"
END_MARK="# <<< MattFlix cold-boot recovery (V2.5 tty4 only) <<<"
MODE="apply"
DRY_RUN=1

usage() {
    cat <<'EOF'
Usage: scripts/install-coldboot-recovery.sh [options]

  --dry-run    Print the planned changes without changing any file (default)
  --apply      Back up, install files and enable the boot configuration
  --rollback   Remove only the files/units created by this installer
  -h, --help   Show this help

The installer never stops tty4 or changes tty1/tty2/tty3/tty5/tty6,
LightDM, XRDP, SSH, Bluetooth configuration or R510. MattFlix runs as the
normal user from getty@tty4 autologin, never as root. Changes take effect on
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

install_system_file() {
    local src="$1" dst="$2" substitution="${3:-}"
    log "install system file: $dst"
    if [[ $DRY_RUN -eq 1 ]]; then
        return 0
    fi
    local tmp
    tmp="$(mktemp)"
    if [[ -n $substitution ]]; then
        sed "s/@TARGET_USER@/$substitution/g" "$src" > "$tmp"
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
    awk -v start="$START_MARK" -v end="$END_MARK" '
        $0 == start {skip=1; next}
        $0 == end {skip=0; next}
        !skip {print}
    ' "$src" > "$dst"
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

write_zshrc_block() {
    local file="$1"
    local tmp
    tmp="$(mktemp)"
    if [[ -f $file ]]; then
        strip_zshrc_block "$file" "$tmp"
    else
        : > "$tmp"
    fi
    cat >> "$tmp" <<EOF

$START_MARK
if [[ -r "$USER_HELPER_DIR/catflix-coldboot.zsh" ]]; then
    source "$USER_HELPER_DIR/catflix-coldboot.zsh"
    _catflix_coldboot_resume || true
fi
$END_MARK
EOF
    log "update zshrc block: $file"
    if [[ $DRY_RUN -eq 0 ]]; then
        cat "$tmp" > "$file"
    fi
    rm -f "$tmp"
}

GETTY_SRC="$SCRIPT_ROOT/deploy/cold-boot/getty@tty4.service.d/10-mattflix-autologin.conf"
VT_SRC="$SCRIPT_ROOT/deploy/cold-boot/mattflix-console-vt.service"
RECONNECT_SRC_SERVICE="$SCRIPT_ROOT/deploy/cold-boot/mattflix-spotlight-reconnect.service"
RECONNECT_SRC_TIMER="$SCRIPT_ROOT/deploy/cold-boot/mattflix-spotlight-reconnect.timer"
COLD_BOOT_SRC="$SCRIPT_ROOT/scripts/catflix-coldboot.zsh"
RECONNECT_SRC="$SCRIPT_ROOT/scripts/catflix-spotlight-reconnect"

for required in "$GETTY_SRC" "$VT_SRC" "$RECONNECT_SRC_SERVICE" "$RECONNECT_SRC_TIMER" "$COLD_BOOT_SRC" "$RECONNECT_SRC"; do
    if [[ ! -f $required ]]; then
        echo "Missing cold-boot source file: $required" >&2
        exit 1
    fi
done

GETTY_DST="$SYSTEMD_DIR/getty@tty4.service.d/10-mattflix-autologin.conf"
VT_DST="$SYSTEMD_DIR/mattflix-console-vt.service"
RECONNECT_SERVICE_DST="$USER_UNIT_DIR/mattflix-spotlight-reconnect.service"
RECONNECT_TIMER_DST="$USER_UNIT_DIR/mattflix-spotlight-reconnect.timer"
STATE_FILE="$USER_CONFIG_DIR/coldboot.enabled"

if [[ $MODE == "apply" ]]; then
    log "MattFlix cold-boot recovery plan"
    log "  user: $TARGET_USER (MattFlix will never run as root)"
    log "  release: $SCRIPT_ROOT"
    log "  system unit directory: $SYSTEMD_DIR"
    log "  zsh startup file: $ZSHRC"
    if [[ $DRY_RUN -eq 0 ]]; then
        timestamp="$(date +%Y%m%d-%H%M%S)"
        backup_dir="$BACKUP_ROOT/coldboot-$timestamp"
        mkdir -p "$backup_dir"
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

    install_system_file "$GETTY_SRC" "$GETTY_DST" "$TARGET_USER"
    install_system_file "$VT_SRC" "$VT_DST"
    install_user_file "$COLD_BOOT_SRC" "$USER_HELPER_DIR/catflix-coldboot.zsh" 0644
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
    write_zshrc_block "$ZSHRC"
    run_systemctl_system daemon-reload
    run_systemctl_system enable getty@tty4.service mattflix-console-vt.service
    run_systemctl_user daemon-reload
    run_systemctl_user enable --now mattflix-spotlight-reconnect.timer
    log "Cold-boot recovery prepared. The current tty4 session is not stopped."
    log "Changes take effect on the next cold boot."
    if [[ $DRY_RUN -eq 0 ]]; then
        log "Backup: $backup_dir"
    fi
    log "Rollback: $SCRIPT_ROOT/scripts/install-coldboot-recovery.sh --rollback"
    exit 0
fi

log "MattFlix cold-boot recovery rollback"
remove_system_file "$GETTY_DST"
remove_system_dir_if_empty "$SYSTEMD_DIR/getty@tty4.service.d"
remove_system_file "$VT_DST"
run_systemctl_system daemon-reload
run_systemctl_system disable mattflix-console-vt.service getty@tty4.service
run_systemctl_user disable --now mattflix-spotlight-reconnect.timer
remove_system_file "$RECONNECT_TIMER_DST"
remove_system_file "$RECONNECT_SERVICE_DST"
run_systemctl_user daemon-reload
remove_user_file "$USER_HELPER_DIR/catflix-coldboot.zsh"
remove_user_file "$USER_HELPER_DIR/catflix-spotlight-reconnect"
if [[ $DRY_RUN -eq 0 ]]; then
    rmdir "$USER_HELPER_DIR" 2>/dev/null || true
fi
remove_user_file "$STATE_FILE"
if [[ $DRY_RUN -eq 0 && -f $ZSHRC ]]; then
    tmp="$(mktemp)"
    strip_zshrc_block "$ZSHRC" "$tmp"
    cat "$tmp" > "$ZSHRC"
    rm -f "$tmp"
elif [[ $DRY_RUN -eq 1 ]]; then
    log "[dry-run] remove zshrc block from: $ZSHRC"
fi
log "Rollback complete. Other virtual consoles, SSH, XRDP, LightDM and Bluetooth configuration were not changed."
