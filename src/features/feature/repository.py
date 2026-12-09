import uuid

from sqlalchemy import select

from src.common.base_repository import BaseRepository
from src.features.docs.enums import FEATURE_TAB_LABELS, FeatureFileType, NodeType
from src.features.docs.models import DocVersion, Node, NodeContent
from src.features.docs.schema import DocBlock, DocTab
from src.features.feature.models import Feature

_TAB_DESCRIPTIONS = {
    "Product Requirements": (
        "What the feature must do and why it matters. Sets the users, goals, "
        "scope and success metrics so an AI coding agent builds the right thing."
    ),
    "Technical Designs": (
        "How the feature will be built: architecture, data shape and key "
        "interfaces. Gives AI assistants a clear structure to follow and "
        "avoids wrong assumptions."
    ),
    "Implementation Plans": (
        "The ordered steps to build the feature, with dependencies and effort. "
        "Turns the design into a task list an AI agent can work through safely."
    ),
    "Testing & QA": (
        "How to prove the feature works: test cases, edge cases and acceptance "
        "criteria. Lets AI-generated changes be checked against clear expectations."
    ),
    "Engineering Decisions": (
        "The key tradeoffs and why each choice was made. Keeps the context so "
        "AI tools do not undo decisions or repeat old mistakes."
    ),
    "Releases": (
        "How the feature ships: rollout, flags, monitoring and rollback. Keeps "
        "AI-assisted code safe in production and easy to recover."
    ),
}


def _tabs_for_feature() -> list[DocTab]:
    return [
        DocTab(
            id=str(uuid.uuid4()),
            label=label,
            file_type=label,
            blocks=[
                DocBlock(
                    id=str(uuid.uuid4()),
                    type="paragraph",
                    text=_TAB_DESCRIPTIONS[label],
                )
            ],
        )
        for label in FEATURE_TAB_LABELS
    ]


class FeatureRepository(BaseRepository):
    async def default_folders(self, workspace_id: uuid.UUID) -> list[Node]:
        rows = (
            await self.db.execute(
                select(Node).where(
                    Node.workspace_id == workspace_id,
                    Node.parent_id.is_(None),
                    Node.type == NodeType.FOLDER,
                    Node.label.in_(FEATURE_TAB_LABELS),
                )
            )
        ).scalars().all()
        order = {label: i for i, label in enumerate(FEATURE_TAB_LABELS)}
        return sorted(rows, key=lambda node: order.get(node.label, len(order)))

    async def features_folder(self, workspace_id: uuid.UUID) -> Node:
        existing = (
            await self.db.execute(
                select(Node).where(
                    Node.workspace_id == workspace_id,
                    Node.parent_id.is_(None),
                    Node.type == NodeType.FOLDER,
                    Node.label == "Features",
                )
            )
        ).scalar_one_or_none()
        if existing:
            return existing
        folder = Node(
            workspace_id=workspace_id,
            parent_id=None,
            type=NodeType.FOLDER,
            label="Features",
            title="Features",
        )
        self.db.add(folder)
        await self.db.flush()
        return folder

    async def create_feature_file(
        self,
        feature: Feature,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        name: str,
    ) -> Node:
        folder = await self.features_folder(workspace_id)
        tabs = _tabs_for_feature()
        content = {"tabs_enabled": True, "tabs": [t.model_dump() for t in tabs]}
        node = Node(
            workspace_id=workspace_id,
            parent_id=folder.id,
            type=NodeType.FILE,
            label=name,
            title=name,
            version=1,
            updated_by=user_id,
            feature_id=feature.id,
            file_type=FeatureFileType.PRODUCT_REQUIREMENTS,
        )
        self.db.add(node)
        await self.db.flush()
        self.db.add(NodeContent(node_id=node.id, label=name, blocks=content))
        self.db.add(
            DocVersion(
                node_id=node.id,
                version=1,
                label=name,
                blocks=content,
                edited_by=user_id,
            )
        )
        await self.db.flush()
        return node

    async def create_example_feature(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> Feature:
        feature = Feature(
            workspace_id=workspace_id,
            name="Feature example",
            description="An example feature with one tab per planning document.",
        )
        self.db.add(feature)
        await self.db.flush()
        await self.create_feature_file(feature, workspace_id, user_id, "Feature example")
        return feature

    async def create_with_tabs(
        self,
        name: str,
        description: str,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Feature:
        feature = Feature(
            workspace_id=workspace_id, name=name, description=description
        )
        self.db.add(feature)
        await self.db.flush()
        await self.create_feature_file(feature, workspace_id, user_id, name)
        return feature

    async def create_with_nodes(
        self,
        name: str,
        description: str,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        folders: list[Node],
    ) -> Feature:
        feature = Feature(
            workspace_id=workspace_id, name=name, description=description
        )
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
