import enum


class WorkspaceRole(str, enum.Enum):
    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


class NodeType(str, enum.Enum):
    FOLDER = "folder"
    FILE = "file"


class FeatureFileType(str, enum.Enum):
    REQUIREMENTS = "Requirements"
    DESIGN_DECISIONS = "Design & Decisions"
    TESTING = "Testing"


ROLE_RANK = {
    WorkspaceRole.VIEWER: 1,
    WorkspaceRole.EDITOR: 2,
    WorkspaceRole.OWNER: 3,
}
