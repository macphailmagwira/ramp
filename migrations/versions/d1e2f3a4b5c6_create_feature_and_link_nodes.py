"""Create feature table and link workspace file nodes to features.

Revision ID: d1e2f3a4b5c6
Revises: c1e2d3e4f5a6
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d1e2f3a4b5c6"
down_revision = "c1e2d3e4f5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feature",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
            primary_key=True,
        ),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_feature_id", "feature", ["id"])

    op.add_column(
        "node",
        sa.Column("feature_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_node_feature_id", "node", ["feature_id"])
    op.create_foreign_key(
        "node_feature_id_fkey",
        "node",
        "feature",
        ["feature_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("node_feature_id_fkey", "node", type_="foreignkey")
    op.drop_index("ix_node_feature_id", table_name="node")
    op.drop_column("node", "feature_id")
    op.drop_index("ix_feature_id", table_name="feature")
    op.drop_table("feature")
