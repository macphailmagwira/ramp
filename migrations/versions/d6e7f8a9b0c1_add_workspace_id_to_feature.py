"""add workspace_id to feature

Revision ID: d6e7f8a9b0c1
Revises: c5d6e7f8a9b0
Create Date: 2026-12-03 09:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'd6e7f8a9b0c1'
down_revision: Union[str, Sequence[str], None] = 'c5d6e7f8a9b0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'feature',
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index('ix_feature_workspace_id', 'feature', ['workspace_id'], unique=False)
    op.execute(
        """
        UPDATE feature AS f
        SET workspace_id = sub.workspace_id
        FROM (
            SELECT DISTINCT ON (feature_id) feature_id, workspace_id
            FROM node
            WHERE feature_id IS NOT NULL
            ORDER BY feature_id, id
        ) AS sub
        WHERE f.id = sub.feature_id
        """
    )
    op.create_foreign_key(
        'fk_feature_workspace_id',
        'feature',
        'workspace',
        ['workspace_id'],
        ['id'],
        ondelete='CASCADE',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_feature_workspace_id', 'feature', type_='foreignkey')
    op.drop_index('ix_feature_workspace_id', table_name='feature')
    op.drop_column('feature', 'workspace_id')
