"""Next.js applications (App Router and Pages Router)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    # API handlers must win over the generic "app/*" UI rule.
    Rule("app/api/*", "api"),
    Rule("pages/api/*", "api"),
    Rule("src/pages/api/*", "api"),
    Rule("src/app/api/*", "api"),
    Rule("*/route.ts", "api"),
    Rule("*/route.tsx", "api"),
    Rule("*/route.js", "api"),
    # Auth before UI.
    Rule("*/auth/*", "auth"),
    Rule("*/middleware.ts", "shared"),
    Rule("*/middleware.js", "shared"),
    # UI.
    Rule("app/*", "ui"),
    Rule("pages/*", "ui"),
    Rule("src/app/*", "ui"),
    Rule("src/pages/*", "ui"),
    Rule("components/*", "ui"),
    Rule("src/components/*", "ui"),
    Rule("styles/*", "ui"),
    Rule("public/*", "ui"),
    Rule("name:*.css", "ui"),
    Rule("name:*.scss", "ui"),
    # Data.
    Rule("prisma/*", "data"),
    Rule("*/db/*", "data"),
    Rule("*/models/*", "data"),
    Rule("drizzle/*", "data"),
    # Business logic.
    Rule("*/actions/*", "services"),
    Rule("*/services/*", "services"),
    Rule("*/server/*", "services"),
    # Shared.
    Rule("lib/*", "shared"),
    Rule("src/lib/*", "shared"),
    Rule("utils/*", "shared"),
    Rule("src/utils/*", "shared"),
    Rule("hooks/*", "shared"),
    Rule("src/hooks/*", "shared"),
    # Tooling.
    Rule("name:next.config.*", "infra"),
    Rule("name:package.json", "infra"),
    Rule("name:tsconfig*.json", "infra"),
    Rule("name:tailwind.config.*", "infra"),
    Rule("name:postcss.config.*", "infra"),
)


class NextJsProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.NEXTJS.value,
            label="Next.js",
            aliases=("Next.js", "NextJS"),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        score = 0
        if any(p.startswith("next.config") for p in paths):
            score += 5
        package = manifests.get("package.json", "")
        if '"next"' in package:
            score += 5
        if any(p.startswith("app/") or p.startswith("pages/") for p in paths):
            score += 1
        return score


PROFILE = NextJsProfile()
