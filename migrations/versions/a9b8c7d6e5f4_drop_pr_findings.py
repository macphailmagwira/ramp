"""drop findings from pr_request_commits

Revision ID: a9b8c7d6e5f4
Revises: c3d4e5f6a7b8
Create Date: 2026-12-12 19:20:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'a9b8c7d6e5f4'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column('pr_request_commits', 'findings')


def downgrade() -> None:
    op.add_column(
        'pr_request_commits',
        sa.Column('findings', postgresql.JSONB(), server_default='[]', nullable=False),
    )
