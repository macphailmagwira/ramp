import httpx
import pytest

from src.features.github.services import review_data_service
from src.features.github.services.review_data_service import GitHubReviewDataService


class FakeAppService:
    async def get_installation_token(self, installation_id: str) -> str:
        return "token"


PR = {
    "body": "description",
    "html_url": "https://github.com/acme/app/pull/7",
    "created_at": "2026-01-01T00:00:00Z",
    "draft": False,
    "commits": 2,
    "changed_files": 1,
    "additions": 5,
    "deletions": 2,
    "head": {"ref": "feature", "sha": "abc", "repo": {"full_name": "acme/app"}},
    "base": {"ref": "main", "repo": {"full_name": "acme/app"}},
    "user": {"login": "alice", "avatar_url": "https://avatar"},
    "labels": [{"name": "bug"}],
    "assignees": [{"login": "bob"}],
    "requested_reviewers": [{"login": "carol"}],
}

FILE = {
    "filename": "src/main.py",
    "status": "modified",
    "additions": 5,
    "deletions": 2,
    "changes": 7,
    "patch": "@@ -1 +1 @@\n-old\n+new",
}
INLINE = {
    "path": "src/main.py",
    "line": 2,
    "diff_hunk": "@@",
    "body": "nit",
    "user": {"login": "bob", "avatar_url": "url"},
    "created_at": "2026-01-02T00:00:00Z",
}
ISSUE = {"body": "looks good", "user": {"login": "carol"}}
REVIEW = {
    "state": "APPROVED",
    "body": "ship it",
    "user": {"login": "dave"},
    "submitted_at": "2026-01-03T00:00:00Z",
}
REVIEW_NO_BODY = {"state": "COMMENTED", "body": None, "user": {"login": "eve"}}
COMMIT = {
    "sha": "abc",
    "commit": {
        "message": "fix",
        "author": {"name": "alice", "date": "2026-01-01T00:00:00Z"},
    },
    "files": [{"filename": "src/main.py"}, {"filename": "src/other.py"}],
    "stats": {"additions": 5, "deletions": 2, "total": 7},
    "html_url": "https://github.com/acme/app/commit/abc",
}
CHECK = {
    "name": "tests",
    "status": "completed",
    "conclusion": "success",
    "html_url": "https://github.com/acme/app/actions/runs/1",
}


def _snapshot_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    routes = {
        "/repos/acme/app/pulls/7": PR,
        "/repos/acme/app/pulls/7/files": [FILE],
        "/repos/acme/app/pulls/7/comments": [INLINE],
        "/repos/acme/app/issues/7/comments": [ISSUE],
        "/repos/acme/app/pulls/7/reviews": [REVIEW, REVIEW_NO_BODY],
        "/repos/acme/app/pulls/7/commits": [COMMIT],
        "/repos/acme/app/commits/abc/check-runs": [CHECK],
        "/repos/acme/app/commits/abc": {
            "sha": "abc",
            "files": [
                {
                    "filename": "src/main.py",
                    "status": "modified",
                    "additions": 3,
                    "deletions": 1,
                    "patch": "@@ -1 +1 @@\n-old\n+new",
                }
            ],
        },
    }
    if path in routes:
        return httpx.Response(200, json=routes[path])
    return httpx.Response(404, json={"message": "not found"})


def _patch_client(monkeypatch, handler) -> None:
    real_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(review_data_service.httpx, "AsyncClient", fake_client)


@pytest.mark.asyncio
async def test_fetch_snapshot_maps_github_payloads(monkeypatch):
    _patch_client(monkeypatch, _snapshot_handler)
    service = GitHubReviewDataService(app_service=FakeAppService())

    snapshot = await service.fetch_snapshot("acme", "app", 7, "1")

    assert snapshot["pr_meta"]["head_ref"] == "feature"
    assert snapshot["pr_meta"]["labels"] == ["bug"]
    assert snapshot["pr_meta"]["avatar_url"] == "https://avatar"
    assert snapshot["files"][0]["patch"] == FILE["patch"]
    assert {comment["source"] for comment in snapshot["comments"]} == {
        "inline",
        "issue",
        "review",
    }
    assert len(snapshot["comments"]) == 3
    assert snapshot["commits"][0]["sha"] == "abc"
    assert snapshot["commits"][0]["file_count"] == 2
    assert snapshot["commits"][0]["stats"] == {
        "additions": 5,
        "deletions": 2,
        "total": 7,
    }
    assert snapshot["commit_diffs"][0]["sha"] == "abc"
    assert snapshot["commit_diffs"][0]["patches"][0]["patch"] == FILE["patch"]


@pytest.mark.asyncio
async def test_fetch_checks_maps_check_runs(monkeypatch):
    _patch_client(monkeypatch, _snapshot_handler)
    service = GitHubReviewDataService(app_service=FakeAppService())

    checks = await service.fetch_checks("acme", "app", "abc", "1")

    assert checks[0]["conclusion"] == "success"
    assert checks[0]["name"] == "tests"


@pytest.mark.asyncio
async def test_get_all_follows_pagination(monkeypatch):
    def pages(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("page", 1))
        return httpx.Response(
            200, json=[{"n": i} for i in range(100 if page == 1 else 1)]
        )

    _patch_client(monkeypatch, pages)
    service = GitHubReviewDataService(app_service=FakeAppService())

    async with await service._client("1") as client:
        items = await service._get_all(client, "https://api.github.com/test")

    assert len(items) == 101


def test_map_commit_defaults_when_files_and_stats_missing():
    result = GitHubReviewDataService._map_commit({"sha": "abc"})

    assert result["file_count"] == 0
    assert result["stats"] == {}


@pytest.mark.asyncio
async def test_fetch_checks_accepts_github_object_response(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"total_count": 1, "check_runs": [CHECK]})

    _patch_client(monkeypatch, handler)
    service = GitHubReviewDataService(app_service=FakeAppService())

    checks = await service.fetch_checks("acme", "app", "abc", "1")

    assert len(checks) == 1
    assert checks[0]["name"] == "tests"


@pytest.mark.asyncio
async def test_fetch_snapshot_raises_on_api_error(monkeypatch):
    _patch_client(
        monkeypatch, lambda request: httpx.Response(404, json={"message": "not found"})
    )
    service = GitHubReviewDataService(app_service=FakeAppService())

    with pytest.raises(RuntimeError, match="404"):
        await service.fetch_snapshot("acme", "app", 7, "1")
