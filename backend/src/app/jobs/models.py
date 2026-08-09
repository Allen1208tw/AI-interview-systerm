from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import Base


class SelectedJob(Base):
    __tablename__ = "selected_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(300), default="")
    location: Mapped[str] = mapped_column(String(300), default="")
    experience: Mapped[str] = mapped_column(String(300), default="")
    salary: Mapped[str] = mapped_column(String(300), default="")
    summary: Mapped[str] = mapped_column(Text())
    url: Mapped[str] = mapped_column(String(2048))
    selected_at: Mapped[datetime] = mapped_column(DateTime())


class JobAnalysis(Base):
    __tablename__ = "job_analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    selected_job_id: Mapped[int] = mapped_column(ForeignKey("selected_jobs.id"))
    resume_version_id: Mapped[int] = mapped_column(ForeignKey("document_versions.id"))
    score: Mapped[int] = mapped_column()
    matched_terms: Mapped[str] = mapped_column(Text())
    missing_terms: Mapped[str] = mapped_column(Text())
    analyzed_at: Mapped[datetime] = mapped_column(DateTime())


class JobAnalysisRepositoryEvidence(Base):
    """The immutable GitHub inputs used by one initial job analysis."""

    __tablename__ = "job_analysis_repository_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("job_analyses.id"), index=True
    )
    repository: Mapped[str] = mapped_column(String(512))
    visibility: Mapped[str] = mapped_column(String(16))
    branch: Mapped[str] = mapped_column(String(255))
    commit_sha: Mapped[str] = mapped_column(String(255))
    paths: Mapped[str] = mapped_column(Text())


class JobSourceSnapshot(Base):
    """The public job text that was available when a member selected a job."""

    __tablename__ = "job_source_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    selected_job_id: Mapped[int] = mapped_column(
        ForeignKey("selected_jobs.id"), index=True
    )
    source: Mapped[str] = mapped_column(String(32))
    source_url: Mapped[str] = mapped_column(String(2048))
    content: Mapped[str] = mapped_column(Text())
    captured_at: Mapped[datetime] = mapped_column(DateTime())
