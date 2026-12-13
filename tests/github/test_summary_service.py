import httpx
import pytest

from src.features.github.services import summary_service
from src.features.github.services.summary_service import generate_summaries

COMMIT_MD = "## Changes\n\n- Updated the token expiry."
PR_MD = "## Overview\n\n- Fixed token expiry across the repo."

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
    commit_reply = commit_reply or COMMIT_MD
    pr_reply = pr_reply or PR_MD

    async def fake(repo_id, question, **kwargs):
        if calls is not None:
            calls.append({"question": question, **kwargs})
        return pr_reply if "whole pull request" in question else commit_reply

    return fake


@pytest.mark.asyncio
async def test_generate_summaries_builds_markdown_commit_pr_and_layers(monkeypatch):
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
    assert result["pr"] == PR_MD
    assert result["commits"][0]["sha"] == "abc1234"
    assert result["commits"][0]["summary"] == COMMIT_MD
    assert result["commits"][0]["title"] == "fix expiry"
    flat = [path for layer in result["layers"] for path in layer["files"]]
    assert set(flat) == {"src/auth/jwt.py", "src/features/github/router.py"}
    assert all(call["keep_repo"] is True for call in calls)
    assert all(call["token"] == "tok" for call in calls)
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_prompts_have_file_list_but_no_diff_or_commit_title(monkeypatch):
    calls = []
    monkeypatch.setattr(summary_service, "ask_repo", _fake_ask_repo(calls=calls))

    await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    for call in calls:
        prompt = call["question"]
        assert "src/auth/jwt.py" in prompt
        assert "fix expiry" not in prompt
        assert "@@" not in prompt
        assert "-EXPIRY=7d" not in prompt
        assert "git show abc1234:<path>" in prompt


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
async def test_plain_text_response_is_retried_with_markdown_reminder(monkeypatch):
    calls = []
    commit_calls = 0

    async def fake(repo_id, question, **kwargs):
        nonlocal commit_calls
        calls.append(question)
        if "whole pull request" in question:
            return PR_MD
        commit_calls += 1
        if commit_calls == 1:
            return "Changed token expiry."
        return COMMIT_MD

    monkeypatch.setattr(summary_service, "ask_repo", fake)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert result["commits"][0]["summary"] == COMMIT_MD
    assert commit_calls == 2
    assert any("beautiful Markdown" in question for question in calls)


@pytest.mark.asyncio
async def test_markdown_check_applies_to_pr_summary(monkeypatch):
    async def fake(repo_id, question, **kwargs):
        if "whole pull request" in question:
            return "Plain text without markdown"
        return COMMIT_MD

    monkeypatch.setattr(summary_service, "ask_repo", fake)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "failed"
    assert result["error_type"] == "summary_generation_failed"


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
