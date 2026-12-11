"""create review_mapping_errors table

Revision ID: b8c9d0e1f2a3
Revises: f3a4b5c6d7e8
Create Date: 2026-12-10 18:30:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b8c9d0e1f2a3'
down_revision: Union[str, Sequence[str], None] = 'f3a4b5c6d7e8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'review_mapping_errors',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('review_id', sa.Uuid(), nullable=False),
        sa.Column('connected_repo_id', sa.Uuid(), nullable=False),
        sa.Column('framework', sa.String(length=128), server_default='', nullable=False),
        sa.Column('path', sa.String(length=2048), server_default='', nullable=False),
        sa.Column('error_type', sa.String(length=64), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('count', sa.Integer(), server_default='1', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['review_id'], ['pr_request_commits.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['connected_repo_id'], ['connected_repository.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('review_id', 'error_type', 'path', name='uq_review_mapping_error'),
    )
    op.create_index(op.f('ix_review_mapping_errors_id'), 'review_mapping_errors', ['id'], unique=False)
    op.create_index(
        op.f('ix_review_mapping_errors_review_id'),
        'review_mapping_errors',
        ['review_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_review_mapping_errors_connected_repo_id'),
        'review_mapping_errors',
        ['connected_repo_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_review_mapping_errors_error_type'),
        'review_mapping_errors',
        ['error_type'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_review_mapping_errors_error_type'), table_name='review_mapping_errors')
    op.drop_index(
        op.f('ix_review_mapping_errors_connected_repo_id'), table_name='review_mapping_errors'
    )
    op.drop_index(op.f('ix_review_mapping_errors_review_id'), table_name='review_mapping_errors')
    op.drop_index(op.f('ix_review_mapping_errors_id'), table_name='review_mapping_errors')
    op.drop_table('review_mapping_errors')