import json

import httpx
import pytest

from src.features.github.services import summary_service
from src.features.github.services.summary_service import generate_summaries

SNAPSHOT = {
    "pr_meta": {"body": "fix auth expiry"},
    "files": [
        {"path": "src/auth/jwt.py", "additions": 4, "deletions": 1},
        {"path": "src/features/github/router.py", "additions": 2, "deletions": 0},
    ],
    "commits": [{"sha": "abc1234", "message": "fix expiry"}],
    "commit_diffs": [
        {
            "sha": "abc1234",
            "parents": ["base"],
            "patches": [
                {
                    "path": "src/auth/jwt.py",
                    "status": "modified",
                    "additions": 1,
                    "deletions": 1,
                    "patch": "@@ -1 +1 @@\n-EXPIRY=7d\n+EXPIRY=1d",
                }
            ],
        }
    ],
}


def _fake_ask_repo(calls=None, commit_reply=None, pr_reply=None):
    commit_reply = commit_reply or {"summary": "Changed token expiry."}
    pr_reply = pr_reply or {"pr": "Fixes token expiry across the repo."}

    async def fake(repo_id, question, **kwargs):
        if calls is not None:
            calls.append({"question": question, **kwargs})
        if "Convert the response below" in question:
            return json.dumps(pr_reply if "whole pull request" in question else commit_reply)
        if "whole pull request" in question:
            return json.dumps(pr_reply)
        return json.dumps(commit_reply)

    return fake


@pytest.mark.asyncio
async def test_generate_summaries_builds_commit_pr_and_layers(monkeypatch):
    calls = []
    monkeypatch.setattr(summary_service, "ask_repo", _fake_ask_repo(calls=calls))

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url="https://example.com/repo.git",
        head_sha="abc1234",
        framework="fastapi",
        clone_token="tok",
    )

    assert result["status"] == "ready"
    assert result["pr"] == "Fixes token expiry across the repo."
    assert result["commits"][0]["sha"] == "abc1234"
    assert result["commits"][0]["title"] == "fix expiry"
    flat = [path for layer in result["layers"] for path in layer["files"]]
    assert set(flat) == {"src/auth/jwt.py", "src/features/github/router.py"}
    assert all(call["keep_repo"] is True for call in calls)
    assert all(call["token"] == "tok" for call in calls)


@pytest.mark.asyncio
async def test_unsupported_framework_returns_typed_failure(monkeypatch):
    async def fail_ask_repo(*args, **kwargs):
        raise AssertionError("mapping failure must not call the LLM")

    monkeypatch.setattr(summary_service, "ask_repo", fail_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="Laravel",
    )

    assert result["status"] == "unsupported_framework"


@pytest.mark.asyncio
async def test_missing_commit_diffs_are_reported(monkeypatch):
    monkeypatch.setattr(summary_service, "ask_repo", _fake_ask_repo())
    snapshot = {**SNAPSHOT, "commit_diffs": []}

    result = await generate_summaries(
        snapshot,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "failed"
    assert result["error_type"] == "missing_commit_diffs"


@pytest.mark.asyncio
async def test_commit_summary_markdown_is_repaired(monkeypatch):
    calls = []

    async def fake(repo_id, question, **kwargs):
        calls.append(question)
        if "Convert the response below" in question:
            return json.dumps({"summary": "Changed token expiry."})
        if "whole pull request" in question:
            return json.dumps({"pr": "Fixes token expiry."})
        return "## Changed\n\nExpiry updated."

    monkeypatch.setattr(summary_service, "ask_repo", fake)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert result["commits"][0]["summary"] == "Changed token expiry."


@pytest.mark.asyncio
async def test_timeout_is_not_retried(monkeypatch):
    calls = []

    async def fake(repo_id, question, **kwargs):
        calls.append(question)
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(summary_service, "ask_repo", fake)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "failed"
    assert result["error_type"] == "summary_timeout"
    assert len(calls) == 1
