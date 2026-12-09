import json
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.features.docs.enums import WorkspaceRole
from src.features.docs.permissions import require_workspace_role
from src.features.docs.schema import KnowledgeNode
from src.features.feature.schema import FeatureCreate, FeatureResponse, FeatureUpdate
from src.features.feature.service import FeatureService
from src.middleware.user_context import EnrichedUserContext, get_current_user

logger = logging.getLogger("api-main.features.router")

features_router = APIRouter(tags=["features"])


@features_router.post(
    "/workspaces/{workspace_id}/features",
    response_model=FeatureResponse,
    status_code=201,
    dependencies=[Depends(require_workspace_role(WorkspaceRole.EDITOR))],
)
async def create_feature(
    workspace_id: UUID,
    payload: FeatureCreate,
    request: Request,
    user: EnrichedUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> FeatureResponse:
    logger.info(
        "FEATURE_GENERATE_REQUEST %s",
        json.dumps(
            {
                "method": request.method,
                "url": str(request.url),
                "workspace_id": str(workspace_id),
                "user_id": user.user_id,
                "account_id": str(user.account_id),
                "body": payload.model_dump(),
                "headers": {
                    key: "<redacted>"
                    if key.lower() in {"authorization", "cookie", "proxy-authorization"}
                    else value
                    for key, value in request.headers.items()
                },
                "client_ip": request.client.host if request.client else None,
            },
            default=str,
        ),
    )
    return await FeatureService(db).create(
        workspace_id, payload, user.id, user.account_id
    )


@features_router.patch("/features/{feature_id}", response_model=FeatureResponse)
async def rename_feature(
    feature_id: UUID,
    payload: FeatureUpdate,
    user: EnrichedUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> FeatureResponse:
    return await FeatureService(db).rename(feature_id, payload, user.account_id)


@features_router.get("/features", response_model=list[FeatureResponse])
async def list_features(
    db: AsyncSession = Depends(get_db_session),
) -> list[FeatureResponse]:
    return await FeatureService(db).get_all()


@features_router.get("/features/{feature_id}", response_model=FeatureResponse)
async def get_feature(
    feature_id: UUID,
    db: AsyncSession = Depends(get_db_session),
) -> FeatureResponse:
    return await FeatureService(db).get(feature_id)


@features_router.get("/features/{feature_id}/files", response_model=list[KnowledgeNode])
async def list_feature_files(
    feature_id: UUID,
    db: AsyncSession = Depends(get_db_session),
) -> list[KnowledgeNode]:
    return await FeatureService(db).get_files(feature_id)
