"""Add token version to users for JWT invalidation."""

from alembic import op
import sqlalchemy as sa


revision = "c4d8e2f1a690"
down_revision = "b7c91e2a4f63"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "token_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "token_version")