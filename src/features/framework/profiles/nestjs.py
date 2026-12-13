"""NestJS services."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("name:*.controller.ts", "api"),
    Rule("name:*.controller.js", "api"),
    Rule("name:*.dto.ts", "api"),
    Rule("name:main.ts", "api"),
    Rule("name:*.entity.ts", "data"),
    Rule("name:*.repository.ts", "data"),
    Rule("migrations/*", "data"),
    Rule("prisma/*", "data"),
    Rule("name:*.service.ts", "services"),
    Rule("name:*.service.js", "services"),
    Rule("name:*.guard.ts", "auth"),
    Rule("name:*.strategy.ts", "auth"),
    Rule("name:*.module.ts", "shared"),
    Rule("name:*.middleware.ts", "shared"),
    Rule("config/*", "shared"),
    Rule("src/config/*", "shared"),
    Rule("name:package.json", "infra"),
)


class NestJsProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.NESTJS.value,
            label="NestJS",
            aliases=("NestJS", "Nest.js"),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        package = manifests.get("package.json", "")
        if '"@nestjs/core"' in package or '"nestjs"' in package:
            return 6
        if any(p.endswith(".controller.ts") for p in paths):
            return 2
        return 0


PROFILE = NestJsProfile()
