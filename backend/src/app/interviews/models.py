from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import Base


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    selected_job_id: Mapped[int] = mapped_column(ForeignKey("selected_jobs.id"))
    resume_version_id: Mapped[int] = mapped_column(ForeignKey("document_versions.id"))
    status: Mapped[str] = mapped_column(String(32))
    duration_minutes: Mapped[int] = mapped_column(Integer())
    remaining_seconds: Mapped[int] = mapped_column(Integer())
    source_snapshot: Mapped[dict[str, object]] = mapped_column(JSON())
    capabilities: Mapped[list[str]] = mapped_column(JSON())
    current_capability_index: Mapped[int] = mapped_column(Integer(), default=0)
    current_question: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime())
    expires_at: Mapped[datetime] = mapped_column(DateTime())
    updated_at: Mapped[datetime] = mapped_column(DateTime())


class InterviewEvidenceCard(Base):
    __tablename__ = "interview_evidence_cards"
    __table_args__ = (UniqueConstraint("session_id", "sequence"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("interview_sessions.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer())
    capability: Mapped[str] = mapped_column(String(255))
    question: Mapped[str] = mapped_column(Text())
    answer_excerpt: Mapped[str] = mapped_column(Text())
    score: Mapped[int] = mapped_column(Integer())
    rationale: Mapped[str] = mapped_column(Text())
    confidence: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime())
