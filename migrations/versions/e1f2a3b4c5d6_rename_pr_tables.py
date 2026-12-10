"""rename pr tables

Revision ID: e1f2a3b4c5d6
Revises: c9d0e1f2a3b4
Create Date: 2026-12-05 20:35:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e1f2a3b4c5d6'
down_revision: Union[str, Sequence[str], None] = 'c9d0e1f2a3b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.rename_table('pr', 'pr_requests')
    op.rename_table('pr_review_commit', 'pr_request_commits')


def downgrade() -> None:
    """Downgrade schema."""
    op.rename_table('pr_request_commits', 'pr_review_commit')
    op.rename_table('pr_requests', 'pr')
