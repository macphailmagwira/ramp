import uuid

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.features.docs.models import Node
from src.features.docs.repository import DocsRepository
from src.features.docs.schema import KnowledgeNode
from src.features.feature.repository import FeatureRepository
from src.features.feature.schema import FeatureCreate, FeatureResponse, FeatureUpdate


class FeatureService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.features = FeatureRepository(db)
        self.docs = DocsRepository(db)

    async def create(
        self,
        workspace_id: uuid.UUID,
        payload: FeatureCreate,
        user_id: uuid.UUID,
        account_id: uuid.UUID | None,
    ) -> FeatureResponse:
        workspace = await self.docs.get_workspace(workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail="Workspace not found")
        feature = await self.features.create_with_tabs(
            payload.name, payload.description, workspace_id, user_id
        )
        await self.db.commit()
        await self.db.refresh(feature)
        return FeatureResponse.model_validate(feature)

    async def get_all(self) -> list[FeatureResponse]:
        return [
            FeatureResponse.model_validate(feature)
            for feature in await self.features.get_all()
        ]

    async def get(self, feature_id: uuid.UUID) -> FeatureResponse:
        feature = await self.features.get(feature_id)
        if feature is None:
            raise HTTPException(status_code=404, detail="Feature not found")
        return FeatureResponse.model_validate(feature)

    async def rename(
        self,
        feature_id: uuid.UUID,
        payload: FeatureUpdate,
        account_id: uuid.UUID | None,
    ) -> FeatureResponse:
        feature = await self.features.get(feature_id)
        if feature is None:
            raise HTTPException(status_code=404, detail="Feature not found")
        workspace = (
            await self.docs.get_workspace(feature.workspace_id)
            if feature.workspace_id
            else None
        )
        if workspace is None or workspace.account_id != account_id:
            raise HTTPException(status_code=404, detail="Feature not found")
        feature.name = payload.name
        await self.db.commit()
        await self.db.refresh(feature)
        return FeatureResponse.model_validate(feature)

    async def get_files(self, feature_id: uuid.UUID) -> list[KnowledgeNode]:
        if await self.features.get(feature_id) is None:
            raise HTTPException(status_code=404, detail="Feature not found")
        return [_file_response(node) for node in await self.features.files(feature_id)]


def _file_response(node: Node) -> KnowledgeNode:
    return KnowledgeNode(
        id=node.id,
        workspace_id=node.workspace_id,
        parent_id=node.parent_id,
        type=node.type.value if hasattr(node.type, "value") else node.type,
        label=node.label,
        title=node.title,
        version=node.version,
        shared=node.shared,
        updated_at=node.updated_at,
        updated_by=node.updated_by,
        feature_id=node.feature_id,
        file_type=node.file_type.value if node.file_type else None,
    )
