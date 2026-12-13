"""Go services."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("cmd/*", "api"),
    Rule("api/*", "api"),
    Rule("internal/api/*", "api"),
    Rule("internal/handler/*", "api"),
    Rule("internal/handlers/*", "api"),
    Rule("internal/router/*", "api"),
    Rule("internal/routes/*", "api"),
    Rule("internal/model/*", "data"),
    Rule("internal/models/*", "data"),
    Rule("internal/store/*", "data"),
    Rule("internal/repository/*", "data"),
    Rule("internal/repo/*", "data"),
    Rule("internal/db/*", "data"),
    Rule("migrations/*", "data"),
    Rule("db/*", "data"),
    Rule("internal/auth/*", "auth"),
    Rule("internal/security/*", "auth"),
    Rule("internal/service/*", "services"),
    Rule("internal/services/*", "services"),
    Rule("internal/usecase/*", "services"),
    Rule("internal/worker/*", "services"),
    Rule("internal/jobs/*", "services"),
    Rule("internal/agent/*", "services"),
    Rule("internal/client/*", "external"),
    Rule("internal/clients/*", "external"),
    Rule("internal/integration/*", "external"),
    Rule("internal/config/*", "shared"),
    Rule("internal/util/*", "shared"),
    Rule("internal/utils/*", "shared"),
    Rule("internal/logger/*", "shared"),
    Rule("internal/middleware/*", "shared"),
    Rule("config/*", "shared"),
    Rule("pkg/*", "shared"),
    Rule("web/*", "ui"),
    Rule("templates/*", "ui"),
    Rule("static/*", "ui"),
    Rule("name:go.mod", "infra"),
    Rule("name:go.sum", "infra"),
)


class GoProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.GO.value,
            label="Go",
            aliases=("Go", "Golang"),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        if any(p == "go.mod" for p in paths):
            return 10
        return 2 if any(p.endswith(".go") for p in paths) else 0


PROFILE = GoProfile()