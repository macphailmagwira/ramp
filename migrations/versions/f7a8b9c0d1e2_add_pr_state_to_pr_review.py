"""add pr_state to pr_review

Revision ID: f7a8b9c0d1e2
Revises: e7f8a9b0c1d3
Create Date: 2026-12-05 19:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f7a8b9c0d1e2'
down_revision: Union[str, Sequence[str], None] = 'e7f8a9b0c1d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'pr_review',
        sa.Column('pr_state', sa.String(length=32), server_default='open', nullable=False),
    )
    op.create_index(op.f('ix_pr_review_pr_state'), 'pr_review', ['pr_state'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_pr_review_pr_state'), table_name='pr_review')
    op.drop_column('pr_review', 'pr_state')
