from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.config.database import Base


class LoginAttemptDB(Base):
    """Contadores persistentes de intentos de autenticación."""

    __tablename__ = "login_attempts"

    key: Mapped[str] = mapped_column(
        String(80),
        primary_key=True,
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    window_started_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
    )

    blocked_until: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        index=True,
    )
    reservation_id: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )