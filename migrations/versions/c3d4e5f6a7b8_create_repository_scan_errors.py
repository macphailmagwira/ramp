"""create repository_scan_errors table

Revision ID: c3d4e5f6a7b8
Revises: b8c9d0e1f2a3
Create Date: 2026-12-10 19:50:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, Sequence[str], None] = 'b8c9d0e1f2a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'repository_scan_errors',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('connected_repo_id', sa.Uuid(), nullable=False),
        sa.Column('error_type', sa.String(length=64), nullable=False),
        sa.Column('framework', sa.String(length=128), server_default='', nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('detail', postgresql.JSONB(), server_default='{}', nullable=False),
        sa.Column('count', sa.Integer(), server_default='1', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(
            ['connected_repo_id'], ['connected_repository.id'], ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'connected_repo_id', 'error_type', 'framework', name='uq_repository_scan_error'
        ),
    )
    op.create_index(op.f('ix_repository_scan_errors_id'), 'repository_scan_errors', ['id'], unique=False)
    op.create_index(
        op.f('ix_repository_scan_errors_connected_repo_id'),
        'repository_scan_errors',
        ['connected_repo_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_repository_scan_errors_error_type'),
        'repository_scan_errors',
        ['error_type'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        op.f('ix_repository_scan_errors_error_type'), table_name='repository_scan_errors'
    )
    op.drop_index(
        op.f('ix_repository_scan_errors_connected_repo_id'),
        table_name='repository_scan_errors',
    )
    op.drop_index(op.f('ix_repository_scan_errors_id'), table_name='repository_scan_errors')
    op.drop_table('repository_scan_errors')