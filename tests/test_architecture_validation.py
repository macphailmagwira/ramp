import pytest

from src.features.ai import bedrock
from src.features.architecture import service as arch_service


@pytest.mark.asyncio
async def test_ask_json_retries_incomplete_response(monkeypatch):
    prompts = []

    def fake_invoke_qwen(prompt, system, max_tokens=300):
        prompts.append(prompt)
        if len(prompts) == 1:
            return '{"description": ""}'
        return '{"description": "Handles login and tokens."}'

    monkeypatch.setattr(arch_service, "invoke_qwen", fake_invoke_qwen)
    monkeypatch.setattr(bedrock, "invoke_qwen", fake_invoke_qwen)

    import asyncio

    result = await arch_service._ask_json(
        "Describe this component.", asyncio.Semaphore(1), arch_service._require_description
    )

    assert result == {"description": "Handles login and tokens."}
    assert len(prompts) == 2
    assert "invalid" in prompts[1].lower()


@pytest.mark.asyncio
async def test_ask_json_returns_empty_after_retries(monkeypatch):
    def fake_invoke_qwen(prompt, system, max_tokens=300):
        return "not json"

    monkeypatch.setattr(arch_service, "invoke_qwen", fake_invoke_qwen)
    monkeypatch.setattr(bedrock, "invoke_qwen", fake_invoke_qwen)

    import asyncio

    result = await arch_service._ask_json(
        "Describe this component.", asyncio.Semaphore(1), arch_service._require_description
    )

    assert result == {}
