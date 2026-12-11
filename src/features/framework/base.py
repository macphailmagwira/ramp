"""Framework profile abstraction.

A profile is the only object that knows how one framework lays out its code.
It has no database, network or logging concerns, which keeps it easy to test
and easy to add a new framework later.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence

from src.features.framework.rules import COMMON_RULES, Rule, match_rule


class FrameworkProfile(ABC):
    """Maps files of exactly one framework to high-level layer ids."""

    id: str
    label: str
    #: Alternative names the scanner may have stored (e.g. "Next.js").
    aliases: tuple[str, ...] = ()

    @abstractmethod
    def layer_for(self, path: str) -> str | None:
        """Return the layer id for ``path`` or ``None`` when unmapped."""

    @abstractmethod
    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        """Return a confidence score (>0 means this profile matches)."""


class RuleBasedProfile(FrameworkProfile):
    """Profile whose mapping is a fixed, ordered list of path rules."""

    def __init__(self, *, id: str, label: str, rules: tuple[Rule, ...], aliases: tuple[str, ...] = ()):
        self.id = id
        self.label = label
        self.aliases = aliases
        self._rules = rules
        self._all_rules = rules + COMMON_RULES

    def layer_for(self, path: str) -> str | None:
        return match_rule(self._all_rules, path)

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        return 0
