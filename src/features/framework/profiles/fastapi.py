"""FastAPI / Starlette services."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("*/api/*", "api"),
    Rule("*/apis/*", "api"),
    Rule("*/routes/*", "api"),
    Rule("*/routers/*", "api"),
    Rule("*/endpoints/*", "api"),
    Rule("*/controllers/*", "api"),
    Rule("name:router.py", "api"),
    Rule("name:routes.py", "api"),
    Rule("name:main.py", "api"),
    Rule("*/schemas/*", "api"),
    Rule("name:schema.py", "api"),
    Rule("*/models/*", "data"),
    Rule("name:models.py", "data"),
    Rule("name:model.py", "data"),
    Rule("*/repository/*", "data"),
    Rule("*/repositories/*", "data"),
    Rule("name:repository.py", "data"),
    Rule("*/db/*", "data"),
    Rule("*/database/*", "data"),
    Rule("migrations/*", "data"),
    Rule("alembic/*", "data"),
    Rule("*/auth/*", "auth"),
    Rule("*/security/*", "auth"),
    Rule("name:security.py", "auth"),
    Rule("name:jwt.py", "auth"),
    Rule("*/services/*", "services"),
    Rule("*/service/*", "services"),
    Rule("name:service.py", "services"),
    Rule("*/tasks/*", "services"),
    Rule("name:tasks.py", "services"),
    Rule("*/workers/*", "services"),
    Rule("*/agents/*", "services"),
    Rule("*/pipelines/*", "services"),
    Rule("*/clients/*", "external"),
    Rule("*/integrations/*", "external"),
    Rule("name:client.py", "external"),
    Rule("*/utils/*", "shared"),
    Rule("*/helpers/*", "shared"),
    Rule("*/common/*", "shared"),
    Rule("*/config/*", "shared"),
    Rule("name:config.py", "shared"),
    Rule("name:settings.py", "shared"),
    Rule("name:constants.py", "shared"),
    Rule("name:middleware.py", "shared"),
    Rule("*/templates/*", "ui"),
    Rule("*/static/*", "ui"),
)


class FastAPIProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.FASTAPI.value,
            label="FastAPI",
            aliases=("FastAPI", "Starlette"),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        haystack = " ".join(manifests.get(p, "") for p in ("pyproject.toml", "requirements.txt")).lower()
        score = 10 if "fastapi" in haystack else 0
        if any(p.endswith("main.py") for p in paths):
            score += 1
        return score


PROFILE = FastAPIProfile()
