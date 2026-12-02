import uuid

from sqlalchemy import select

from src.common.base_repository import BaseRepository
from src.features.docs.enums import FeatureFileType, NodeType
from src.features.docs.models import DocVersion, Node, NodeContent
from src.features.docs.repository import DEFAULT_FOLDER_LABELS
from src.features.feature.models import Feature


class FeatureRepository(BaseRepository):
    async def default_folders(self, workspace_id: uuid.UUID) -> list[Node]:
        rows = (
            await self.db.execute(
                select(Node).where(
                    Node.workspace_id == workspace_id,
                    Node.parent_id.is_(None),
                    Node.type == NodeType.FOLDER,
                    Node.label.in_(DEFAULT_FOLDER_LABELS),
                )
            )
        ).scalars().all()
        order = {label: i for i, label in enumerate(DEFAULT_FOLDER_LABELS)}
        return sorted(rows, key=lambda node: order.get(node.label, len(order)))

    async def create_with_nodes(
        self,
        name: str,
        description: str,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        folders: list[Node],
    ) -> Feature:
        feature = Feature(name=name, description=description)
        self.db.add(feature)
        await self.db.flush()

        for folder in folders:
            blocks = [
                {"id": str(uuid.uuid4()), "type": "paragraph", "text": description}
            ]
            node = Node(
                workspace_id=workspace_id,
                parent_id=folder.id,
                type=NodeType.FILE,
                label=name,
                title=name,
                version=1,
                updated_by=user_id,
                feature_id=feature.id,
                file_type=FeatureFileType(folder.label),
            )
            self.db.add(node)
            await self.db.flush()
            self.db.add(NodeContent(node_id=node.id, label=name, blocks=blocks))
            self.db.add(
                DocVersion(
                    node_id=node.id,
                    version=1,
                    label=name,
                    blocks=blocks,
                    edited_by=user_id,
                )
            )
        return feature

    async def get_all(self) -> list[Feature]:
        return list(
            (
                await self.db.execute(
                    select(Feature).order_by(Feature.created_at.desc())
                )
            )
            .scalars()
            .all()
        )

    async def get(self, feature_id: uuid.UUID) -> Feature | None:
        return (
            await self.db.execute(
                select(Feature).where(Feature.id == feature_id)
            )
        ).scalar_one_or_none()

    async def files(self, feature_id: uuid.UUID) -> list[Node]:
        return list(
            (
                await self.db.execute(
                    select(Node)
                    .where(Node.feature_id == feature_id)
                    .order_by(Node.created_at)
                )
            )
            .scalars()
            .all()
        )
