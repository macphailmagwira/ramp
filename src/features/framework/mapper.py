"""Deterministic file-to-layer mapping. No fallback layer."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from src.features.framework.base import FrameworkProfile
from src.features.framework.errors import UnmappedPathError


def map_files_to_layers(
    profile: FrameworkProfile,
    paths: Iterable[str],
) -> dict[str, list[str]]:
    """Group paths by high-level layer.

    Raises ``UnmappedPathError`` listing every path the profile does not know,
    so the framework library can be fixed instead of silently guessing.
    """
    grouped: dict[str, list[str]] = defaultdict(list)
    unmapped: list[str] = []
    for path in paths:
        layer = profile.layer_for(path)
        if layer is None:
            unmapped.append(path)
        else:
            grouped[layer].append(path)
    if unmapped:
        raise UnmappedPathError(profile.id, unmapped)
    return {layer: sorted(files) for layer, files in grouped.items()}