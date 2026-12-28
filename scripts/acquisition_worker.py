#!/usr/bin/env python3
"""Optional foreground/oneshot Discover acquisition worker (approval required).

This script is for owner inspection and manual use.  It does not install,
enable or modify systemd units, R510 services or MiniDLNA.  It imports only
completed files from sources explicitly listed in the approved sources file.
"""

from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from acquisition import AcquisitionQueue, default_sources_path  # noqa: E402
from brand_compat import apply_env_compat  # noqa: E402

apply_env_compat()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="MattFlix guarded acquisition queue worker (no provider bypass).")
    parser.add_argument("--sources", default=default_sources_path(), help="Owner-approved local import sources JSON.")
    parser.add_argument("--library-dir", default="", help="Authorized active library directory (must already exist).")
    parser.add_argument("--process", action="store_true", help="Import approved completed files now.")
    parser.add_argument("--status", action="store_true", help="Show sanitized queue status.")
    args = parser.parse_args(argv)
    queue = AcquisitionQueue(sources_path=args.sources)
    if args.status or not args.process:
        for row in queue.snapshot():
            print(f"{row['task_id']}  {row['status']:<18} {row['title']}")
        if not queue.tasks:
            print("No acquisition tasks.")
        return 0
    if not args.library_dir or not os.path.isdir(args.library_dir):
        print("--library-dir must name an existing authorized library directory", file=sys.stderr)
        return 2
    results = queue.process_pending(library_dir=args.library_dir)
    for row in results:
        print(f"{row['task_id']}  {row['status']}  {row.get('error', '')}")
    if not results:
        print("No approved tasks ready for import.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
