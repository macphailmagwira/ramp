"""restore six feature file types

Revision ID: e7f8a9b0c1d3
Revises: d6e7f8a9b0c1
Create Date: 2026-12-03 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e7f8a9b0c1d3'
down_revision: Union[str, Sequence[str], None] = 'd6e7f8a9b0c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_LABELS_SQL = "'Product Requirements', 'Technical Designs', 'Implementation Plans', 'Testing & QA', 'Engineering Decisions', 'Releases'"
OLD_LABELS_SQL = "'Requirements', 'Design & Decisions', 'Testing'"


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(f"CREATE TYPE feature_file_type_new AS ENUM ({NEW_LABELS_SQL})")
    op.execute(
        """
        ALTER TABLE node
        ALTER COLUMN file_type TYPE feature_file_type_new
        USING (
            CASE file_type::text
                WHEN 'Requirements' THEN 'Product Requirements'
                WHEN 'Design & Decisions' THEN 'Technical Designs'
                WHEN 'Testing' THEN 'Testing & QA'
                ELSE file_type::text
            END
        )::feature_file_type_new
        """
    )
    op.execute("DROP TYPE feature_file_type")
    op.execute("ALTER TYPE feature_file_type_new RENAME TO feature_file_type")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(f"CREATE TYPE feature_file_type_old AS ENUM ({OLD_LABELS_SQL})")
    op.execute(
        """
        ALTER TABLE node
        ALTER COLUMN file_type TYPE feature_file_type_old
        USING (
            CASE file_type::text
                WHEN 'Product Requirements' THEN 'Requirements'
                WHEN 'Technical Designs' THEN 'Design & Decisions'
                WHEN 'Implementation Plans' THEN 'Design & Decisions'
                WHEN 'Testing & QA' THEN 'Testing'
                WHEN 'Engineering Decisions' THEN 'Design & Decisions'
                WHEN 'Releases' THEN 'Design & Decisions'
                ELSE NULL
            END
        )::feature_file_type_old
        """
    )
    op.execute("DROP TYPE feature_file_type")
    op.execute("ALTER TYPE feature_file_type_old RENAME TO feature_file_type")
