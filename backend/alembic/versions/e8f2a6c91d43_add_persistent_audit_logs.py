
"""Add persistent business audit logs."""

from alembic import op
import sqlalchemy as sa


revision = "e8f2a6c91d43"
down_revision = "d19b7a4c6e20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_role", sa.String(length=20), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=50), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(action) > 0",
            name="ck_audit_logs_nonempty_action",
        ),
        sa.CheckConstraint(
            "length(resource_type) > 0",
            name="ck_audit_logs_nonempty_resource_type",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_audit_logs_created_at",
        "audit_logs",
        ["created_at"],
    )
    op.create_index(
        "ix_audit_logs_actor_created",
        "audit_logs",
        ["actor_user_id", "created_at"],
    )
    op.create_index(
        "ix_audit_logs_resource",
        "audit_logs",
        ["resource_type", "resource_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_audit_logs_resource",
        table_name="audit_logs",
    )
    op.drop_index(
        "ix_audit_logs_actor_created",
        table_name="audit_logs",
    )
    op.drop_index(
        "ix_audit_logs_created_at",
        table_name="audit_logs",
    )
    op.drop_table("audit_logs")
