from types import SimpleNamespace

import pytest

from src.features.github.tasks import (
    _is_non_retryable_summary_failure,
    _record_mapping_errors,
)


def test_mapping_failures_are_not_retryable():
    assert _is_non_retryable_summary_failure({"error_type": "unmapped_path"})
    assert _is_non_retryable_summary_failure({"error_type": "unsupported_framework"})
    assert _is_non_retryable_summary_failure({"error_type": "summary_timeout"})
    assert not _is_non_retryable_summary_failure({"error_type": "kilo_call_failed"})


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


@pytest.mark.asyncio
async def test_unmapped_paths_create_one_row_per_path():
    db = FakeDb()
    review = SimpleNamespace(id="review-1")
    repo = SimpleNamespace(id="repo-1", framework="fastapi")

    await _record_mapping_errors(
        db,
        review,
        repo,
        {
            "error_type": "unmapped_path",
            "framework": "fastapi",
            "error": "no rule",
            "paths": ["a/x.py", "b/y.py"],
        },
    )

    assert {(row.path, row.error_type) for row in db.added} == {
        ("a/x.py", "unmapped_path"),
        ("b/y.py", "unmapped_path"),
    }


@pytest.mark.asyncio
async def test_repeat_failure_increments_count_instead_of_duplicating():
    existing = SimpleNamespace(count=1, message="")
    db = FakeDb(existing=existing)
    review = SimpleNamespace(id="review-1")
    repo = SimpleNamespace(id="repo-1", framework="nextjs")

    await _record_mapping_errors(
        db,
        review,
        repo,
        {
            "error_type": "unsupported_framework",
            "framework": "Laravel",
            "error": "no profile",
        },
    )

    assert db.added == []
    assert existing.count == 2
    assert existing.message == "no profile"


@pytest.mark.asyncio
async def test_non_mapping_errors_are_not_recorded():
    db = FakeDb()
    await _record_mapping_errors(
        db,
        SimpleNamespace(id="review-1"),
        SimpleNamespace(id="repo-1", framework=None),
        {"error_type": "no_files", "error": "nothing changed"},
    )
    assert db.added == []