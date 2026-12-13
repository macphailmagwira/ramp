import pytest

from src.features.framework import (
    Framework,
    UnmappedPathError,
    UnsupportedFrameworkError,
    map_files_to_layers,
    resolve,
)
from src.features.framework.registry import all_profiles, detect

FIXTURES = {
    "fastapi": [
        ("src/main.py", "api"),
        ("src/features/auth/jwt.py", "auth"),
        ("src/features/github/models.py", "data"),
        ("src/features/github/services/summary.py", "services"),
        ("src/features/github/clients/github.py", "external"),
        ("src/features/github/utils/helpers.py", "shared"),
        ("tests/test_thing.py", "tests"),
        ("terraform/main.tf", "infra"),
    ],
    "django": [
        ("app/urls.py", "api"),
        ("app/views.py", "api"),
        ("app/models.py", "data"),
        ("app/migrations/0001_initial.py", "data"),
        ("app/templates/home.html", "ui"),
        ("app/settings.py", "shared"),
    ],
    "flask": [
        ("app/routes/users.py", "api"),
        ("app/models/user.py", "data"),
        ("app/services/user_service.py", "services"),
        ("app/templates/home.html", "ui"),
        ("app/config.py", "shared"),
    ],
    "nextjs": [
        ("app/page.tsx", "ui"),
        ("app/api/route.ts", "api"),
        ("components/button.tsx", "ui"),
        ("lib/db.ts", "shared"),
        ("prisma/schema.prisma", "data"),
        ("next.config.js", "infra"),
    ],
    "react": [
        ("src/components/App.tsx", "ui"),
        ("src/api/client.ts", "api"),
        ("src/hooks/useThing.ts", "shared"),
        ("src/store/index.ts", "data"),
        ("vite.config.ts", "infra"),
    ],
    "express": [
        ("routes/users.js", "api"),
        ("models/user.js", "data"),
        ("services/user.js", "services"),
        ("views/index.html", "ui"),
        ("config/db.js", "shared"),
        ("package.json", "infra"),
    ],
    "nestjs": [
        ("src/users/users.controller.ts", "api"),
        ("src/users/user.entity.ts", "data"),
        ("src/users/users.service.ts", "services"),
        ("src/auth/jwt.guard.ts", "auth"),
        ("src/users/users.module.ts", "shared"),
        ("main.ts", "api"),
    ],
    "go": [
        ("cmd/server/main.go", "api"),
        ("internal/handlers/user.go", "api"),
        ("internal/store/user.go", "data"),
        ("internal/services/user.go", "services"),
        ("internal/clients/s3.go", "external"),
        ("internal/auth/jwt.go", "auth"),
        ("internal/utils/log.go", "shared"),
        ("migrations/001.sql", "data"),
    ],
    "spring": [
        ("src/main/java/com/app/UserController.java", "api"),
        ("src/main/java/com/app/UserRepository.java", "data"),
        ("src/main/java/com/app/UserService.java", "services"),
        ("src/main/java/com/app/entity/User.java", "data"),
        ("src/test/java/com/app/UserTest.java", "tests"),
        ("pom.xml", "infra"),
    ],
    "rails": [
        ("app/controllers/users_controller.rb", "api"),
        ("app/views/users/index.html.erb", "ui"),
        ("app/models/user.rb", "data"),
        ("app/services/user_service.rb", "services"),
        ("spec/models/user_spec.rb", "tests"),
        ("Gemfile", "infra"),
    ],
}


@pytest.mark.parametrize("framework,fixtures", FIXTURES.items())
def test_profiles_map_every_fixture(framework, fixtures):
    profile = resolve(framework)
    for path, expected in fixtures:
        assert profile.layer_for(path) == expected, f"{framework}: {path}"


def test_every_registered_profile_is_covered_by_fixtures():
    assert {profile.id for profile in all_profiles()} == {key.upper() for key in FIXTURES}


def test_common_rules_cover_repo_root_and_generic_layout():
    profile = resolve("fastapi")
    expected = {
        "makefile": "infra",
        "Makefile": "infra",
        "pyproject.toml": "infra",
        "poetry.lock": "infra",
        "tests/conftest.py": "tests",
        "tests/framework/__init__.py": "tests",
        "src/core/celery_app.py": "infra",
        "src/features/framework/base.py": "shared",
        "src/features/docs/enums.py": "services",
        "outputs/storybook/story_book_app.json": "shared",
    }
    for path, layer in expected.items():
        assert profile.layer_for(path) == layer, path


def test_name_rules_are_case_insensitive():
    profile = resolve("fastapi")
    assert profile.layer_for("MAKEFILE") == "infra"
    assert profile.layer_for("dockerfile") == "infra"


def test_unmapped_path_raises_and_lists_every_gap():
    profile = resolve("fastapi")
    with pytest.raises(UnmappedPathError) as exc:
        map_files_to_layers(profile, ["src/auth/jwt.py", "weird/file.xyz"])
    assert exc.value.paths == ["weird/file.xyz"]
    assert exc.value.error_type == "unmapped_path"


def test_unknown_framework_raises():
    with pytest.raises(UnsupportedFrameworkError) as exc:
        resolve("Laravel")
    assert exc.value.error_type == "unsupported_framework"


def test_detect_returns_profile():
    profile = detect(["go.mod", "internal/handlers/user.go"])
    assert profile.id == Framework.GO.value


def test_detect_unknown_raises():
    with pytest.raises(UnsupportedFrameworkError):
        detect(["weird/file.xyz"])