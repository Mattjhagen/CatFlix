#!/usr/bin/env bash
# Proposed MattFlix launcher installer. Dry-run by default; never changes the
# existing catflix/CatFlix production launchers, services or release checkout.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="${MATTFLIX_BIN_DIR:-$HOME/.local/bin}"
APPLY=0
for arg in "$@"; do
    case "$arg" in
        --apply) APPLY=1 ;;
        --dry-run) APPLY=0 ;;
        --bin-dir) shift ;;
        *) ;;
    esac
done
if [[ "${1:-}" == "--bin-dir" && -n "${2:-}" ]]; then
    BIN_DIR="$2"
fi
if [[ "$APPLY" -ne 1 ]]; then
    echo "[dry-run] Would install MattFlix launchers in $BIN_DIR:"
    echo "  $BIN_DIR/mattflix -> $REPO_ROOT/mattflix"
    echo "  $BIN_DIR/MattFlix -> $REPO_ROOT/MattFlix"
    echo "Existing catflix/CatFlix launchers would not be changed. Use --apply to install."
    exit 0
fi
mkdir -p "$BIN_DIR"
for name in mattflix MattFlix; do
    target="$BIN_DIR/$name"
    if [[ -e "$target" && ! -L "$target" ]]; then
        echo "Refusing to overwrite existing non-symlink $target" >&2
        exit 1
    fi
    ln -sfn "$REPO_ROOT/$name" "$target"
    echo "Installed $target"
done
