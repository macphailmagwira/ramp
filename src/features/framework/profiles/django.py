"""Django projects."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("*/migrations/*", "data"),
    Rule("name:models.py", "data"),
    Rule("name:managers.py", "data"),
    Rule("*/urls.py", "api"),
    Rule("name:urls.py", "api"),
    Rule("*/views.py", "api"),
    Rule("name:views.py", "api"),
    Rule("*/serializers.py", "api"),
    Rule("name:serializers.py", "api"),
    Rule("*/api/*", "api"),
    Rule("name:asgi.py", "api"),
    Rule("name:wsgi.py", "api"),
    Rule("*/templates/*", "ui"),
    Rule("*/static/*", "ui"),
    Rule("name:forms.py", "ui"),
    Rule("name:admin.py", "ui"),
    Rule("name:settings.py", "shared"),
    Rule("*/settings/*", "shared"),
    Rule("name:manage.py", "infra"),
    Rule("*/auth/*", "auth"),
    Rule("name:permissions.py", "auth"),
    Rule("name:services.py", "services"),
    Rule("*/services/*", "services"),
    Rule("name:tasks.py", "services"),
    Rule("name:signals.py", "services"),
    Rule("*/clients/*", "external"),
    Rule("*/integrations/*", "external"),
    Rule("name:middleware.py", "shared"),
    Rule("*/utils/*", "shared"),
    Rule("*/helpers/*", "shared"),
)


class DjangoProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.DJANGO.value,
            label="Django",
            aliases=("Django",),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        haystack = " ".join(
            manifests.get(p, "") for p in ("pyproject.toml", "requirements.txt", "setup.py")
        ).lower()
        score = 10 if "django" in haystack else 0
        if any(p.endswith("manage.py") for p in paths):
            score += 2
        return score


PROFILE = DjangoProfile()
