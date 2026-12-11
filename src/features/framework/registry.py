"""Framework profile registry.

Profiles register themselves here. The rest of the application depends on the
registry (and the ``FrameworkProfile`` interface), never on concrete profiles.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import FrameworkProfile
from src.features.framework.errors import UnsupportedFrameworkError

_PROFILES: dict[str, FrameworkProfile] = {}
_ALIASES: dict[str, str] = {}
_LOADED = False


def register(profile: FrameworkProfile) -> FrameworkProfile:
    _PROFILES[profile.id] = profile
    _ALIASES[profile.id.lower()] = profile.id
    _ALIASES[profile.label.lower()] = profile.id
    for alias in profile.aliases:
        _ALIASES[alias.lower()] = profile.id
    return profile


def _ensure_loaded() -> None:
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    from src.features.framework import profiles  # noqa: F401  (registers profiles)


def all_profiles() -> list[FrameworkProfile]:
    _ensure_loaded()
    return list(_PROFILES.values())


def get(profile_id: str) -> FrameworkProfile:
    _ensure_loaded()
    profile = _PROFILES.get(profile_id)
    if profile is None:
        raise UnsupportedFrameworkError(profile_id)
    return profile


def resolve(framework: str | None) -> FrameworkProfile:
    """Resolve a scanner label (e.g. ``"Next.js"``) to its profile."""
    _ensure_loaded()
    if not framework:
        raise UnsupportedFrameworkError(framework)
    profile_id = _ALIASES.get(framework.strip().lower())
    if profile_id is None:
        raise UnsupportedFrameworkError(framework)
    return _PROFILES[profile_id]


def detect(
    paths: Sequence[str],
    manifests: Mapping[str, str] | None = None,
) -> FrameworkProfile:
    """Pick the highest-scoring profile, or fail loudly when none matches."""
    _ensure_loaded()
    manifests = manifests or {}
    scored = [(profile.detect(paths, manifests), profile) for profile in _PROFILES.values()]
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored or scored[0][0] <= 0:
        raise UnsupportedFrameworkError("unknown")
    return scored[0][1]