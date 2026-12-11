import ast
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

OVERVIEW = {
    "pr": "Fixes token expiry.",
    "commits": [
        {"sha": "abc1234", "title": "fix expiry", "summary": "Changes expiry."}
    ],
    "layer_summaries": {"auth": "Auth expiry updated.", "api": "No API change."},
}

FILES = {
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
    }
}

FILE_MARKER = "Use ONLY these file paths: "


def _batch_paths(question: str) -> list[str]:
    line = question.split(FILE_MARKER, 1)[1].splitlines()[0]
    return ast.literal_eval(line)


def _routed_fake(overview=OVERVIEW, files=FILES, calls=None):
    async def fake_ask_repo(repo_id, question, **kwargs):
        if calls is not None:
            calls.append({"question": question, **kwargs})
        if FILE_MARKER in question:
            paths = _batch_paths(question)
            all_files = files.get("file_summaries", {})
            return json.dumps(
                {"file_summaries": {path: all_files[path] for path in paths}}
            )
        if "Convert the response below" in question:
            return json.dumps(overview)
        return json.dumps(overview)

    return fake_ask_repo


@pytest.mark.asyncio
async def test_generate_summaries_builds_validated_tree(monkeypatch):
    calls = []
    monkeypatch.setattr(summary_service, "ask_repo", _routed_fake(calls=calls))

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url="https://example.com/repo.git",
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert calls[0]["keep_repo"] is True
    assert calls[0]["clone_url"] == "https://example.com/repo.git"
    assert result["pr"] == OVERVIEW["pr"]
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
    invalid = {**OVERVIEW, "layer_summaries": {"auth": "Auth expiry updated."}}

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
async def test_prompts_require_repo_context_and_batch_files(monkeypatch):
    calls = []
    monkeypatch.setattr(summary_service, "ask_repo", _routed_fake(calls=calls))

    await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    overview_prompt = calls[0]["question"]
    assert "repository is checked out in your working directory" in overview_prompt
    assert "abc1234" in overview_prompt
    assert "PR description" not in overview_prompt
    assert "file_summaries" not in overview_prompt

    file_prompt = calls[1]["question"]
    assert "file_summaries" in file_prompt
    assert "src/auth/jwt.py" in file_prompt


@pytest.mark.asyncio
async def test_extra_commit_files_from_agent_are_ignored(monkeypatch):
    overview = {
        **OVERVIEW,
        "commits": [{**OVERVIEW["commits"][0], "files": ["tests/test_account_cascade.py"]}],
    }
    monkeypatch.setattr(summary_service, "ask_repo", _routed_fake(overview=overview))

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
        if "Convert the response below" in question or FILE_MARKER in question:
            return json.dumps(OVERVIEW if FILE_MARKER not in question else FILES)
        if len(prompts) == 1:
            return json.dumps({"pr": "only pr"})
        return json.dumps(OVERVIEW)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert "invalid" in prompts[1].lower()


@pytest.mark.asyncio
async def test_generate_summaries_repairs_markdown_response(monkeypatch):
    prompts = []

    async def fake_ask_repo(repo_id, question, **kwargs):
        prompts.append(question)
        if "Convert the response below" in question:
            return json.dumps(OVERVIEW)
        if FILE_MARKER in question:
            return json.dumps(FILES)
        return "## Summary\n\nThis PR changes auth expiry."

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert "Convert the response below" in prompts[1]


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
        **OVERVIEW,
        "commits": [
            {"sha": "sha-one", "title": "one", "summary": "x"},
            {"sha": "sha-one", "title": "one", "summary": "y"},
        ],
    }

    monkeypatch.setattr(summary_service, "ask_repo", _routed_fake(overview=duplicate))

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
        if FILE_MARKER in question:
            return json.dumps(FILES)
        if len(prompts) == 1:
            return json.dumps(
                {
                    **OVERVIEW,
                    "commits": [{"sha": "wrongsha", "title": "x", "summary": "y"}],
                }
            )
        return json.dumps(OVERVIEW)

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        SNAPSHOT,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert "invalid" in prompts[1].lower()


@pytest.mark.asyncio
async def test_files_are_summarized_in_batches(monkeypatch):
    files = [
        {"path": f"src/features/mod{i}/service.py", "additions": 1, "deletions": 0}
        for i in range(12)
    ]
    snapshot = {**SNAPSHOT, "files": files, "commit_diffs": []}
    file_calls = []

    async def fake_ask_repo(repo_id, question, **kwargs):
        if FILE_MARKER in question:
            paths = _batch_paths(question)
            file_calls.append(paths)
            return json.dumps(
                {
                    "file_summaries": {
                        path: {
                            "overview": "changed",
                            "changes": [],
                            "why": "",
                            "impact": "",
                            "checks": [],
                        }
                        for path in paths
                    }
                }
            )
        return json.dumps(
            {
                "pr": "PR summary",
                "commits": [{"sha": "abc1234", "title": "fix expiry", "summary": "x"}],
                "layer_summaries": {"services": "changed"},
            }
        )

    monkeypatch.setattr(summary_service, "ask_repo", fake_ask_repo)

    result = await generate_summaries(
        snapshot,
        repo_id="repo",
        clone_url=None,
        head_sha="abc1234",
        framework="fastapi",
    )

    assert result["status"] == "ready"
    assert len(file_calls) == 2
    assert sum(len(batch) for batch in file_calls) == 12
