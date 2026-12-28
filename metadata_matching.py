"""Filename normalization and confidence-based metadata matching helpers.

These functions are pure and never touch the network, private files or media.
They recognize common release tags, release years, season/episode markers and
numeric provider identifiers while preserving meaningful title words.  A
match is only accepted automatically when the normalized title (or an
alternative/original title) is exact and the year evidence agrees; all other
suggestions are left for owner review.
"""

from __future__ import annotations

import dataclasses
import difflib
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

MEDIA_EXTENSIONS: Tuple[str, ...] = (
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts",
    ".srt", ".vtt", ".ass", ".ssa",
)
INCOMPLETE_SUFFIXES: Tuple[str, ...] = (
    ".part", ".tmp", ".crdownload", ".download", ".partial", ".incomplete", ".!qb", ".bak",
)
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

AUTO_MATCH_THRESHOLD = 0.88
REVIEW_THRESHOLD = 0.55
AUTO_MATCH_MARGIN = 0.12
MAX_RELEASE_YEAR = 2100  # reflective future cap; real release years are limited below

_TAG_RE = re.compile(
    r"(?i)^(?:"
    r"(?:240|360|480|576|720|1080|1440|2160)[pi]|"
    r"[48]k|uhd|fhd|hdr10\+?|hdr|sdr|dolby|dovi|dv|"
    r"bluray|blu-ray|bdrip|brrip|brrip|bdremux|remux|"
    r"web-dl|webdl|webrip|web-rip|hdtv|hdtvrip|dvdrip|dvdscr|dvd|hdrip|hdrip|"
    r"hdcam|camrip|cam|telesync|telecine|ts|"
    r"x264|x265|h\.?264|h\.?265|hevc|avc|xvid|divx|av1|vp9|mpeg[24]|"
    r"10bit|8bit|hi10p?|"
    r"aac(?:2\.0|5\.1|20|51)?|ac3|eac3|ddp?(?:2\.0|5\.1|20|51)?|dts(?:-hd)?(?:-?ma)?|truehd|atmos|flac|mp3|opus|"
    r"proper|repack|rerip|extended|unrated|remastered|restored|theatrical|directors?cut|"
    r"limited|internal|subbed|dubbed|multi|dual|dual-audio|"
    r"nf|amzn|dsnp|hmax|atvp|hulu|peacock|paramount|crunchyroll|funimation|"
    r"yts(?:\.mx)?|yify|rarbg|eztv|ettv|tgx|fgt|ntb|galaxyrg|"
    r"xvid|amzn|hdr|sdr"
    r")$"
)
# Tokens like ``x264-GROUP`` or ``WEB-DL-GROUP`` include a release group.
_TAG_PREFIX_RE = re.compile(r"(?i)^(.+?)-([a-z0-9]{2,20})$")
_TAG_GROUP_RE = re.compile(r"(?i)^(?:release|group|rip|encode|encoded)$")

_S_E_RE = re.compile(r"(?i)\bS(?P<s>\d{1,2})[ ._-]*E(?P<e>\d{1,3})\b")
_X_RE = re.compile(r"(?i)(?<![0-9])(?P<s>\d{1,2})x(?P<e>\d{1,3})(?![0-9])")
_LONG_RE = re.compile(
    r"(?i)\bSeason[ ._-]*(?P<s>\d{1,2})[ ._-]*(?:Episode|Ep)[ ._-]*(?P<e>\d{1,3})\b"
)
_EPISODE_ONLY_RE = re.compile(r"(?i)\b(?:Episode|Ep)[ ._-]*(?P<e>\d{1,3})\b")
_PROVIDER_RES = (
    (
        "tmdb",
        re.compile(r"(?i)[\[\(\{]\s*(?:tmdb(?:id)?|themoviedb)[\s._:\-]*(\d{2,10})\s*[\]\)\}]"),
    ),
    ("tmdb", re.compile(r"(?i)\b(?:tmdb(?:id)?|themoviedb)[\s._:\-]*(\d{2,10})\b")),
    (
        "tvdb",
        re.compile(r"(?i)[\[\(\{]\s*(?:tvdb(?:id)?|thetvdb)[\s._:\-]*(\d{2,10})\s*[\]\)\}]"),
    ),
    ("tvdb", re.compile(r"(?i)\b(?:tvdb(?:id)?|thetvdb)[\s._:\-]*(\d{2,10})\b")),
    ("imdb", re.compile(r"(?i)\b(?:imdb(?:id)?)[\s._:\-]*(tt\d{5,10})\b")),
    ("imdb", re.compile(r"(?i)\b(tt\d{5,10})\b")),
    ("numeric", re.compile(r"[\[\(\{]\s*(\d{4,10})\s*[\]\)\}]")),
)
_BRACKET_TAG_RE = re.compile(r"[\[\(\{]\s*([^\]\)\}]{1,40})\s*[\]\)\}]")
_PUNCT_TRIM = " \t\r\n-_.,;:()[]{}/\\|"


def clean_text(value: Any, limit: int = 240) -> str:
    text = CONTROL_RE.sub("", str(value or ""))
    return " ".join(text.replace("\r", " ").replace("\n", " ").split())[:limit]


def strip_media_extension(name: str) -> str:
    text = str(name or "").strip()
    lower = text.lower()
    for suffix in INCOMPLETE_SUFFIXES:
        if lower.endswith(suffix):
            text = text[: -len(suffix)]
            lower = text.lower()
    if "." in text:
        suffix = "." + text.rsplit(".", 1)[-1].lower()
        if suffix in MEDIA_EXTENSIONS:
            return text.rsplit(".", 1)[0]
    return text


def normalize_title(value: Any) -> str:
    """Stable comparison key for titles (case, punctuation, accents)."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"['’`]", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _display_title(text: str) -> str:
    value = " ".join(str(text or "").split())
    value = re.sub(r"[\(\)\[\]\{\}]", " ", value)
    value = " ".join(value.split()).strip(_PUNCT_TRIM)
    if not value:
        return ""
    if value.islower():
        value = value.title()
    return value


def _token_core(token: str) -> str:
    return token.strip("()[]{},;\"'")


def _is_tag_token(token: str) -> bool:
    core = _token_core(token)
    if not core:
        return False
    if _TAG_RE.match(core):
        return True
    # Match hyphenated groups such as x264-GROUP, WEB-DL-GROUP, DDP5.1-GROUP.
    parts = core.split("-")
    for idx in range(1, len(parts)):
        prefix = "-".join(parts[:idx])
        suffix = parts[idx]
        if _TAG_RE.match(prefix) and re.fullmatch(r"[A-Za-z0-9]{2,20}", suffix):
            return True
    return False


def _strip_provider_ids(text: str) -> Tuple[str, Tuple[Tuple[str, str], ...]]:
    working = str(text or "")
    found: List[Tuple[str, str]] = []
    for provider, pattern in _PROVIDER_RES:
        for match in list(pattern.finditer(working)):
            value = str(match.group(1) or "")
            if provider == "numeric":
                is_year = bool(re.fullmatch(r"(?:19|20)\d{2}", value)) and 1900 <= int(value) <= MAX_RELEASE_YEAR
                if is_year:
                    continue
            if provider == "imdb" and value.lower().startswith("tt"):
                value = value.lower()
            if value and (provider, value) not in found:
                found.append((provider, value))
        if provider == "numeric":
            working = pattern.sub(
                lambda m: m.group(0) if (
                    re.fullmatch(r"(?:19|20)\d{2}", str(m.group(1) or ""))
                    and 1900 <= int(m.group(1)) <= MAX_RELEASE_YEAR
                ) else " ",
                working,
            )
        else:
            working = pattern.sub(" ", working)
    return working, tuple(found)


def _clean_bracket_tags(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if not inner:
            return " "
        tokens = [part for part in inner.replace(".", " ").replace("_", " ").split() if part]
        if tokens and all(_is_tag_token(part) for part in tokens):
            return " "
        # Common release-site/group bracket tags.
        if inner.lower() in ("yts.mx", "yts", "yify", "rarbg", "eztv", "ettv", "tgx", "fgt", "ntb"):
            return " "
        # A bare numeric tag (non-year) is a provider identifier already handled.
        if re.fullmatch(r"\d{4,10}", inner) and not re.fullmatch(r"(?:19|20)\d{2}", inner):
            return " "
        return " " + inner + " "

    return _BRACKET_TAG_RE.sub(repl, text)


def _protect_tag_dots(text: str) -> str:
    """Keep dotted codec/audio tags intact before separator dots are removed."""
    working = re.sub(r"(?i)\bH\.(264|265)\b", r"H\1", str(text or ""))
    working = re.sub(r"(?i)\b(WEB)\.(DL|Rip)\b", r"\1-\2", working)
    working = re.sub(r"(?i)\b(DDP?|AAC)([25])\.([01])\b", r"\1\2\3", working)
    working = re.sub(r"(?i)\bDTS-HD\.MA\b", "DTS-HD-MA", working)
    return working


def _find_episode_marker(text: str) -> Optional[Tuple[int, int, int, int, int, int]]:
    for regex in (_S_E_RE, _X_RE, _LONG_RE):
        match = regex.search(text)
        if match:
            return (
                match.start(), match.end(),
                max(1, int(match.group("s"))), max(1, int(match.group("e"))),
                -1, -1,
            )
    match = _EPISODE_ONLY_RE.search(text)
    if match:
        return (match.start(), match.end(), 0, max(1, int(match.group("e"))), -1, -1)
    return None


def _parse_title_and_year(text: str) -> Tuple[str, int]:
    working, _ids = _strip_provider_ids(text)
    working = _clean_bracket_tags(working)
    working = _protect_tag_dots(working)
    # Normalize separators to spaces while retaining hyphens inside titles.
    working = re.sub(r"[._]+", " ", working)
    working = working.replace("_", " ")
    tokens = [part for part in working.split() if part]
    if not tokens:
        return "", 0
    max_year = min(MAX_RELEASE_YEAR, 2030)
    year_index = -1
    year_value = 0
    for idx, token in enumerate(tokens):
        core = _token_core(token)
        if not re.fullmatch(r"(?:19|20)\d{2}", core):
            continue
        number = int(core)
        if number < 1900 or number > max_year or idx == 0:
            continue
        rest = [_token_core(part) for part in tokens[idx + 1:] if _token_core(part)]
        if all(_is_tag_token(part) or _TAG_GROUP_RE.match(part) for part in rest):
            year_index, year_value = idx, number
            break
    boundary = year_index
    if boundary < 0:
        # First release tag after at least one title token.
        for idx, token in enumerate(tokens):
            if idx > 0 and _is_tag_token(token):
                boundary = idx
                break
    title_tokens = tokens[:boundary] if boundary > 0 else tokens
    # Remove any stray tag tokens from the title region.
    title_tokens = [part for part in title_tokens if not _is_tag_token(part)]
    title = _display_title(" ".join(title_tokens))
    return title, year_value


def _clean_episode_title(text: str) -> str:
    working, _ids = _strip_provider_ids(text)
    working = _clean_bracket_tags(working)
    working = _protect_tag_dots(working)
    working = re.sub(r"[._]+", " ", working)
    tokens = [_token_core(part) for part in working.split() if _token_core(part)]
    kept: List[str] = []
    for idx, token in enumerate(tokens):
        if token == "-" and not kept:
            continue
        if _is_tag_token(token):
            break
        # A pure release year at the end of the episode title is not title text.
        if re.fullmatch(r"(?:19|20)\d{2}", token) and idx == len(tokens) - 1 and kept:
            break
        kept.append(token)
    return _display_title(" ".join(kept))


@dataclasses.dataclass(frozen=True)
class ParsedMediaName:
    raw: str
    stem: str
    title: str
    year: int = 0
    season: int = 0
    episode: int = 0
    episode_title: str = ""
    provider_ids: Tuple[Tuple[str, str], ...] = ()

    @property
    def normalized_title(self) -> str:
        return normalize_title(self.title)

    @property
    def is_episode(self) -> bool:
        return self.episode > 0


def parse_media_filename(filename: Any) -> ParsedMediaName:
    """Parse a movie or episode filename into normalized search clues."""
    raw = clean_text(filename, 500)
    base = Path(raw).name if ("/" in raw or "\\" in raw) else raw
    stem = strip_media_extension(base)
    working, provider_ids = _strip_provider_ids(stem)
    working = _clean_bracket_tags(working)
    working = _protect_tag_dots(working)
    working = re.sub(r"[._]+", " ", working)
    working = " ".join(working.split())
    marker = _find_episode_marker(working)
    if marker is not None:
        start, end, season, episode, _a, _b = marker
        series_text = working[:start]
        rest_text = working[end:]
        title, year = _parse_title_and_year(series_text)
        episode_title = _clean_episode_title(rest_text)
        return ParsedMediaName(
            raw=raw, stem=stem, title=title or "Untitled", year=year,
            season=season, episode=episode, episode_title=episode_title,
            provider_ids=provider_ids,
        )
    # Bare "01 - Title" is handled only by catalog season-folder parsing, not here.
    title, year = _parse_title_and_year(working)
    return ParsedMediaName(
        raw=raw, stem=stem, title=title or "Untitled", year=year,
        season=0, episode=0, episode_title="", provider_ids=provider_ids,
    )


def year_from_series_path(path: Any) -> int:
    """Find a release year from a ``Show (Year)/Season NN`` parent folder."""
    parts = list(Path(str(path or "")).parts)
    for idx, part in enumerate(parts):
        match = re.match(r"(?i)^(?:season|series|s)[ ._-]*\d{1,3}$", part.strip())
        if match and idx > 0:
            parsed = parse_media_filename(Path(parts[idx - 1]).name)
            if parsed.year:
                return int(parsed.year)
    return 0


def title_match_confidence(
    query_title: str,
    query_year: int,
    title: str,
    original_title: str = "",
    year: int = 0,
) -> Tuple[float, str, int]:
    """Return (confidence, match_type, year_delta) for one candidate.

    ``match_type`` is ``exact``, ``original_exact`` or ``fuzzy``.  Fuzzy
    matches are deliberately capped below the automatic threshold.
    """
    q_norm = normalize_title(query_title)
    if not q_norm:
        return 0.0, "none", 0
    best_ratio = 0.0
    match_type = "fuzzy"
    base = 0.0
    for kind, value, exact_base in (
        ("exact", title, 0.90),
        ("original_exact", original_title, 0.89),
    ):
        cand_norm = normalize_title(value)
        if not cand_norm:
            continue
        if cand_norm == q_norm:
            match_type = kind
            base = exact_base
            break
        ratio = difflib.SequenceMatcher(None, q_norm, cand_norm).ratio()
        # Token-set containment handles extra subtitle words without accepting unrelated titles.
        q_tokens, c_tokens = set(q_norm.split()), set(cand_norm.split())
        if q_tokens and c_tokens:
            overlap = len(q_tokens & c_tokens) / max(len(q_tokens), len(c_tokens))
            ratio = max(ratio, overlap * 0.96)
        best_ratio = max(best_ratio, ratio)
    if match_type == "fuzzy":
        base = min(0.86, 0.25 + 0.60 * best_ratio)
    confidence = base
    year_delta = 0
    if query_year:
        if year:
            year_delta = int(year) - int(query_year)
            if abs(year_delta) == 0:
                confidence += 0.06
            elif abs(year_delta) == 1:
                confidence += 0.02
            else:
                confidence -= 0.25
        else:
            confidence -= 0.03
    return round(max(0.0, min(0.99, confidence)), 2), match_type, year_delta


def choose_match(
    query_title: str,
    query_year: int,
    candidates: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Score and decide whether candidates are safe for automatic matching.

    Each candidate mapping needs ``title``, optional ``original_title`` and
    ``year``.  The result includes per-candidate confidence and match_type,
    top confidence, margin, status and an owner-facing message.
    """
    scored: List[Dict[str, Any]] = []
    for index, item in enumerate(candidates):
        confidence, match_type, year_delta = title_match_confidence(
            query_title, query_year,
            str(item.get("title") or ""),
            str(item.get("original_title") or ""),
            int(item.get("year") or 0),
        )
        scored.append(
            {
                "index": index,
                "confidence": confidence,
                "match_type": match_type,
                "year_delta": year_delta,
            }
        )
    if not scored:
        return {
            "status": "none", "confidence": 0.0, "margin": 0.0,
            "top_index": -1, "scores": [], "message": "NO TMDB MATCH - PRESS M TO SEARCH",
        }
    ordered = sorted(
        scored,
        key=lambda row: (
            -float(row["confidence"]),
            abs(int(row["year_delta"])),
            int(row["index"]),
        ),
    )
    top = ordered[0]
    second = ordered[1] if len(ordered) > 1 else None
    top_confidence = float(top["confidence"])
    margin = top_confidence - float(second["confidence"]) if second is not None else top_confidence
    top_item = candidates[int(top["index"])]
    top_year = int(top_item.get("year") or 0)
    exact = top["match_type"] in ("exact", "original_exact")
    year_ok = True
    if query_year:
        year_ok = bool(top_year) and abs(int(top_year) - int(query_year)) <= 1
    auto = bool(
        exact
        and top_confidence >= AUTO_MATCH_THRESHOLD
        and margin >= AUTO_MATCH_MARGIN
        and year_ok
        and (second is None or top_confidence > float(second["confidence"]))
    )
    if auto:
        status = "matched"
        message = "MATCHED"
    elif len(ordered) > 1 and top_confidence >= REVIEW_THRESHOLD:
        status = "ambiguous"
        message = "AMBIGUOUS MATCH - PRESS M TO CHOOSE"
    elif top_confidence >= REVIEW_THRESHOLD:
        status = "review"
        message = "LOW CONFIDENCE - PRESS M TO REVIEW OR CONFIRM"
    else:
        status = "ambiguous" if len(ordered) > 1 else "review"
        message = "UNCERTAIN MATCH - PRESS M TO REVIEW"
    return {
        "status": status,
        "confidence": round(top_confidence, 2),
        "margin": round(margin, 2),
        "top_index": int(top["index"]),
        "scores": scored,
        "message": message,
    }


__all__ = [
    "AUTO_MATCH_MARGIN",
    "AUTO_MATCH_THRESHOLD",
    "ParsedMediaName",
    "REVIEW_THRESHOLD",
    "choose_match",
    "clean_text",
    "normalize_title",
    "parse_media_filename",
    "strip_media_extension",
    "title_match_confidence",
    "year_from_series_path",
]
