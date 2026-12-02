"""Use three default feature folders instead of six.

Revision ID: f2e3d4c5b6a7
Revises: e7f8a9b0c1d2
"""

from alembic import op

revision = "f2e3d4c5b6a7"
down_revision = "e7f8a9b0c1d2"
branch_labels = None
depends_on = None

_OLD_LABELS = (
    "Product Requirements",
    "Technical Designs",
    "Implementation Plans",
    "Testing & QA",
    "Engineering Decisions",
    "Releases",
)
_MERGED_OLD_LABELS = (
    "Product Requirements",
    "Technical Designs",
    "Implementation Plans",
    "Testing & QA",
    "Engineering Decisions",
)
_NEW_LABELS = ("Requirements", "Design & Decisions", "Testing")


def _sql_list(values: tuple[str, ...]) -> str:
    return ", ".join("'" + value.replace("'", "''") + "'" for value in values)


_OLD_LABELS_SQL = _sql_list(_OLD_LABELS)
_MERGED_OLD_LABELS_SQL = _sql_list(_MERGED_OLD_LABELS)
_NEW_LABELS_SQL = _sql_list(_NEW_LABELS)
_NEW_VALUES_SQL = ", ".join(f"({_sql_list((label,))})" for label in _NEW_LABELS)
_OLD_VALUES_SQL = ", ".join(f"({_sql_list((label,))})" for label in _OLD_LABELS)


def upgrade() -> None:
    op.execute(f"CREATE TYPE feature_file_type_new AS ENUM ({_NEW_LABELS_SQL})")
    op.execute(
        """
        ALTER TABLE node
        ALTER COLUMN file_type TYPE feature_file_type_new
        USING (
            CASE file_type::text
                WHEN 'Product Requirements' THEN 'Requirements'
                WHEN 'Technical Designs' THEN 'Design & Decisions'
                WHEN 'Implementation Plans' THEN 'Design & Decisions'
                WHEN 'Engineering Decisions' THEN 'Design & Decisions'
                WHEN 'Testing & QA' THEN 'Testing'
                ELSE NULL
            END
        )::feature_file_type_new
        """
    )
    op.execute("DROP TYPE feature_file_type")
    op.execute("ALTER TYPE feature_file_type_new RENAME TO feature_file_type")

    op.execute(
        f"""
        INSERT INTO node (workspace_id, parent_id, type, label, title, shared)
        SELECT ws.workspace_id, NULL, 'folder', labels.label, labels.label, FALSE
        FROM (
            SELECT DISTINCT workspace_id
            FROM node
            WHERE parent_id IS NULL
              AND type = 'folder'
              AND label IN ({_OLD_LABELS_SQL})
        ) AS ws
        CROSS JOIN (VALUES {_NEW_VALUES_SQL}) AS labels(label)
        WHERE NOT EXISTS (
            SELECT 1
            FROM node existing
            WHERE existing.workspace_id = ws.workspace_id
              AND existing.parent_id IS NULL
              AND existing.type = 'folder'
              AND existing.label = labels.label
        )
        """
    )
    op.execute(
        f"""
        UPDATE node AS child
        SET parent_id = target.id
        FROM node AS old_folder
        JOIN node AS target
          ON target.workspace_id = old_folder.workspace_id
         AND target.parent_id IS NULL
         AND target.type = 'folder'
         AND target.label = CASE old_folder.label
             WHEN 'Product Requirements' THEN 'Requirements'
             WHEN 'Technical Designs' THEN 'Design & Decisions'
             WHEN 'Implementation Plans' THEN 'Design & Decisions'
             WHEN 'Engineering Decisions' THEN 'Design & Decisions'
             WHEN 'Testing & QA' THEN 'Testing'
         END
        WHERE child.parent_id = old_folder.id
          AND old_folder.parent_id IS NULL
          AND old_folder.type = 'folder'
          AND old_folder.label IN ({_MERGED_OLD_LABELS_SQL})
        """
    )
    op.execute(
        f"""
        DELETE FROM node
        WHERE parent_id IS NULL
          AND type = 'folder'
          AND label IN ({_MERGED_OLD_LABELS_SQL})
        """
    )


def downgrade() -> None:
    op.execute(f"CREATE TYPE feature_file_type_old AS ENUM ({_OLD_LABELS_SQL})")
    op.execute(
        """
        ALTER TABLE node
        ALTER COLUMN file_type TYPE feature_file_type_old
        USING (
            CASE file_type::text
                WHEN 'Requirements' THEN 'Product Requirements'
                WHEN 'Design & Decisions' THEN 'Technical Designs'
                WHEN 'Testing' THEN 'Testing & QA'
                ELSE NULL
            END
        )::feature_file_type_old
        """
    )
    op.execute("DROP TYPE feature_file_type")
    op.execute("ALTER TYPE feature_file_type_old RENAME TO feature_file_type")

    op.execute(
        f"""
        INSERT INTO node (workspace_id, parent_id, type, label, title, shared)
        SELECT ws.workspace_id, NULL, 'folder', labels.label, labels.label, FALSE
        FROM (
            SELECT DISTINCT workspace_id
            FROM node
            WHERE parent_id IS NULL
              AND type = 'folder'
              AND label IN ({_NEW_LABELS_SQL})
        ) AS ws
        CROSS JOIN (VALUES {_OLD_VALUES_SQL}) AS labels(label)
        WHERE NOT EXISTS (
            SELECT 1
            FROM node existing
            WHERE existing.workspace_id = ws.workspace_id
              AND existing.parent_id IS NULL
              AND existing.type = 'folder'
              AND existing.label = labels.label
        )
        """
    )
    op.execute(
        f"""
        UPDATE node AS child
        SET parent_id = target.id
        FROM node AS new_folder
        JOIN node AS target
          ON target.workspace_id = new_folder.workspace_id
         AND target.parent_id IS NULL
         AND target.type = 'folder'
         AND target.label = CASE new_folder.label
             WHEN 'Requirements' THEN 'Product Requirements'
             WHEN 'Design & Decisions' THEN 'Technical Designs'
             WHEN 'Testing' THEN 'Testing & QA'
         END
        WHERE child.parent_id = new_folder.id
          AND new_folder.parent_id IS NULL
          AND new_folder.type = 'folder'
          AND new_folder.label IN ({_NEW_LABELS_SQL})
        """
    )
    op.execute(
        f"""
        DELETE FROM node
        WHERE parent_id IS NULL
          AND type = 'folder'
          AND label IN ({_NEW_LABELS_SQL})
        """
    )
