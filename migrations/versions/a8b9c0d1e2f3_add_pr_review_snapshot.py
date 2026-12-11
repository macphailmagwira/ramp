"""add snapshot columns to pr_review

Revision ID: a8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-12-05 19:40:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'a8b9c0d1e2f3'
down_revision: Union[str, Sequence[str], None] = 'f7a8b9c0d1e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'pr_review',
        sa.Column('pr_meta', postgresql.JSONB(), server_default='{}', nullable=False),
    )
    op.add_column(
        'pr_review',
        sa.Column('files', postgresql.JSONB(), server_default='[]', nullable=False),
    )
    op.add_column(
        'pr_review',
        sa.Column('comments', postgresql.JSONB(), server_default='[]', nullable=False),
    )
    op.add_column(
        'pr_review',
        sa.Column('commits', postgresql.JSONB(), server_default='[]', nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('pr_review', 'commits')
    op.drop_column('pr_review', 'comments')
    op.drop_column('pr_review', 'files')
    op.drop_column('pr_review', 'pr_meta')
