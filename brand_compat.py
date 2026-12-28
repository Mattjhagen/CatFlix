"""Brand compatibility helpers for MattFlix and legacy CatFlix names.

- MATTFLIX_* environment variables take precedence over legacy CATFLIX_* ones.
- CATFLIX_* remains fully supported when no MATTFLIX_* value is supplied.
- Configuration, cache, state, history, favorites and progress directories are
  intentionally NOT migrated or renamed (they remain ~/.config/catflix,
  ~/.cache/catflix, ~/.local/share/catflix, ...).
- Production launchers, systemd services and repositories are not renamed by
  this module.
"""

from __future__ import annotations

import os
from typing import Dict, List, Mapping, MutableMapping, Optional, Tuple

NEW_PREFIX = "MATTFLIX_"
LEGACY_PREFIX = "CATFLIX_"


def env_names(name: str) -> Tuple[str, str]:
    """Return (new_name, legacy_name) for a logical legacy setting name."""
    if name.startswith(NEW_PREFIX):
        return name, LEGACY_PREFIX + name[len(NEW_PREFIX):]
    if name.startswith(LEGACY_PREFIX):
        return NEW_PREFIX + name[len(LEGACY_PREFIX):], name
    return name, name


def env_value(name: str, default: Optional[str] = None, environ: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """Read a setting with MATTFLIX_* precedence over legacy CATFLIX_*."""
    env = os.environ if environ is None else environ
    new_name, legacy_name = env_names(name)
    if new_name in env and env.get(new_name) is not None:
        return env.get(new_name)
    if legacy_name in env and env.get(legacy_name) is not None:
        return env.get(legacy_name)
    return default


def apply_env_compat(environ: Optional[MutableMapping[str, str]] = None) -> List[Tuple[str, str]]:
    """Bridge MATTFLIX_* values onto legacy CATFLIX_* names.

    New values win.  Legacy values are never overwritten when the new name is
    absent.  Returns the list of (legacy_name, new_name) mappings applied.
    """
    env = os.environ if environ is None else environ
    applied: List[Tuple[str, str]] = []
    for key in sorted(list(env.keys())):
        if not key.startswith(NEW_PREFIX):
            continue
        value = env.get(key)
        if value is None:
            continue
        legacy = LEGACY_PREFIX + key[len(NEW_PREFIX):]
        if env.get(legacy) != value:
            env[legacy] = value
            applied.append((legacy, key))
    return applied


def env_precedence_report(environ: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Return a credential-free summary of set new/legacy variable names."""
    env = os.environ if environ is None else environ
    report: Dict[str, str] = {}
    for key in sorted(env):
        if key.startswith(NEW_PREFIX):
            new_name, legacy_name = env_names(key)
            report[legacy_name] = "MATTFLIX_* (wins)"
        elif key.startswith(LEGACY_PREFIX):
            new_name, legacy_name = env_names(key)
            report.setdefault(legacy_name, "CATFLIX_* (legacy)")
    return report


__all__ = ["NEW_PREFIX", "LEGACY_PREFIX", "apply_env_compat", "env_names", "env_value", "env_precedence_report"]
