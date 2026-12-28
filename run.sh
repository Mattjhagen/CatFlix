#!/usr/bin/env bash
# Launch MattFlix from this folder, passing through any arguments.
set -euo pipefail
cd "$(dirname "$0")"
exec python3 catflix.py "$@"
