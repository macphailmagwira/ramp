"""Ruby on Rails applications."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from src.features.framework.base import RuleBasedProfile
from src.features.framework.enums import Framework
from src.features.framework.rules import Rule

RULES: tuple[Rule, ...] = (
    Rule("app/controllers/*", "api"),
    Rule("config/routes.rb", "api"),
    Rule("app/serializers/*", "api"),
    Rule("app/views/*.json*", "api"),
    Rule("app/views/*", "ui"),
    Rule("app/assets/*", "ui"),
    Rule("app/javascript/*", "ui"),
    Rule("app/components/*", "ui"),
    Rule("app/helpers/*", "ui"),
    Rule("app/models/*", "data"),
    Rule("db/*", "data"),
    Rule("app/queries/*", "data"),
    Rule("app/jobs/*", "services"),
    Rule("app/services/*", "services"),
    Rule("app/use_cases/*", "services"),
    Rule("app/interactors/*", "services"),
    Rule("lib/tasks/*", "services"),
    Rule("app/mailers/*", "external"),
    Rule("app/clients/*", "external"),
    Rule("app/integrations/*", "external"),
    Rule("config/*", "shared"),
    Rule("lib/*", "shared"),
    Rule("spec/*", "tests"),
    Rule("test/*", "tests"),
    Rule("name:Gemfile", "infra"),
    Rule("name:Gemfile.lock", "infra"),
    Rule("name:Rakefile", "infra"),
)


class RailsProfile(RuleBasedProfile):
    def __init__(self) -> None:
        super().__init__(
            id=Framework.RAILS.value,
            label="Ruby on Rails",
            aliases=("Ruby on Rails", "Rails"),
            rules=RULES,
        )

    def detect(self, paths: Sequence[str], manifests: Mapping[str, str]) -> int:
        score = 0
        if any(p == "config/routes.rb" for p in paths):
            score += 5
        if any(p == "Gemfile" for p in paths):
            score += 3
        if any(p.startswith("app/controllers/") for p in paths):
            score += 2
        return score


PROFILE = RailsProfile()