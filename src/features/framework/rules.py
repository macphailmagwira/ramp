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
            if fnmatch(name.lower(), pattern[len("name:") :].lower()):
                return rule.layer
        elif fnmatch(normalized, pattern):
            return rule.layer
    return None


# Rules that apply to every framework. A profile's own rules run first, then
# these, so framework paths win. These are deterministic path rules, not a
# fallback layer: anything still unmatched fails the review loudly.
COMMON_RULES: tuple[Rule, ...] = (
    # Tests, whether at the repo root or nested.
    Rule("tests/*", "tests"),
    Rule("test/*", "tests"),
    Rule("spec/*", "tests"),
    Rule("e2e/*", "tests"),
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
    # Project tooling / build configuration.
    Rule("terraform/*", "infra"),
    Rule("docker/*", "infra"),
    Rule("nginx/*", "infra"),
    Rule("deploy/*", "infra"),
    Rule("deployment/*", "infra"),
    Rule("infra/*", "infra"),
    Rule("scripts/*", "infra"),
    Rule("name:Dockerfile", "infra"),
    Rule("name:docker-compose*", "infra"),
    Rule("name:makefile", "infra"),
    Rule("name:*.tf", "infra"),
    Rule("name:*.tfvars", "infra"),
    Rule("name:*.ipynb", "infra"),
    Rule("name:pyproject.toml", "infra"),
    Rule("name:poetry.lock", "infra"),
    Rule("name:requirements*.txt", "infra"),
    Rule("name:Pipfile", "infra"),
    Rule("name:Pipfile.lock", "infra"),
    Rule("name:setup.py", "infra"),
    Rule("name:setup.cfg", "infra"),
    Rule("name:package.json", "infra"),
    Rule("name:package-lock.json", "infra"),
    Rule("name:pnpm-lock.yaml", "infra"),
    Rule("name:yarn.lock", "infra"),
    Rule("name:tsconfig*.json", "infra"),
    Rule("name:*.lock", "infra"),
    Rule("name:*.toml", "infra"),
    # Generated artifacts and documentation.
    Rule("outputs/*", "shared"),
    Rule("output/*", "shared"),
    Rule("docs/*", "shared"),
    Rule("name:*.md", "shared"),
    Rule("name:README*", "shared"),
    # Common source layout when a profile has no more specific rule.
    Rule("src/features/framework/*", "shared"),
    Rule("src/core/*", "infra"),
    Rule("src/features/*", "services"),
    Rule("src/api/*", "api"),
    Rule("src/auth/*", "auth"),
    Rule("src/db/*", "data"),
    Rule("src/config/*", "shared"),
    Rule("src/common/*", "shared"),
    Rule("src/utils/*", "shared"),
    Rule("src/middleware/*", "shared"),
)
