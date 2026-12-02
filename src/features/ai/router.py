import json
import logging

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from src.common.kilo_client import stream_repo_answer
from src.features.ai.schema import KiloAskRequest
from src.features.architecture.router import architecture_router
from src.features.storybook.router import storybook_router

logger = logging.getLogger("api-main.ai.router")

ai_router = APIRouter(prefix="/ai", tags=["ai"])
ai_router.include_router(architecture_router)
ai_router.include_router(storybook_router)


@ai_router.post("/repo/ask", summary="Ask a repo a question, streamed as plain text")
async def ask_repo_endpoint(payload: KiloAskRequest, request: Request):
    user = getattr(request.state, "user", None)
    logger.info(
        "FEATURE_GENERATE_REQUEST %s",
        json.dumps(
            {
                "method": request.method,
                "url": str(request.url),
                "body": payload.model_dump(),
                "headers": {
                    key: "<redacted>"
                    if key.lower() in {"authorization", "cookie", "proxy-authorization"}
                    else value
                    for key, value in request.headers.items()
                },
                "user": user.to_dict() if user else None,
                "client_ip": request.client.host if request.client else None,
            },
            default=str,
        ),
    )

    async def chunks():
        answer = []
        async for chunk in stream_repo_answer(
            payload.repo_id,
            payload.question,
            clone_url=payload.clone_url,
            ref=payload.ref,
            keep_repo=payload.keep_repo,
        ):
            answer.append(chunk)
        yield "".join(answer)

    return StreamingResponse(chunks(), media_type="text/plain; charset=utf-8")
