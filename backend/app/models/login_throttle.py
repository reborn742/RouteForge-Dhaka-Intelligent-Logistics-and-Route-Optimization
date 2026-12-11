
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LoginThrottle(Base):
    __tablename__ = "login_throttles"

    __table_args__ = (
        UniqueConstraint(
            "scope",
            "key_hash",
            name="uq_login_throttles_scope_key",
        ),
        CheckConstraint(
            "scope IN ('email_ip', 'ip')",
            name="ck_login_throttles_valid_scope",
        ),
        CheckConstraint(
            "failure_count >= 0",
            name="ck_login_throttles_nonnegative_failures",
        ),
        Index(
            "ix_login_throttles_window_started_at",
            "window_started_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    scope: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    key_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    window_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    failure_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
