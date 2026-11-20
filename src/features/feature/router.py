import logging
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_db_session
from src.features.docs.enums import WorkspaceRole
from src.features.docs.permissions import require_workspace_role
from src.features.docs.schema import KnowledgeNode
from src.features.feature.schema import FeatureCreate, FeatureResponse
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
    user: EnrichedUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> FeatureResponse:
    return await FeatureService(db).create(
        workspace_id, payload, user.id, user.account_id
    )


@features_router.get("/features", response_model=list[FeatureResponse])
async def list_features(
    db: AsyncSession = Depends(get_db_session),
) -> list[FeatureResponse]:
    return await FeatureService(db).get_all()


@features_router.get(
    "/features/{feature_id}/files", response_model=list[KnowledgeNode]
)
async def list_feature_files(
    feature_id: UUID,
    db: AsyncSession = Depends(get_db_session),
) -> list[KnowledgeNode]:
    return await FeatureService(db).get_files(feature_id)
