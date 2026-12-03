import enum


class WorkspaceRole(str, enum.Enum):
    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


class NodeType(str, enum.Enum):
    FOLDER = "folder"
    FILE = "file"


class FeatureFileType(str, enum.Enum):
    PRODUCT_REQUIREMENTS = "Product Requirements"
    TECHNICAL_DESIGNS = "Technical Designs"
    IMPLEMENTATION_PLANS = "Implementation Plans"
    TESTING_QA = "Testing & QA"
    ENGINEERING_DECISIONS = "Engineering Decisions"
    RELEASES = "Releases"


FEATURE_TAB_LABELS = tuple(item.value for item in FeatureFileType)


ROLE_RANK = {
    WorkspaceRole.VIEWER: 1,
    WorkspaceRole.EDITOR: 2,
    WorkspaceRole.OWNER: 3,
}
