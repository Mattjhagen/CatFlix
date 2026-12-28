#!/usr/bin/env python3
"""Bounded TMDB metadata pass for the owner's authorized cinema catalog.

Only high-confidence exact matches are accepted automatically.  Ambiguous,
low-confidence, missing and unavailable matches are never saved; they remain
available in Settings > Metadata Review for owner confirmation.  The pass
prints aggregate counts only and never prints private titles or paths.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Dict, List, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cinema import CinemaService
from metadata import MetadataService
from metadata_review import MetadataReviewService


def group_catalog(movies: Sequence[Any], metadata_service: MetadataService) -> List[Tuple[str, List[Any]]]:
    """Group movies individually and episodes by series using match keys."""
    groups: Dict[str, List[Any]] = {}
    for movie in movies:
        if str(getattr(movie, "source", "") or "") == "synthetic":
            continue
        kind = str(getattr(movie, "media_kind", "movie") or "movie")
        if kind not in ("movie", "episode"):
            continue
        if not getattr(movie, "movie_id", ""):
            continue
        key = metadata_service.media_key(movie)
        groups.setdefault(key, []).append(movie)
    result: List[Tuple[str, List[Any]]] = []
    for key in sorted(groups):
        items = sorted(
            groups[key],
            key=lambda m: (
                int(getattr(m, "season", 0) or 0),
                int(getattr(m, "episode", 0) or 0),
                str(getattr(m, "movie_id", "")),
            ),
        )
        result.append((key, items))
    return result


def run_pass(limit: int) -> Dict[str, int]:
    service = CinemaService()
    metadata_service = MetadataService(
        state_dir=service.library.state_dir,
        cache_dir=os.path.join(os.path.expanduser("~"), ".cache", "catflix", "metadata"),
    )
    service.metadata_service = metadata_service
    movies = list(service.movies())
    groups = group_catalog(movies, metadata_service)
    counts: Dict[str, int] = {
        "groups": len(groups),
        "processed": 0,
        "skipped": max(0, len(groups) - max(0, int(limit))),
        "matched": 0,
        "auto_accepted": 0,
        "owner_confirmed": 0,
        "uncertain_review": 0,
        "no_match": 0,
        "unavailable": 0,
    }
    if not metadata_service.configured:
        counts["error"] = 1
        return counts
    for key, group in groups[: max(0, int(limit))]:
        representative = group[0]
        before = metadata_service.match_for(representative)
        lookup = metadata_service.lookup(representative)
        status = str(getattr(lookup, "status", "") or "")
        counts["processed"] += 1
        if status == "matched":
            counts["matched"] += 1
            after = metadata_service.match_for(representative)
            if before is None and isinstance(after, dict) and not after.get("manual"):
                counts["auto_accepted"] += 1
            if isinstance(after, dict) and after.get("manual"):
                counts["owner_confirmed"] += 1
            record = getattr(lookup, "record", None)
            genres = tuple(getattr(record, "genres", ()) or ())
            if genres:
                for movie in group:
                    service.set_movie_genres(movie, genres)
        elif status in ("ambiguous", "review"):
            counts["uncertain_review"] += 1
        elif status == "none":
            counts["no_match"] += 1
        elif status == "unavailable":
            counts["unavailable"] += 1
        else:
            counts["uncertain_review"] += 1
    review = MetadataReviewService(service, metadata_service)
    review.build()
    summary = review.summary()
    counts["review_total"] = int(summary.get("total", 0))
    counts["review_confirmed"] = int(summary.get("confirmed", 0))
    counts["review_auto"] = int(summary.get("auto", 0))
    counts["review_needs_review"] = int(summary.get("needs_review", 0))
    counts["review_pending"] = int(summary.get("pending", 0))
    return counts


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bounded TMDB metadata pass (aggregate output only).")
    parser.add_argument("--limit", type=int, default=100, help="Maximum grouped movie/series items to process (default 100).")
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error("--limit must be zero or greater")
    counts = run_pass(int(args.limit))
    if counts.get("error"):
        print("Metadata pass: TMDB credentials not configured.")
        return 2
    for key in (
        "groups", "processed", "skipped", "matched", "auto_accepted",
        "owner_confirmed", "uncertain_review", "no_match", "unavailable",
        "review_total", "review_confirmed", "review_auto", "review_needs_review",
        "review_pending",
    ):
        print(f"{key}={counts.get(key, 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
