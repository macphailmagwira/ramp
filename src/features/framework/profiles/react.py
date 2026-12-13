"""React single-page apps (Vite/CRA)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("src/api/*", "api"),
    Rule("src/services/*", "api"),
    Rule("*/auth/*", "auth"),
    Rule("src/auth/*", "auth"),
    Rule("src/pages/*", "ui"),
    Rule("src/views/*", "ui"),
    Rule("src/components/*", "ui"),
    Rule("src/routes/*", "ui"),
    Rule("src/assets/*", "ui"),
    Rule("src/**/*.css", "ui"),
    Rule("src/**/*.scss", "ui"),
    Rule("src/store/*", "data"),
    Rule("src/models/*", "data"),
    Rule("src/lib/*", "shared"),
    Rule("src/utils/*", "shared"),
    Rule("src/hooks/*", "shared"),
    Rule("src/context/*", "shared"),
    Rule("src/contexts/*", "shared"),
    Rule("src/config/*", "shared"),
    Rule("name:vite.config.*", "infra"),
    Rule("name:package.json", "infra"),
    Rule("name:tsconfig*.json", "infra"),
)


class ReactProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.REACT.value,
            label="React",
            aliases=("React", "Vite", "CRA"),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        score = 0
        package = manifests.get("package.json", "")
        if '"react"' in package:
            score += 5
        if any(p.startswith("vite.config") for p in paths):
            score += 2
        if any(p.startswith("src/components/") for p in paths):
            score += 1
        return score


PROFILE = ReactProfile()
