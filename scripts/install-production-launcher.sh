#!/usr/bin/env bash
# Install the stable MattFlix production checkout and launchers.
#
# Run only after owner approval of the physical acceptance checks.  The
# script backs up existing launchers, creates a separate pinned release
# checkout, and installs both `catflix` and `MattFlix` in ~/.local/bin.
set -euo pipefail

SCRIPT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

RELEASE_ROOT="${CATFLIX_RELEASE_ROOT:-/home/matt/CatFlix-release}"
RELEASE_REF="${CATFLIX_RELEASE_REF:-feature/catflix-v2.4.1-release-fixes}"
SOURCE_REPO="${CATFLIX_RELEASE_SOURCE:-}"
BIN_DIR="${CATFLIX_BIN_DIR:-$HOME/.local/bin}"
BACKUP_ROOT="${CATFLIX_BACKUP_ROOT:-$HOME/.local/share/catflix-launcher-backups}"
DRY_RUN=0
LAUNCHER_NAMES=(catflix MattFlix mattflix CatFlix)

usage() {
    cat <<'EOF'
Usage: scripts/install-production-launcher.sh [options]

  --release-root DIR   Stable release checkout (default: /home/matt/CatFlix-release)
  --ref REF            Branch or tag to pin (default: feature/catflix-v2.4.1-release-fixes)
  --source URL/PATH    Git source (default: this checkout's origin URL)
  --bin-dir DIR        Launcher directory (default: ~/.local/bin)
  --backup-root DIR    Launcher backup root (default: ~/.local/share/catflix-launcher-backups)
  --dry-run            Print the actions without changing files
  -h, --help           Show this help
EOF
}

while [[ "$#" -gt 0 ]]; do
    case "$1" in
        --release-root) RELEASE_ROOT="$2"; shift 2 ;;
        --ref) RELEASE_REF="$2"; shift 2 ;;
        --source) SOURCE_REPO="$2"; shift 2 ;;
        --bin-dir) BIN_DIR="$2"; shift 2 ;;
        --backup-root) BACKUP_ROOT="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ -z "$SOURCE_REPO" ]]; then
    SOURCE_REPO="$(git -C "$SCRIPT_ROOT" remote get-url origin 2>/dev/null || true)"
fi
if [[ -z "$SOURCE_REPO" ]]; then
    echo "No Git source. Set --source or add an origin remote to $SCRIPT_ROOT." >&2
    exit 2
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] release checkout: $RELEASE_ROOT at ref $RELEASE_REF from $SOURCE_REPO"
    echo "[dry-run] backup existing ${LAUNCHER_NAMES[*]} launchers in $BIN_DIR and $HOME/bin under $BACKUP_ROOT"
    echo "[dry-run] install $BIN_DIR/${LAUNCHER_NAMES[*]}"
    exit 0
fi

# 1. Stable, separately maintained release checkout pinned to one commit.
if [[ ! -d "$RELEASE_ROOT/.git" ]]; then
    if [[ -e "$RELEASE_ROOT" ]] && [[ -n "$(ls -A "$RELEASE_ROOT" 2>/dev/null || true)" ]]; then
        echo "Release path $RELEASE_ROOT exists and is not a clean Git checkout." >&2
        exit 1
    fi
    mkdir -p "$(dirname "$RELEASE_ROOT")"
    git clone --branch "$RELEASE_REF" --single-branch "$SOURCE_REPO" "$RELEASE_ROOT"
    git -C "$RELEASE_ROOT" checkout --detach "$(git -C "$RELEASE_ROOT" rev-parse HEAD)"
else
    if [[ -n "$(git -C "$RELEASE_ROOT" status --porcelain)" ]]; then
        echo "Release checkout $RELEASE_ROOT has local changes; refusing to install." >&2
        exit 1
    fi
    echo "Using existing clean release checkout: $RELEASE_ROOT ($(git -C "$RELEASE_ROOT" rev-parse --short HEAD))"
fi

# 2. Back up existing launchers before replacing anything.
timestamp="$(date +%Y%m%d-%H%M%S)"
backup_dir="$BACKUP_ROOT/launcher-backup-$timestamp"
mkdir -p "$backup_dir/files"
manifest="$backup_dir/manifest.tsv"
: > "$manifest"
for name in "${LAUNCHER_NAMES[@]}"; do
    for dir in "$BIN_DIR" "$HOME/bin"; do
        path="$dir/$name"
        if [[ -e "$path" || -L "$path" ]]; then
            key="${path#/}"
            key="${key//\//_}"
            backup="$backup_dir/files/$key"
            if [[ ! -e "$backup" ]]; then
                cp -a "$path" "$backup"
                printf '%s\t%s\n' "$path" "$backup" >> "$manifest"
                echo "Backed up $path -> $backup"
            fi
        else
            printf '%s\t<absent>\n' "$path" >> "$manifest"
        fi
    done
done
mkdir -p "$BACKUP_ROOT"
printf '%s\n' "$backup_dir" > "$BACKUP_ROOT/latest"

# 3. Install all command names in the preferred PATH directory.
mkdir -p "$BIN_DIR"
tmp_wrapper="$(mktemp)"
sed "s#/home/matt/CatFlix-release#$RELEASE_ROOT#g" \
    "$SCRIPT_ROOT/scripts/catflix-production-launcher" > "$tmp_wrapper"
for name in "${LAUNCHER_NAMES[@]}"; do
    install -m 0755 "$tmp_wrapper" "$BIN_DIR/$name"
done
rm -f "$tmp_wrapper"

echo "Installed $BIN_DIR/${LAUNCHER_NAMES[*]}"
echo "Release checkout: $RELEASE_ROOT ($(git -C "$RELEASE_ROOT" rev-parse HEAD))"
for name in "${LAUNCHER_NAMES[@]}"; do
    resolved="$(PATH="$BIN_DIR:$PATH" command -v "$name" || true)"
    if [[ "$resolved" != "$BIN_DIR/$name" ]]; then
        echo "Warning: '$name' resolves to '${resolved:-nothing}', not $BIN_DIR/$name; check PATH order." >&2
    fi
done
echo "Backup: $backup_dir"
echo "Rollback: $SCRIPT_ROOT/scripts/rollback-production-launcher.sh \"$backup_dir\""
