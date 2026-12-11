
"""Add persistent login throttling."""

from alembic import op
import sqlalchemy as sa


revision = "d19b7a4c6e20"
down_revision = "c4d8e2f1a690"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_throttles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "window_started_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("failure_count", sa.Integer(), nullable=False),
        sa.Column(
            "locked_until",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.CheckConstraint(
            "scope IN ('email_ip', 'ip')",
            name="ck_login_throttles_valid_scope",
        ),
        sa.CheckConstraint(
            "failure_count >= 0",
            name="ck_login_throttles_nonnegative_failures",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "scope",
            "key_hash",
            name="uq_login_throttles_scope_key",
        ),
    )

    op.create_index(
        "ix_login_throttles_window_started_at",
        "login_throttles",
        ["window_started_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_login_throttles_window_started_at",
        table_name="login_throttles",
    )
    op.drop_table("login_throttles")
