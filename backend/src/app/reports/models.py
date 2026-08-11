from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import Base


class UserReport(Base):
    """A report is a self-contained projection, never a live view of source data."""

    __tablename__ = "user_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    match_result_id: Mapped[int] = mapped_column(ForeignKey("match_results.id"), index=True)
    interview_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("interview_sessions.id"), nullable=True, index=True
    )
    rule_version: Mapped[str] = mapped_column(String(64), default="goal-10-v1")
    snapshot: Mapped[dict[str, object]] = mapped_column(JSON())
    created_at: Mapped[datetime] = mapped_column(DateTime())
