"""Loud, typed errors for framework detection and layer mapping.

There is no silent fallback: every gap becomes one of these errors so it can be
persisted to ``review_mapping_errors`` and fixed in the framework library.
"""
from __future__ import annotations

from collections.abc import Iterable


class FrameworkError(Exception):
    """Base class for framework detection and layer mapping failures."""

    error_type = "framework_error"


class UnsupportedFrameworkError(FrameworkError):
    """Raised when a repository's framework has no profile in the library."""

    error_type = "unsupported_framework"

    def __init__(self, framework: str | None):
        self.framework = framework or "unknown"
        super().__init__(
            f"No framework profile for '{self.framework}'. "
            "Add a profile to src/features/framework/profiles/."
        )


class UnmappedPathError(FrameworkError):
    """Raised when a known framework has a file that no rule maps to a layer."""

    error_type = "unmapped_path"

    def __init__(self, framework: str, paths: Iterable[str]):
        self.framework = framework
        self.paths = sorted(paths)
        preview = ", ".join(self.paths[:5])
        more = "" if len(self.paths) <= 5 else f" (+{len(self.paths) - 5} more)"
        super().__init__(
            f"Framework '{framework}' has no layer rule for: {preview}{more}. "
            "Add a rule to that profile."
        )


class MissingLayerSummaryError(FrameworkError):
    """Raised when the model did not summarize every touched layer."""

    error_type = "missing_layer_summary"

    def __init__(self, missing: Iterable[str]):
        self.missing = sorted(missing)
        super().__init__(f"Missing layer summaries for: {', '.join(self.missing)}")
