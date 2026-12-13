"""Express.js services."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("routes/*", "api"),
    Rule("src/routes/*", "api"),
    Rule("controllers/*", "api"),
    Rule("src/controllers/*", "api"),
    Rule("name:app.js", "api"),
    Rule("name:server.js", "api"),
    Rule("name:app.ts", "api"),
    Rule("name:server.ts", "api"),
    Rule("models/*", "data"),
    Rule("src/models/*", "data"),
    Rule("migrations/*", "data"),
    Rule("*/repository/*", "data"),
    Rule("auth/*", "auth"),
    Rule("src/auth/*", "auth"),
    Rule("middleware/*", "shared"),
    Rule("src/middleware/*", "shared"),
    Rule("services/*", "services"),
    Rule("src/services/*", "services"),
    Rule("clients/*", "external"),
    Rule("integrations/*", "external"),
    Rule("views/*", "ui"),
    Rule("public/*", "ui"),
    Rule("templates/*", "ui"),
    Rule("config/*", "shared"),
    Rule("src/config/*", "shared"),
    Rule("utils/*", "shared"),
    Rule("src/utils/*", "shared"),
    Rule("name:package.json", "infra"),
)


class ExpressProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.EXPRESS.value,
            label="Express",
            aliases=("Express",),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        package = manifests.get("package.json", "")
        return 5 if '"express"' in package else 0


PROFILE = ExpressProfile()
