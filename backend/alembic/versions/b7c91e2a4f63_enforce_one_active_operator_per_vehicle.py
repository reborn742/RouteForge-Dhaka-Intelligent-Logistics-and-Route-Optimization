
"""Enforce one active operator per vehicle.

Revision ID: b7c91e2a4f63
Revises: 964a2ed4aed3
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "b7c91e2a4f63"
down_revision: Union[str, Sequence[str], None] = "964a2ed4aed3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Offline mode generates SQL without executing database queries.
    # Check existing data only when connected to the actual database.
    if not op.get_context().as_sql:
        connection = op.get_bind()

        duplicates = connection.execute(
            sa.text(
                """
                SELECT vehicle_id, COUNT(*) AS assignment_count
                FROM operator_vehicle_assignments
                WHERE revoked_at IS NULL
                GROUP BY vehicle_id
                HAVING COUNT(*) > 1
                """
            )
        ).all()

        if duplicates:
            raise RuntimeError(
                "Cannot enforce one active operator per vehicle. "
                f"Duplicate active assignments found: {duplicates}"
            )

    op.create_index(
        "uq_operator_vehicle_active_vehicle",
        "operator_vehicle_assignments",
        ["vehicle_id"],
        unique=True,
        sqlite_where=sa.text("revoked_at IS NULL"),
        postgresql_where=sa.text("revoked_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_operator_vehicle_active_vehicle",
        table_name="operator_vehicle_assignments",
    )
