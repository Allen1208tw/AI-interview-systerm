from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import Base


class MatchScope(Base):
    __tablename__ = "match_scopes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    resume_version_id: Mapped[int] = mapped_column(ForeignKey("document_versions.id"))
    job_version_id: Mapped[int] = mapped_column(ForeignKey("document_versions.id"))
    selected_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("selected_jobs.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime())


class RepositorySnapshot(Base):
    __tablename__ = "repository_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    scope_id: Mapped[int] = mapped_column(ForeignKey("match_scopes.id"), index=True)
    repository: Mapped[str] = mapped_column(String(512))
    visibility: Mapped[str] = mapped_column(String(16))
    branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    commit_sha: Mapped[str] = mapped_column(String(128))
    selected_paths: Mapped[list[str]] = mapped_column(JSON())
    # Stored as an immutable trace id; no database FK keeps scope snapshots readable
    # after a user removes the live GitHub connection.
    github_connection_id: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime())


class JobPreflightSnapshot(Base):
    """Immutable, structured record of the job text and preflight decision."""

    __tablename__ = "job_preflight_snapshots"
    __table_args__ = (UniqueConstraint("scope_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    scope_id: Mapped[int] = mapped_column(ForeignKey("match_scopes.id"), index=True)
    selected_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("selected_jobs.id"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text())
    support_status: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    requirements: Mapped[list[dict[str, object]]] = mapped_column(JSON())
    critical_thresholds: Mapped[list[dict[str, object]]] = mapped_column(JSON())
    extractor_metadata: Mapped[dict[str, object]] = mapped_column(JSON())
    created_at: Mapped[datetime] = mapped_column(DateTime())


class MatchResult(Base):
    __tablename__ = "match_results"
    __table_args__ = (UniqueConstraint("scope_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    scope_id: Mapped[int] = mapped_column(ForeignKey("match_scopes.id"), index=True)
    version: Mapped[int] = mapped_column(Integer())
    total_score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    python_core_score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    required_technology_score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    practical_experience_score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    conclusion: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(Text())
    source_versions: Mapped[dict[str, object]] = mapped_column(JSON())
    github_disconnected: Mapped[bool] = mapped_column(default=False)
    partial_analysis: Mapped[bool] = mapped_column(Boolean(), default=False)
    excluded_repositories: Mapped[list[str]] = mapped_column(JSON(), default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime())


class CapabilityEvidence(Base):
    __tablename__ = "capability_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(ForeignKey("match_results.id"), index=True)
    capability: Mapped[str] = mapped_column(String(255))
    status: Mapped[int] = mapped_column(Integer())
    source_kind: Mapped[str] = mapped_column(String(32))
    source_reference: Mapped[str] = mapped_column(String(2048))
    summary: Mapped[str] = mapped_column(Text())


class CriticalRequirement(Base):
    __tablename__ = "critical_requirements"

    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(ForeignKey("match_results.id"), index=True)
    requirement: Mapped[str] = mapped_column(String(255))
    status: Mapped[int] = mapped_column(Integer())
    job_excerpt: Mapped[str] = mapped_column(Text())
    analysis_snapshot: Mapped[dict[str, object]] = mapped_column(JSON())


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    scope_id: Mapped[int] = mapped_column(ForeignKey("match_scopes.id"), index=True)
    status: Mapped[str] = mapped_column(String(32))
    stage: Mapped[str] = mapped_column(String(32))
    estimated_min_seconds: Mapped[int] = mapped_column(Integer())
    estimated_max_seconds: Mapped[int] = mapped_column(Integer())
    excluded_repositories: Mapped[list[str]] = mapped_column(JSON(), default=list)
    failed_repository: Mapped[str | None] = mapped_column(String(512), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text(), nullable=True)
    partial_analysis: Mapped[bool] = mapped_column(Boolean(), default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime())
    updated_at: Mapped[datetime] = mapped_column(DateTime())


class AdministratorSummaryAuditEvent(Base):
    __tablename__ = "administrator_summary_audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    result_id: Mapped[int | None] = mapped_column(ForeignKey("match_results.id"), nullable=True)
    requested_result_id: Mapped[int | None] = mapped_column(Integer(), nullable=True, index=True)
    outcome: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime())
