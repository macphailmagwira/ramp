"""Tag generated feature files with their file type.

Revision ID: e7f8a9b0c1d2
Revises: d1e2f3a4b5c6
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e7f8a9b0c1d2"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TYPE feature_file_type AS ENUM (
            'Product Requirements',
            'Technical Designs',
            'Implementation Plans',
            'Testing & QA',
            'Engineering Decisions',
            'Releases'
        )
        """
    )
    op.add_column(
        "node",
        sa.Column(
            "file_type",
            postgresql.ENUM(
                "Product Requirements",
                "Technical Designs",
                "Implementation Plans",
                "Testing & QA",
                "Engineering Decisions",
                "Releases",
                name="feature_file_type",
            ),
            nullable=True,
        ),
    )
    op.create_index("ix_node_file_type", "node", ["file_type"])

    op.execute(
        """
        UPDATE node AS file
        SET file_type = folder.label::feature_file_type
        FROM node AS folder
        WHERE file.parent_id = folder.id
          AND file.feature_id IS NOT NULL
          AND folder.label IN (
              'Product Requirements',
              'Technical Designs',
              'Implementation Plans',
              'Testing & QA',
              'Engineering Decisions',
              'Releases'
          )
        """
    )


def downgrade() -> None:
    op.drop_index("ix_node_file_type", table_name="node")
    op.drop_column("node", "file_type")
    op.execute("DROP TYPE IF EXISTS feature_file_type")
