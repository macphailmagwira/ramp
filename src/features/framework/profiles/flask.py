"""Flask applications."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("*/blueprints/*", "api"),
    Rule("*/routes/*", "api"),
    Rule("name:routes.py", "api"),
    Rule("*/views.py", "api"),
    Rule("name:views.py", "api"),
    Rule("name:app.py", "api"),
    Rule("*/api/*", "api"),
    Rule("*/schema/*", "api"),
    Rule("name:schemas.py", "api"),
    Rule("*/models/*", "data"),
    Rule("name:models.py", "data"),
    Rule("migrations/*", "data"),
    Rule("*/repository/*", "data"),
    Rule("*/database/*", "data"),
    Rule("*/auth/*", "auth"),
    Rule("*/security/*", "auth"),
    Rule("*/services/*", "services"),
    Rule("name:services.py", "services"),
    Rule("name:tasks.py", "services"),
    Rule("*/clients/*", "external"),
    Rule("*/integrations/*", "external"),
    Rule("*/templates/*", "ui"),
    Rule("*/static/*", "ui"),
    Rule("*/utils/*", "shared"),
    Rule("*/helpers/*", "shared"),
    Rule("*/config/*", "shared"),
    Rule("name:config.py", "shared"),
    Rule("name:extensions.py", "shared"),
    Rule("name:middleware.py", "shared"),
)


class FlaskProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.FLASK.value,
            label="Flask",
            aliases=("Flask",),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        haystack = " ".join(
            manifests.get(p, "") for p in ("pyproject.toml", "requirements.txt", "setup.py")
        ).lower()
        return 10 if "flask" in haystack else 0


PROFILE = FlaskProfile()
