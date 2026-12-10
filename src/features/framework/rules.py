"""Tiny deterministic rule engine used by every framework profile.

Rules are matched in order against a normalized repo-relative path. A rule
either matches the full path (fnmatch) or the file name only when prefixed
with ``name:``. First match wins, so put the most specific rules first.
"""
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatch


@dataclass(frozen=True)
class Rule:
    pattern: str
    layer: str


def normalize_path(path: str) -> str:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def match_rule(rules: tuple[Rule, ...], path: str) -> str | None:
    normalized = normalize_path(path)
    name = normalized.rsplit("/", 1)[-1]
    for rule in rules:
        pattern = rule.pattern
        if pattern.startswith("name:"):
            if fnmatch(name, pattern[len("name:") :]):
                return rule.layer
        elif fnmatch(normalized, pattern):
            return rule.layer
    return None


# Rules that apply to every framework: tests and project-level tooling.
# A profile's own rules run first, then these, so framework paths win.
COMMON_RULES: tuple[Rule, ...] = (
    Rule("*/tests/*", "tests"),
    Rule("*/test/*", "tests"),
    Rule("*/spec/*", "tests"),
    Rule("*/__tests__/*", "tests"),
    Rule("*/e2e/*", "tests"),
    Rule("name:test_*.py", "tests"),
    Rule("name:*_test.py", "tests"),
    Rule("name:*_test.go", "tests"),
    Rule("name:*.test.*", "tests"),
    Rule("name:*.spec.*", "tests"),
    Rule("terraform/*", "infra"),
    Rule("docker/*", "infra"),
    Rule("nginx/*", "infra"),
    Rule("deploy/*", "infra"),
    Rule("deployment/*", "infra"),
    Rule("name:Dockerfile", "infra"),
    Rule("name:docker-compose*", "infra"),
    Rule("name:Makefile", "infra"),
    Rule("name:*.tf", "infra"),
    Rule("name:*.tfvars", "infra"),
    Rule("name:*.ipynb", "infra"),
)
