"""create github_app_installation table

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-12-01 19:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c5d6e7f8a9b0'
down_revision: Union[str, Sequence[str], None] = 'b4c5d6e7f8a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'github_app_installation',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('account_id', sa.Uuid(), nullable=False),
        sa.Column('installation_id', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['account.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('installation_id', name='uq_github_app_installation_id'),
    )
    op.create_index(op.f('ix_github_app_installation_id'), 'github_app_installation', ['id'], unique=False)
    op.create_index(op.f('ix_github_app_installation_account_id'), 'github_app_installation', ['account_id'], unique=False)
    op.create_index(op.f('ix_github_app_installation_installation_id'), 'github_app_installation', ['installation_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_github_app_installation_installation_id'), table_name='github_app_installation')
    op.drop_index(op.f('ix_github_app_installation_account_id'), table_name='github_app_installation')
    op.drop_index(op.f('ix_github_app_installation_id'), table_name='github_app_installation')
    op.drop_table('github_app_installation')
