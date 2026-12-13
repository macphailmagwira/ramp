from types import SimpleNamespace

import pytest

from src.features.framework import Framework, UnsupportedFrameworkError
from src.features.framework.registry import detect
from src.features.github.services.scanner_service import RepoScannerService

DETECT_FIXTURES = [
    (Framework.FASTAPI.value, ["src/main.py"], {"pyproject.toml": "fastapi = '^0.1'"}),
    (Framework.DJANGO.value, ["manage.py"], {"requirements.txt": "django==5.0"}),
    (Framework.FLASK.value, ["app.py"], {"requirements.txt": "flask==3.0"}),
    (
        Framework.NEXTJS.value,
        ["next.config.js", "app/page.tsx"],
        {"package.json": '{"dependencies": {"next": "14"}}'},
    ),
    (
        Framework.REACT.value,
        ["src/components/App.tsx"],
        {"package.json": '{"dependencies": {"react": "18"}}'},
    ),
    (
        Framework.EXPRESS.value,
        ["routes/users.js"],
        {"package.json": '{"dependencies": {"express": "4"}}'},
    ),
    (
        Framework.NESTJS.value,
        ["main.ts"],
        {"package.json": '{"dependencies": {"@nestjs/core": "10"}}'},
    ),
    (Framework.GO.value, ["go.mod", "internal/handlers/user.go"], {}),
    (Framework.SPRING.value, ["pom.xml", "src/main/java/com/app/UserController.java"], {}),
    (Framework.RAILS.value, ["Gemfile", "config/routes.rb"], {}),
]


@pytest.mark.parametrize("expected,paths,manifests", DETECT_FIXTURES)
def test_scan_detection_comes_from_profiles(expected, paths, manifests):
    assert detect(paths, manifests).id == expected


class FakeResult:
    def __init__(self, value=None):
        self._value = value

    def scalars(self):
        return self

    def first(self):
        return self._value


class FakeDb:
    def __init__(self, existing=None):
        self.existing = existing
        self.added = []

    async def execute(self, _statement):
        return FakeResult(self.existing)

    def add(self, obj):
        self.added.append(obj)


def test_manifest_contents_keeps_only_manifests():
    service = RepoScannerService(FakeDb())
    contents = {
        "package.json": "{}",
        "src/main.py": "print('hi')",
        "go.mod": "module app",
        "README.md": "# app",
    }
    assert service._manifest_contents(contents) == {
        "package.json": "{}",
        "go.mod": "module app",
    }


@pytest.mark.asyncio
async def test_scan_error_row_records_evidence():
    db = FakeDb()
    service = RepoScannerService(db)
    files = [
        {"path": "src/app.py", "name": "app.py"},
        {"path": "src/thing.rb", "name": "thing.rb"},
    ]

    await service._record_scan_error(
        db,
        "repo-1",
        UnsupportedFrameworkError("Laravel"),
        files,
        {"composer.json": "{}"},
    )

    assert len(db.added) == 1
    row = db.added[0]
    assert row.framework == "Laravel"
    assert row.error_type == "unsupported_framework"
    assert row.detail["file_count"] == 2
    assert row.detail["manifest_paths"] == ["composer.json"]
    assert row.detail["sample_paths"] == ["src/app.py", "src/thing.rb"]


@pytest.mark.asyncio
async def test_repeat_scan_failure_increments_count():
    existing = SimpleNamespace(count=1, message="", detail={})
    db = FakeDb(existing=existing)
    service = RepoScannerService(db)

    await service._record_scan_error(
        db,
        "repo-1",
        UnsupportedFrameworkError("Laravel"),
        [{"path": "src/app.py", "name": "app.py"}],
        {},
    )

    assert db.added == []
    assert existing.count == 2
    assert existing.detail["file_count"] == 1