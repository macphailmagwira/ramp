import json

import httpx
import pytest

from src.features.github.services import summary_service
from src.features.github.services.summary_service import generate_summaries

SNAPSHOT = {
    "pr_meta": {"body": "fix auth expiry"},
    "files": [
        {
            "path": "src/auth/jwt.py",
            "additions": 4,
            "deletions": 1,
            "patch": "@@ -1 +1 @@\n-old\n+new",
        },
        {
            "path": "src/features/github/router.py",
            "additions": 2,
            "deletions": 0,
            "patch": "@@ -1 +1 @@\n-old\n+new",
        },
    ],
    "commits": [{"sha": "abc1234", "message": "fix expiry"}],
    "commit_diffs": [
        {
            "sha": "abc1234",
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

VALID = {
    "pr": "Fixes token expiry.",
    "commits": [
        {"sha": "abc1234", "title": "fix expiry", "summary": "Changes expiry."}
    ],
    "layer_summaries": {"auth": "Auth expiry updated.", "api": "No API change."},
    "file_summaries": {
        "src/auth/jwt.py": {
            "overview": "Expiry changed.",
            "changes": ["1 day expiry"],
            "why": "security",
            "impact": "sessions",
            "checks": [],
        },
        "src/features/github/router.py": {
            "overview": "Webhook tweak.",
            "changes": [],
            "why": "",
            "impact": "",
            "checks": [],
        },
    },
}


@pytest.mark.asyncio
async def test_generate_summaries_builds_validated_tree(monkeypatch):
    calls = []

    async def fake_ask_repo(repo_id, question, **kwargs):
        calls.append(kwargs)
        return json.dumps(VALID)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url="https://example.com/repo.git",
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert "ref" not in calls[0]
    assert calls[0]["keep_repo"] is True
    assert result["pr"] == VALID["pr"]
    assert result["commits"][0]["sha"] == "abc1234"
    assert result["commits"][0]["title"] == "fix expiry"
    layers = {layer["id"]: layer for layer in result["layers"]}
    assert "auth" in layers
    assert "api" in layers
    assert [item["path"] for item in layers["auth"]["files"]] == ["src/auth/jwt.py"]
    assert [item["path"] for item in layers["api"]["files"]] == [
        "src/features/github/router.py"
    ]
    assert "children" not in layers["auth"]


@pytest.mark.asyncio
async def test_generate_summaries_fails_loudly_for_unknown_framework(monkeypatch):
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

    assert result["status"] == "failed"
    assert result["error_type"] == "unsupported_framework"
    assert result["framework"] == "Laravel"


@pytest.mark.asyncio
async def test_generate_summaries_fails_loudly_for_unmapped_path(monkeypatch):
    async def fail_ask_repo(*args, **kwargs):
        raise AssertionError("mapping failure must not call the LLM")

    monkeypatch.setattr(summary_service, "ask_repo", fail_ask_repo)

    snapshot = {
        **SNAPSHOT,
        "files": [{"path": "src/unknown/thing.rb", "additions": 1, "deletions": 0}],
    }
    result = await generate_summaries(
        snapshot,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "failed"
    assert result["error_type"] == "unmapped_path"
    assert result["paths"] == ["src/unknown/thing.rb"]


@pytest.mark.asyncio
async def test_generate_summaries_fails_loudly_for_missing_layer_summary(monkeypatch):
    invalid = {
        **VALID,
        "layer_summaries": {"auth": "Auth expiry updated."},
    }

    async def fake_ask_repo(repo_id, question, **kwargs):
        return json.dumps(invalid)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "failed"
    assert result["error_type"] == "missing_layer_summary"
    assert result["missing_layers"] == ["api"]


@pytest.mark.asyncio
async def test_summary_prompt_requires_repo_context(monkeypatch):
    prompts = []

    async def fake_ask_repo(repo_id, question, **kwargs):
        prompts.append(question)
        return json.dumps(VALID)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    prompt = prompts[0]
    assert "repository is checked out in your working directory" in prompt
    assert "open the changed file" in prompt
    assert "src/auth/jwt.py" in prompt
    assert "abc1234" in prompt
    assert "Per-commit diffs" not in prompt
    assert "PR description" not in prompt


@pytest.mark.asyncio
async def test_extra_commit_files_from_agent_are_ignored(monkeypatch):
    payload = {
        **VALID,
        "commits": [
            {**VALID["commits"][0], "files": ["tests/test_account_cascade.py"]}
        ],
    }

    async def fake_ask_repo(repo_id, question, **kwargs):
        return json.dumps(payload)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert result["commits"][0]["sha"] == "abc1234"


@pytest.mark.asyncio
async def test_generate_summaries_retries_with_validation_error(monkeypatch):
    prompts = []

    async def fake_ask_repo(repo_id, question, **kwargs):
        prompts.append(question)
        if len(prompts) == 1:
            return json.dumps({"pr": "only pr"})
        return json.dumps(VALID)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert len(prompts) == 2
    assert "invalid" in prompts[1].lower()


@pytest.mark.asyncio
async def test_generate_summaries_repairs_markdown_response(monkeypatch):
    prompts = []

    async def fake_ask_repo(repo_id, question, **kwargs):
        prompts.append(question)
        if len(prompts) == 1:
            return "## Summary\n\nThis PR changes auth expiry."
        return json.dumps(VALID)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert len(prompts) == 2
    assert "Convert the response below into valid JSON" in prompts[1]


@pytest.mark.asyncio
async def test_generate_summaries_does_not_retry_timeouts(monkeypatch):
    calls = 0

    async def fake_ask_repo(repo_id, question, **kwargs):
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert calls == 1
    assert result["status"] == "failed"
    assert result["error_type"] == "summary_timeout"
    assert "ReadTimeout" in result["error"]


@pytest.mark.asyncio
async def test_duplicate_commit_shas_are_rejected(monkeypatch):
    snapshot = {
        **SNAPSHOT,
        "commits": [
            {"sha": "sha-one", "message": "one"},
            {"sha": "sha-two", "message": "two"},
        ],
    }
    duplicate = {
        **VALID,
        "commits": [
            {"sha": "sha-one", "title": "one", "summary": "x"},
            {"sha": "sha-one", "title": "one", "summary": "y"},
        ],
    }

    async def fake_ask_repo(repo_id, question, **kwargs):
        return json.dumps(duplicate)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        snapshot,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "failed"
    assert "duplicate commit shas" in result["error"]


@pytest.mark.asyncio
async def test_commit_sha_mismatch_retries_with_correction(monkeypatch):
    prompts = []

    async def fake_ask_repo(repo_id, question, **kwargs):
        prompts.append(question)
        if len(prompts) == 1:
            return json.dumps(
                {
                    **VALID,
                    "commits": [
                        {"sha": "wrongsha", "title": "x", "summary": "y"}
                    ],
                }
            )
        return json.dumps(VALID)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert len(prompts) == 2
    assert "invalid" in prompts[1].lower()


@pytest.mark.asyncio
async def test_generate_summaries_fails_after_retries(monkeypatch):
    async def fake_ask_repo(repo_id, question, **kwargs):
        return "not json"

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "failed"
    assert result["error"]
