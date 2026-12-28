#!/usr/bin/env bash
# Restore MattFlix launchers from the backup made by the install script.
set -euo pipefail

home_bin="${HOME}/bin"
BIN_DIR="${CATFLIX_BIN_DIR:-$HOME/.local/bin}"
BACKUP_ROOT="${CATFLIX_BACKUP_ROOT:-$HOME/.local/share/catflix-launcher-backups}"
backup_dir="${1:-}"

if [[ -z "$backup_dir" ]]; then
    if [[ -f "$BACKUP_ROOT/latest" ]]; then
        backup_dir="$(cat "$BACKUP_ROOT/latest")"
    else
        echo "No launcher backup found under $BACKUP_ROOT." >&2
        exit 1
    fi
fi
manifest="$backup_dir/manifest.tsv"
if [[ ! -f "$manifest" ]]; then
    echo "Backup manifest not found: $manifest" >&2
    exit 1
fi

for name in catflix MattFlix mattflix CatFlix; do
    rm -f "$BIN_DIR/$name" "$home_bin/$name"
done

while IFS=$'\t' read -r target backup; do
    [[ -n "$target" ]] || continue
    if [[ "$backup" == "<absent>" ]]; then
        rm -f "$target"
        echo "Removed newly installed $target"
        continue
    fi
    mkdir -p "$(dirname "$target")"
    cp -a "$backup" "$target"
    echo "Restored $target"
done < "$manifest"

echo "Launcher rollback complete from $backup_dir"
