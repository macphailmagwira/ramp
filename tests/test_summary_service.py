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
}

VALID = {
    "pr": "Fixes token expiry.",
    "commits": [
        {"sha": "abc1234", "summary": "Changes expiry.", "files": ["src/auth/jwt.py"]}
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
    async def fake_ask_repo(repo_id, question, **kwargs):
        return json.dumps(VALID)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT, repo_id="repo", clone_url="https://example.com/repo.git", head_sha="abc1234"
    )

    assert result["status"] == "ready"
    assert result["pr"] == VALID["pr"]
    assert result["commits"][0]["sha"] == "abc1234"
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
