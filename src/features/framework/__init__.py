"""Framework profile library for deterministic layer mapping."""
from __future__ import annotations

from src.features.framework.enums import Framework
from src.features.framework.errors import (
    FrameworkError,
    MissingLayerSummaryError,
    UnmappedPathError,
    UnsupportedFrameworkError,
)
from src.features.framework.layers import (
    LAYER_BY_ID,
    LAYER_IDS,
    LAYERS,
    layer_label,
    ordered_layer_ids,
)
from src.features.framework.mapper import map_files_to_layers
from src.features.framework.registry import all_profiles, detect, get, resolve

__all__ = [
    "Framework",
    "FrameworkError",
    "LAYERS",
    "LAYER_BY_ID",
    "LAYER_IDS",
    "MissingLayerSummaryError",
    "UnmappedPathError",
    "UnsupportedFrameworkError",
    "all_profiles",
    "detect",
    "get",
    "layer_label",
    "map_files_to_layers",
    "ordered_layer_ids",
    "resolve",
]