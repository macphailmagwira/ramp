"""replace pr_review with pr and pr_review_commit

Revision ID: c9d0e1f2a3b4
Revises: a8b9c0d1e2f3
Create Date: 2026-12-05 20:20:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'c9d0e1f2a3b4'
down_revision: Union[str, Sequence[str], None] = 'a8b9c0d1e2f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'pr',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('connected_repo_id', sa.Uuid(), nullable=False),
        sa.Column('pr_number', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=512), nullable=True),
        sa.Column('author', sa.String(length=255), nullable=True),
        sa.Column('pr_state', sa.String(length=32), server_default='open', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['connected_repo_id'], ['connected_repository.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('connected_repo_id', 'pr_number', name='uq_pr_repo_number'),
    )
    op.create_index(op.f('ix_pr_id'), 'pr', ['id'], unique=False)
    op.create_index(op.f('ix_pr_connected_repo_id'), 'pr', ['connected_repo_id'], unique=False)
    op.create_index(op.f('ix_pr_pr_state'), 'pr', ['pr_state'], unique=False)

    op.create_table(
        'pr_review_commit',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('pr_id', sa.Uuid(), nullable=False),
        sa.Column('head_sha', sa.String(length=40), nullable=False),
        sa.Column('delivery_id', sa.String(length=64), nullable=True),
        sa.Column('status', sa.String(length=32), server_default='queued', nullable=False),
        sa.Column('commit_sequence', sa.Integer(), server_default='1', nullable=False),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('findings', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('pr_meta', postgresql.JSONB(), server_default='{}', nullable=False),
        sa.Column('files', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('comments', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('commits', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['pr_id'], ['pr.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('pr_id', 'head_sha', name='uq_pr_commit_sha'),
    )
    op.create_index(op.f('ix_pr_review_commit_id'), 'pr_review_commit', ['id'], unique=False)
    op.create_index(op.f('ix_pr_review_commit_pr_id'), 'pr_review_commit', ['pr_id'], unique=False)
    op.create_index(op.f('ix_pr_review_commit_status'), 'pr_review_commit', ['status'], unique=False)

    op.execute("""
        INSERT INTO pr (id, connected_repo_id, pr_number, title, author, pr_state, created_at, updated_at)
        SELECT gen_random_uuid(), t.connected_repo_id, t.pr_number, t.title, t.author,
               t.pr_state, t.first_created, t.last_updated
        FROM (
            SELECT DISTINCT ON (connected_repo_id, pr_number)
                connected_repo_id, pr_number, title, author, pr_state,
                MIN(created_at) OVER (PARTITION BY connected_repo_id, pr_number) AS first_created,
                MAX(updated_at) OVER (PARTITION BY connected_repo_id, pr_number) AS last_updated
            FROM pr_review
            ORDER BY connected_repo_id, pr_number, created_at DESC, id DESC
        ) AS t
    """)

    op.execute("""
        INSERT INTO pr_review_commit (
            id, pr_id, head_sha, delivery_id, status, commit_sequence,
            summary, findings, pr_meta, files, comments, commits, created_at, updated_at
        )
        SELECT gen_random_uuid(), p.id, r.head_sha, r.delivery_id, r.status,
               ROW_NUMBER() OVER (PARTITION BY p.id ORDER BY r.created_at ASC, r.id ASC),
               r.summary, r.findings, r.pr_meta, r.files, r.comments, r.commits,
               r.created_at, r.updated_at
        FROM pr_review r
        JOIN pr p ON p.connected_repo_id = r.connected_repo_id AND p.pr_number = r.pr_number
    """)

    op.add_column('pr', sa.Column('latest_review_id', sa.Uuid(), nullable=True))
    op.execute("""
        UPDATE pr p
        SET latest_review_id = c.id
        FROM (
            SELECT DISTINCT ON (pr_id) id, pr_id
            FROM pr_review_commit
            ORDER BY pr_id, commit_sequence DESC
        ) c
        WHERE c.pr_id = p.id
    """)
    op.create_foreign_key(
        'fk_pr_latest_review_id', 'pr', 'pr_review_commit',
        ['latest_review_id'], ['id'], ondelete='SET NULL',
    )

    op.drop_table('pr_review')


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE pr DROP CONSTRAINT IF EXISTS fk_pr_latest_review_id")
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
        sa.Column('pr_state', sa.String(length=32), server_default='open', nullable=False),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('findings', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('pr_meta', postgresql.JSONB(), server_default='{}', nullable=False),
        sa.Column('files', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('comments', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('commits', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['connected_repo_id'], ['connected_repository.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('connected_repo_id', 'pr_number', 'head_sha', name='uq_pr_review_repo_pr_sha'),
    )
    op.create_index(op.f('ix_pr_review_id'), 'pr_review', ['id'], unique=False)
    op.create_index(op.f('ix_pr_review_connected_repo_id'), 'pr_review', ['connected_repo_id'], unique=False)
    op.create_index(op.f('ix_pr_review_status'), 'pr_review', ['status'], unique=False)
    op.create_index(op.f('ix_pr_review_pr_state'), 'pr_review', ['pr_state'], unique=False)
    op.execute("""
        INSERT INTO pr_review (
            id, connected_repo_id, pr_number, head_sha, delivery_id, title, author,
            status, pr_state, summary, findings, pr_meta, files, comments, commits,
            created_at, updated_at
        )
        SELECT c.id, p.connected_repo_id, p.pr_number, c.head_sha, c.delivery_id,
               p.title, p.author, c.status, p.pr_state, c.summary, c.findings,
               c.pr_meta, c.files, c.comments, c.commits, c.created_at, c.updated_at
        FROM pr_review_commit c
        JOIN pr p ON p.id = c.pr_id
    """)
    op.drop_table('pr_review_commit')
    op.drop_table('pr')
