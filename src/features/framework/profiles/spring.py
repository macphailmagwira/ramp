"""Spring / Java services."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("**/controller/**", "api"),
    Rule("name:*Controller.java", "api"),
    Rule("**/dto/**", "api"),
    Rule("**/api/**", "api"),
    Rule("**/rest/**", "api"),
    Rule("**/entity/**", "data"),
    Rule("name:*Entity.java", "data"),
    Rule("**/model/**", "data"),
    Rule("**/repository/**", "data"),
    Rule("name:*Repository.java", "data"),
    Rule("**/dao/**", "data"),
    Rule("**/migration/**", "data"),
    Rule("src/main/resources/db/**", "data"),
    Rule("**/service/**", "services"),
    Rule("name:*Service.java", "services"),
    Rule("**/services/**", "services"),
    Rule("**/usecase/**", "services"),
    Rule("**/security/**", "auth"),
    Rule("**/auth/**", "auth"),
    Rule("**/client/**", "external"),
    Rule("**/integration/**", "external"),
    Rule("**/feign/**", "external"),
    Rule("**/config/**", "shared"),
    Rule("src/main/resources/application*.yml", "shared"),
    Rule("src/main/resources/application*.properties", "shared"),
    Rule("src/main/resources/static/**", "ui"),
    Rule("**/templates/**", "ui"),
    Rule("src/main/webapp/**", "ui"),
    Rule("src/test/**", "tests"),
    Rule("name:pom.xml", "infra"),
    Rule("name:build.gradle*", "infra"),
    Rule("name:settings.gradle*", "infra"),
)


class SpringProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.SPRING.value,
            label="Spring",
            aliases=("Java/Spring", "Spring Boot", "Java"),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        if any(p in ("pom.xml", "build.gradle", "build.gradle.kts") for p in paths):
            return 8
        return 2 if any(p.endswith(".java") for p in paths) else 0


PROFILE = SpringProfile()