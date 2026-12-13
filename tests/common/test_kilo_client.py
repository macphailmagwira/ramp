import json

import httpx
import pytest

from src.common.kilo_client import KiloClient, KiloError


def _sse(events: list[dict]) -> str:
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events)


def _part_updated(session_id: str, part_id: str, part_type: str) -> dict:
    return {
        "type": "message.part.updated",
        "properties": {
            "sessionID": session_id,
            "part": {"id": part_id, "type": part_type},
        },
    }


def _text_delta(session_id: str, text: str, part_id: str = "part_1") -> dict:
    return {
        "type": "message.part.delta",
        "properties": {
            "sessionID": session_id,
            "partID": part_id,
            "field": "text",
            "delta": text,
        },
    }


def _transport(events: list[dict], captured: dict | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/session" and request.method == "POST":
            if captured is not None:
                captured["directory"] = request.url.params.get("directory")
                captured["session_body"] = json.loads(request.content)
            return httpx.Response(200, json={"id": "ses_1"})
        if path == "/session/ses_1/message" and request.method == "POST":
            if captured is not None:
                captured["prompt_body"] = json.loads(request.content)
            return httpx.Response(200, json={"id": "msg_1"})
        if path == "/event":
            return httpx.Response(
                200,
                text=_sse(events),
                headers={"content-type": "text/event-stream"},
            )
        if path.startswith("/session/ses_1/permissions/") and request.method == "POST":
            if captured is not None:
                captured["permission_body"] = json.loads(request.content)
            return httpx.Response(200, json={"ok": True})
        if path == "/question/que_1/reply" and request.method == "POST":
            if captured is not None:
                captured["question_body"] = json.loads(request.content)
            return httpx.Response(200, json=True)
        if path == "/session/ses_1" and request.method == "DELETE":
            return httpx.Response(200, json=True)
        raise AssertionError(f"Unexpected request: {request.method} {path}")

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_ask_collects_only_matching_session_deltas(tmp_path):
    (tmp_path / "repo-123").mkdir()
    events = [
        _part_updated("ses_1", "part_1", "text"),
        _text_delta("ses_1", "Hello "),
        _text_delta("ses_other", "NO"),
        _text_delta("ses_1", "world"),
        {"type": "session.idle", "properties": {"sessionID": "ses_1"}},
    ]
    captured: dict = {}
    client = KiloClient(
        base_url="http://test",
        repos_dir=tmp_path,
        transport=_transport(events, captured),
    )

    chunks: list[str] = []
    answer = await client.ask("repo-123", "q", on_chunk=chunks.append)

    assert answer == "Hello world"
    assert chunks == ["Hello ", "world"]
    assert captured["directory"] == str(tmp_path / "repo-123")
    assert captured["prompt_body"] == {
        "agent": "ask",
        "variant": "none",
        "parts": [{"type": "text", "text": "q"}],
    }


@pytest.mark.asyncio
async def test_thinking_deltas_are_excluded(tmp_path):
    (tmp_path / "repo-123").mkdir()
    events = [
        _part_updated("ses_1", "part_thinking", "thinking"),
        _text_delta("ses_1", "thinking out loud", part_id="part_thinking"),
        _part_updated("ses_1", "part_1", "text"),
        _text_delta("ses_1", "the answer"),
        {"type": "session.idle", "properties": {"sessionID": "ses_1"}},
    ]
    client = KiloClient(
        base_url="http://test",
        repos_dir=tmp_path,
        transport=_transport(events),
    )

    assert await client.ask("repo-123", "q") == "the answer"


@pytest.mark.asyncio
async def test_reasoning_part_deltas_are_excluded(tmp_path):
    (tmp_path / "repo-123").mkdir()
    events = [
        _part_updated("ses_1", "part_reasoning", "reasoning"),
        _text_delta("ses_1", "secret reasoning", part_id="part_reasoning"),
        _part_updated("ses_1", "part_1", "text"),
        _text_delta("ses_1", "the answer"),
        {"type": "session.idle", "properties": {"sessionID": "ses_1"}},
    ]
    client = KiloClient(
        base_url="http://test",
        repos_dir=tmp_path,
        transport=_transport(events),
    )

    assert await client.ask("repo-123", "q") == "the answer"


@pytest.mark.asyncio
async def test_execution_failed_raises(tmp_path):
    (tmp_path / "repo-123").mkdir()
    events = [
        {
            "type": "session.error",
            "properties": {
                "sessionID": "ses_1",
                "error": {"name": "APIError", "data": {"message": "boom"}},
            },
        }
    ]
    client = KiloClient(base_url="http://test", repos_dir=tmp_path, transport=_transport(events))

    with pytest.raises(KiloError, match="boom"):
        await client.ask("repo-123", "q")


@pytest.mark.asyncio
async def test_permission_updated_is_approved(tmp_path):
    (tmp_path / "repo-123").mkdir()
    events = [
        {
            "type": "permission.updated",
            "properties": {"sessionID": "ses_1", "id": "perm_1"},
        },
        {"type": "session.idle", "properties": {"sessionID": "ses_1"}},
    ]
    captured: dict = {}
    client = KiloClient(
        base_url="http://test",
        repos_dir=tmp_path,
        transport=_transport(events, captured),
    )

    await client.ask("repo-123", "q")

    assert captured["permission_body"] == {"response": "approve"}


@pytest.mark.asyncio
async def test_permission_asked_is_approved(tmp_path):
    (tmp_path / "repo-123").mkdir()
    events = [
        {
            "type": "permission.asked",
            "properties": {"sessionID": "ses_1", "id": "perm_1"},
        },
        {"type": "session.idle", "properties": {"sessionID": "ses_1"}},
    ]
    captured: dict = {}
    client = KiloClient(
        base_url="http://test",
        repos_dir=tmp_path,
        transport=_transport(events, captured),
    )

    await client.ask("repo-123", "q")

    assert captured["permission_body"] == {"response": "approve"}


@pytest.mark.asyncio
async def test_question_asked_gets_a_reminder_reply(tmp_path):
    (tmp_path / "repo-123").mkdir()
    events = [
        {
            "type": "question.asked",
            "properties": {
                "sessionID": "ses_1",
                "id": "que_1",
                "questions": [
                    {
                        "question": "Please provide the summary.",
                        "header": "Summary",
                        "options": [{"label": "Generate Summary", "description": "do it"}],
                    }
                ],
            },
        },
        {"type": "session.idle", "properties": {"sessionID": "ses_1"}},
    ]
    captured: dict = {}
    client = KiloClient(
        base_url="http://test",
        repos_dir=tmp_path,
        transport=_transport(events, captured),
    )

    await client.ask("repo-123", "q")

    answer = captured["question_body"]["answers"][0][0]
    assert "Do not ask me questions" in answer
    assert "git show <sha>:<path>" in answer
    assert "beautiful Markdown" in answer


@pytest.mark.asyncio
async def test_missing_checkout_raises(tmp_path):
    client = KiloClient(base_url="http://test", repos_dir=tmp_path, transport=_transport([]))

    with pytest.raises(KiloError, match="not found"):
        await client.ask("does-not-exist", "q")


@pytest.mark.asyncio
async def test_invalid_repo_id_raises(tmp_path):
    client = KiloClient(base_url="http://test", repos_dir=tmp_path, transport=_transport([]))

    with pytest.raises(ValueError, match="Invalid repo_id"):
        await client.ask("../escape", "q")
