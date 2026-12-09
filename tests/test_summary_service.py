import json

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
        {"sha": "abc1234", "title": "fix expiry", "summary": "Changes expiry.", "files": ["src/auth/jwt.py"]}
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
        SNAPSHOT, repo_id="repo", clone_url="https://example.com/repo.git", head_sha="abc1234"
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
    def paths_in(nodes):
        found = []
        for node in nodes:
            if "path" in node:
                found.append(node["path"])
            found.extend(paths_in(node.get("children", [])))
        return found

    assert paths_in(layers["auth"]["children"]) == ["src/auth/jwt.py"]


@pytest.mark.asyncio
async def test_summary_prompt_contains_commit_diffs(monkeypatch):
    prompts = []

    async def fake_ask_repo(repo_id, question, **kwargs):
        prompts.append(question)
        return json.dumps(VALID)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    await generate_summaries(
        SNAPSHOT, repo_id="repo", clone_url=None, head_sha="abc1234"
    )

    assert "Per-commit diffs" in prompts[0]
    assert "EXPIRY=1d" in prompts[0]
    assert "not a restatement of the message" in prompts[0]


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
        SNAPSHOT, repo_id="repo", clone_url=None, head_sha="abc1234"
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
        SNAPSHOT, repo_id="repo", clone_url=None, head_sha="abc1234"
    )

    assert result["status"] == "failed"
    assert result["error"]
