"""create pr_review table

Revision ID: b4c5d6e7f8a9
Revises: f2e3d4c5b6a7
Create Date: 2026-12-01 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'b4c5d6e7f8a9'
down_revision: Union[str, Sequence[str], None] = 'f2e3d4c5b6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'pr_review',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('connected_repo_id', sa.Uuid(), nullable=False),
        sa.Column('pr_number', sa.Integer(), nullable=False),
        sa.Column('head_sha', sa.String(length=40), nullable=False),
        sa.Column('delivery_id', sa.String(length=64), nullable=True),
        sa.Column('title', sa.String(length=512), nullable=True),
        sa.Column('author', sa.String(length=255), nullable=True),
        sa.Column('status', sa.String(length=32), server_default='queued', nullable=False),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('findings', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['connected_repo_id'], ['connected_repository.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('connected_repo_id', 'pr_number', 'head_sha', name='uq_pr_review_repo_pr_sha'),
    )
    op.create_index(op.f('ix_pr_review_id'), 'pr_review', ['id'], unique=False)
    op.create_index(op.f('ix_pr_review_connected_repo_id'), 'pr_review', ['connected_repo_id'], unique=False)
    op.create_index(op.f('ix_pr_review_status'), 'pr_review', ['status'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_pr_review_status'), table_name='pr_review')
    op.drop_index(op.f('ix_pr_review_connected_repo_id'), table_name='pr_review')
    op.drop_index(op.f('ix_pr_review_id'), table_name='pr_review')
    op.drop_table('pr_review')
