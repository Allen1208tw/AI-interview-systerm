from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.service import AuthError, AuthService
from app.jobs.models import SelectedJob
from app.matches.engine import CapabilityAssessment, MatchInput, MatchScore, calculate_match
from app.matches.models import (
    AdministratorSummaryAuditEvent,
    AnalysisJob,
    CapabilityEvidence,
    CriticalRequirement,
    JobPreflightSnapshot,
    MatchResult,
    MatchScope,
    RepositorySnapshot,
)
from app.matches.preflight import (
    Extractor,
    PreflightDecision,
    PreflightInput,
    evaluate_job_preflight,
)


class MatchError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class RepositorySnapshotDraft:
    repository: str
    visibility: str
    branch: str | None
    commit: str
    paths: list[str]
    github_connection_id: int | None = None


@dataclass(frozen=True)
class MatchResultDraft:
    total_score: Decimal
    python_core_score: Decimal
    required_technology_score: Decimal
    practical_experience_score: Decimal
    conclusion: str
    summary: str


@dataclass(frozen=True)
class JobPreflightDraft:
    selected_job_id: int | None
    title: str
    content: str
    support_status: str
    reason: str | None
    requirements: list[dict[str, object]]
    critical_thresholds: list[dict[str, object]]
    extractor_metadata: dict[str, object]


@dataclass(frozen=True)
class AnalysisJobDraft:
    estimated_min_seconds: int
    estimated_max_seconds: int


@dataclass(frozen=True)
class AnalysisCompletion:
    match_input: MatchInput
    summary: str
    suggestions: tuple[str, ...] = ()


class MatchService:
    def __init__(
        self,
        auth: AuthService,
        now: Callable[[], datetime],
        preflight_extractor: Extractor | None = None,
    ) -> None:
        self.auth = auth
        self.now = now
        self.preflight_extractor = preflight_extractor

    def _user(self, token: str | None) -> User:
        try:
            return self.auth.authenticate(token)
        except AuthError as error:
            raise MatchError(error.status_code, error.detail) from error

    def create_scope(
        self,
        token: str | None,
        *,
        resume_version_id: int,
        job_version_id: int,
        repositories: list[RepositorySnapshotDraft],
    ) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            scope = MatchScope(
                user_id=user.id,
                resume_version_id=resume_version_id,
                job_version_id=job_version_id,
                created_at=self.now(),
            )
            db.add(scope)
            db.flush()
            for repository in repositories:
                db.add(
                    RepositorySnapshot(
                        scope_id=scope.id,
                        repository=repository.repository,
                        visibility=repository.visibility,
                        branch=repository.branch,
                        commit_sha=repository.commit,
                        selected_paths=repository.paths,
                        github_connection_id=repository.github_connection_id,
                        created_at=self.now(),
                    )
                )
            db.flush()
            return self._serialise_scope(scope, repositories)

    def get_scope(self, token: str | None, scope_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions() as db:
            scope = db.scalar(
                select(MatchScope).where(MatchScope.id == scope_id, MatchScope.user_id == user.id)
            )
            if scope is None:
                raise MatchError(404, "找不到分析範圍")
            snapshots = db.scalars(
                select(RepositorySnapshot).where(RepositorySnapshot.scope_id == scope.id)
            ).all()
            return self._serialise_scope(
                scope,
                [
                    RepositorySnapshotDraft(
                        item.repository,
                        item.visibility,
                        item.branch,
                        item.commit_sha,
                        item.selected_paths,
                        item.github_connection_id,
                    )
                    for item in snapshots
                ],
            )

    def save_result(
        self, token: str | None, scope_id: int, draft: MatchResultDraft
    ) -> dict[str, object]:
        """Retained only to reject the former client-controlled score endpoint."""
        del token, scope_id, draft
        raise MatchError(410, "Formal match scores are created by the analysis worker.")

    def estimate_analysis(self, token: str | None, scope_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions() as db:
            scope = self._owned_scope(db, user.id, scope_id)
            snapshots = db.scalars(
                select(RepositorySnapshot).where(RepositorySnapshot.scope_id == scope.id)
            ).all()
            file_count = sum(len(snapshot.selected_paths) for snapshot in snapshots)
            return {
                "min_seconds": 20 + len(snapshots) * 10 + file_count * 2,
                "max_seconds": (
                    40 + len(snapshots) * 20 + file_count * 4 + (file_count + 4) // 5 * 5
                ),
            }

    def queue_analysis(
        self, token: str | None, scope_id: int, draft: AnalysisJobDraft
    ) -> dict[str, object]:
        """Queue only an estimate the server calculated after supported preflight."""
        user = self._user(token)
        expected = self.estimate_analysis(token, scope_id)
        if (
            draft.estimated_min_seconds != expected["min_seconds"]
            or draft.estimated_max_seconds != expected["max_seconds"]
        ):
            raise MatchError(422, "The analysis estimate must be confirmed without modification.")
        with self.auth.sessions.begin() as db:
            scope = self._owned_scope(db, user.id, scope_id)
            preflight = db.scalar(
                select(JobPreflightSnapshot).where(JobPreflightSnapshot.scope_id == scope.id)
            )
            if preflight is None or preflight.support_status != "supported":
                raise MatchError(409, "A supported job preflight is required before analysis.")
            job = AnalysisJob(
                user_id=user.id,
                scope_id=scope.id,
                status="queued",
                stage="repository_reading",
                estimated_min_seconds=draft.estimated_min_seconds,
                estimated_max_seconds=draft.estimated_max_seconds,
                excluded_repositories=[],
                partial_analysis=False,
                created_at=self.now(),
                updated_at=self.now(),
            )
            db.add(job)
            db.flush()
            return self._serialise_job(job)

    def get_analysis_job(self, token: str | None, job_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions() as db:
            return self._serialise_job(self._owned_job(db, user.id, job_id))

    def cancel_analysis(self, token: str | None, job_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            job = self._owned_job(db, user.id, job_id)
            if job.status in {"completed", "cancelled"}:
                raise MatchError(409, "This analysis can no longer be cancelled.")
            job.status = "cancelled"
            job.stage = "cancelled"
            job.failed_repository = None
            job.failure_code = None
            job.failure_message = None
            job.updated_at = self.now()
            return self._serialise_job(job)

    def retry_repository(self, token: str | None, job_id: int) -> dict[str, object]:
        return self._resume_repository(token, job_id, ignore=False)

    def ignore_repository(self, token: str | None, job_id: int) -> dict[str, object]:
        return self._resume_repository(token, job_id, ignore=True)

    def pause_for_repository_failure(
        self, job_id: int, repository: str, code: str, message: str
    ) -> dict[str, object]:
        """Worker-only transition; it never creates a partial formal result."""
        with self.auth.sessions.begin() as db:
            job = db.get(AnalysisJob, job_id)
            if job is None or job.status == "cancelled":
                raise MatchError(404, "Analysis job was not found.")
            job.status = "paused"
            job.stage = "repository_reading"
            job.failed_repository = repository
            job.failure_code = code
            job.failure_message = message
            job.updated_at = self.now()
            return self._serialise_job(job)

    def advance_analysis_stage(self, job_id: int, stage: str) -> dict[str, object]:
        """Worker-only progress transition across the four user-visible stages."""
        stages = (
            "repository_reading",
            "evidence_extraction",
            "job_analysis",
            "result_generation",
        )
        if stage not in stages:
            raise MatchError(422, "Unknown analysis stage.")
        with self.auth.sessions.begin() as db:
            job = db.get(AnalysisJob, job_id)
            if job is None or job.status == "cancelled":
                raise MatchError(404, "Analysis job was not found.")
            if job.status not in {"queued", "running"}:
                raise MatchError(409, "Analysis job cannot advance stages.")
            if stages.index(stage) < stages.index(job.stage):
                raise MatchError(409, "Analysis stages cannot move backwards.")
            job.status = "running"
            job.stage = stage
            job.updated_at = self.now()
            return self._serialise_job(job)

    def complete_analysis(self, job_id: int, completion: AnalysisCompletion) -> dict[str, object]:
        """Worker-only terminal transition using Ticket 002 arithmetic, never client scores."""
        score = calculate_match(completion.match_input)
        with self.auth.sessions.begin() as db:
            job = db.get(AnalysisJob, job_id)
            if job is None or job.status == "cancelled":
                raise MatchError(404, "Analysis job was not found.")
            if job.status not in {"queued", "running"}:
                raise MatchError(409, "Analysis job is not ready to complete.")
            scope = db.get(MatchScope, job.scope_id)
            if scope is None:
                raise MatchError(404, "Match scope was not found.")
            result = self._persist_result(db, job, scope, score, completion)
            job.status = "completed"
            job.stage = "result_generation"
            job.updated_at = self.now()
            return {"job": self._serialise_job(job), "result": self._serialise_result(result)}

    def save_preflight(
        self, token: str | None, scope_id: int, draft: JobPreflightDraft
    ) -> dict[str, object]:
        """Store the preflight once so later work uses an immutable job decision."""
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            scope = db.scalar(
                select(MatchScope).where(MatchScope.id == scope_id, MatchScope.user_id == user.id)
            )
            if scope is None:
                raise MatchError(404, "找不到分析範圍")
            if db.scalar(
                select(JobPreflightSnapshot).where(JobPreflightSnapshot.scope_id == scope_id)
            ) is not None:
                raise MatchError(409, "職缺預檢快照不可修改")
            snapshot = JobPreflightSnapshot(
                scope_id=scope_id,
                selected_job_id=draft.selected_job_id,
                title=draft.title,
                content=draft.content,
                support_status=draft.support_status,
                reason=draft.reason,
                requirements=draft.requirements,
                critical_thresholds=draft.critical_thresholds,
                extractor_metadata=draft.extractor_metadata,
                created_at=self.now(),
            )
            db.add(snapshot)
            db.flush()
            return self._serialise_preflight(snapshot)

    def preflight_selected_job(
        self, token: str | None, scope_id: int, selected_job_id: int
    ) -> dict[str, object]:
        """Preflight a user-owned selected job before repository selection begins."""
        user = self._user(token)
        if self.preflight_extractor is None:
            raise MatchError(503, "Job requirement extraction is not configured.")
        with self.auth.sessions() as db:
            job = db.scalar(
                select(SelectedJob).where(
                    SelectedJob.id == selected_job_id, SelectedJob.user_id == user.id
                )
            )
            scope = db.scalar(
                select(MatchScope).where(MatchScope.id == scope_id, MatchScope.user_id == user.id)
            )
            if scope is None or job is None:
                raise MatchError(404, "Match scope or selected job was not found.")
            decision = evaluate_job_preflight(
                PreflightInput(title=job.title, content=job.summary), self.preflight_extractor
            )
        return self.save_preflight(
            token,
            scope_id,
            _draft_from_preflight(selected_job_id, job.title, job.summary, decision),
        )

    def list_results(self, token: str | None) -> list[dict[str, object]]:
        user = self._user(token)
        with self.auth.sessions() as db:
            results = db.scalars(
                select(MatchResult)
                .where(MatchResult.user_id == user.id)
                .order_by(MatchResult.created_at.desc(), MatchResult.id.desc())
            ).all()
            return [self._serialise_result(result) for result in results]

    def get_result(self, token: str | None, result_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions() as db:
            result = db.scalar(
                select(MatchResult).where(
                    MatchResult.id == result_id, MatchResult.user_id == user.id
                )
            )
            if result is None:
                raise MatchError(404, "找不到匹配結果")
            evidence = db.scalars(
                select(CapabilityEvidence).where(CapabilityEvidence.result_id == result.id)
            ).all()
            requirements = db.scalars(
                select(CriticalRequirement).where(CriticalRequirement.result_id == result.id)
            ).all()
            return {
                **self._serialise_result(result),
                "suggestions": result.source_versions.get("suggestions", []),
                "evidence": [
                    {
                        "capability": item.capability,
                        "status": item.status,
                        "source_kind": item.source_kind,
                        "source_reference": item.source_reference,
                        "summary": item.summary,
                    }
                    for item in evidence
                ],
                "critical_requirements": [
                    {
                        "requirement": item.requirement,
                        "status": item.status,
                        "job_excerpt": item.job_excerpt,
                        "analysis_snapshot": item.analysis_snapshot,
                    }
                    for item in requirements
                ],
            }

    def get_administrator_summary(
        self, token: str | None, result_id: int
    ) -> dict[str, object]:
        """Return only the support-safe result projection and always audit the attempt."""
        actor = self._audit_actor(token)
        error: MatchError | None = None
        summary: dict[str, object] | None = None
        with self.auth.sessions.begin() as db:
            if actor is None:
                self._record_administrator_summary_audit(
                    db, None, None, result_id, "denied", "authentication_required"
                )
                error = MatchError(401, "Authentication is required.")
            elif actor.role != "owner":
                self._record_administrator_summary_audit(
                    db, actor.id, None, result_id, "denied", "administrator_required"
                )
                error = MatchError(403, "Administrator access is required.")
            else:
                result = db.get(MatchResult, result_id)
                if result is None:
                    self._record_administrator_summary_audit(
                        db, actor.id, None, result_id, "denied", "result_not_found"
                    )
                    error = MatchError(404, "Match result was not found.")
                else:
                    self._record_administrator_summary_audit(
                        db, actor.id, result.id, result_id, "granted", "summary_viewed"
                    )
                    summary = self._serialise_administrator_summary(result)
        if error is not None:
            raise error
        if summary is None:
            raise RuntimeError("Administrator summary audit did not produce a result.")
        return summary

    def list_administrator_summary_audits(self, token: str | None) -> list[dict[str, object]]:
        actor = self._audit_actor(token)
        if actor is None:
            raise MatchError(401, "Authentication is required.")
        if actor.role != "owner":
            raise MatchError(403, "Administrator access is required.")
        with self.auth.sessions() as db:
            events = db.scalars(
                select(AdministratorSummaryAuditEvent).order_by(
                    AdministratorSummaryAuditEvent.id.desc()
                )
            ).all()
            return [self._serialise_administrator_summary_audit(event) for event in events]

    def get_preflight(self, token: str | None, scope_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions() as db:
            snapshot = db.scalar(
                select(JobPreflightSnapshot)
                .join(MatchScope, MatchScope.id == JobPreflightSnapshot.scope_id)
                .where(JobPreflightSnapshot.scope_id == scope_id, MatchScope.user_id == user.id)
            )
            if snapshot is None:
                raise MatchError(404, "找不到職缺預檢快照")
            return self._serialise_preflight(snapshot)

    def _resume_repository(
        self, token: str | None, job_id: int, *, ignore: bool
    ) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            job = self._owned_job(db, user.id, job_id)
            if job.status != "paused" or job.failed_repository is None:
                raise MatchError(409, "No repository failure is awaiting a decision.")
            if ignore:
                job.excluded_repositories = [*job.excluded_repositories, job.failed_repository]
                job.partial_analysis = True
            job.status = "queued"
            job.stage = "repository_reading"
            job.failed_repository = None
            job.failure_code = None
            job.failure_message = None
            job.updated_at = self.now()
            return self._serialise_job(job)

    @staticmethod
    def _owned_scope(db: Session, user_id: int, scope_id: int) -> MatchScope:
        scope = db.scalar(
            select(MatchScope).where(MatchScope.id == scope_id, MatchScope.user_id == user_id)
        )
        if scope is None:
            raise MatchError(404, "Match scope was not found.")
        return scope

    @staticmethod
    def _owned_job(db: Session, user_id: int, job_id: int) -> AnalysisJob:
        job = db.scalar(
            select(AnalysisJob).where(AnalysisJob.id == job_id, AnalysisJob.user_id == user_id)
        )
        if job is None:
            raise MatchError(404, "Analysis job was not found.")
        return job

    def _persist_result(
        self,
        db: Session,
        job: AnalysisJob,
        scope: MatchScope,
        score: MatchScore,
        completion: AnalysisCompletion,
    ) -> MatchResult:
        latest = db.scalar(
            select(func.max(MatchResult.version)).where(MatchResult.scope_id == scope.id)
        ) or 0
        result = MatchResult(
            user_id=job.user_id,
            scope_id=scope.id,
            version=latest + 1,
            total_score=score.total_score,
            python_core_score=score.python_core_score,
            required_technology_score=score.required_technology_score,
            practical_experience_score=score.practical_experience_score,
            conclusion=score.conclusion,
            summary=completion.summary,
            source_versions={
                "resume_version_id": scope.resume_version_id,
                "job_version_id": scope.job_version_id,
                "suggestions": list(completion.suggestions[:3]),
            },
            partial_analysis=job.partial_analysis,
            excluded_repositories=job.excluded_repositories,
            created_at=self.now(),
        )
        db.add(result)
        db.flush()
        for assessment in _all_assessments(completion.match_input):
            for evidence in assessment.evidence:
                db.add(
                    CapabilityEvidence(
                        result_id=result.id,
                        capability=assessment.capability,
                        status=int(assessment.status),
                        source_kind=evidence.source_kind,
                        source_reference=evidence.source_reference,
                        summary=evidence.summary,
                    )
                )
            if assessment.is_critical:
                db.add(
                    CriticalRequirement(
                        result_id=result.id,
                        requirement=assessment.capability,
                        status=int(assessment.status),
                        job_excerpt="",
                        analysis_snapshot={"status": int(assessment.status)},
                    )
                )
        stale = db.scalars(
            select(MatchResult)
            .where(MatchResult.scope_id == scope.id)
            .order_by(MatchResult.version.desc())
            .offset(2)
        ).all()
        for item in stale:
            db.delete(item)
        return result

    def _audit_actor(self, token: str | None) -> User | None:
        try:
            return self.auth.authenticate(token)
        except AuthError:
            return None

    def _record_administrator_summary_audit(
        self,
        db: Session,
        actor_id: int | None,
        result_id: int | None,
        requested_result_id: int,
        outcome: str,
        reason: str,
    ) -> None:
        db.add(
            AdministratorSummaryAuditEvent(
                actor_id=actor_id,
                result_id=result_id,
                requested_result_id=requested_result_id,
                outcome=outcome,
                reason=reason,
                created_at=self.now(),
            )
        )

    @staticmethod
    def _serialise_scope(
        scope: MatchScope, repositories: list[RepositorySnapshotDraft]
    ) -> dict[str, object]:
        return {
            "id": scope.id,
            "resume_version_id": scope.resume_version_id,
            "job_version_id": scope.job_version_id,
            "repositories": [
                {
                    "repository": item.repository,
                    "visibility": item.visibility,
                    "branch": item.branch,
                    "commit": item.commit,
                    "paths": item.paths,
                }
                for item in repositories
            ],
            "created_at": scope.created_at.isoformat(),
        }

    @staticmethod
    def _serialise_result(result: MatchResult) -> dict[str, object]:
        return {
            "id": result.id,
            "scope_id": result.scope_id,
            "version": result.version,
            "total_score": _decimal_string(result.total_score),
            "python_core_score": _decimal_string(result.python_core_score),
            "required_technology_score": _decimal_string(result.required_technology_score),
            "practical_experience_score": _decimal_string(result.practical_experience_score),
            "conclusion": result.conclusion,
            "summary": result.summary,
            "github_disconnected": result.github_disconnected,
            "partial_analysis": result.partial_analysis,
            "excluded_repositories": result.excluded_repositories,
            "created_at": result.created_at.isoformat(),
        }

    @staticmethod
    def _serialise_administrator_summary(result: MatchResult) -> dict[str, object]:
        """A deliberately narrow DTO: never add evidence or repository-derived fields here."""
        return {
            "id": result.id,
            "user_id": result.user_id,
            "version": result.version,
            "total_score": _decimal_string(result.total_score),
            "python_core_score": _decimal_string(result.python_core_score),
            "required_technology_score": _decimal_string(result.required_technology_score),
            "practical_experience_score": _decimal_string(result.practical_experience_score),
            "conclusion": result.conclusion,
            "summary": result.summary,
            "github_disconnected": result.github_disconnected,
            "partial_analysis": result.partial_analysis,
            "excluded_repository_count": len(result.excluded_repositories),
            "created_at": result.created_at.isoformat(),
        }

    @staticmethod
    def _serialise_administrator_summary_audit(
        event: AdministratorSummaryAuditEvent,
    ) -> dict[str, object]:
        return {
            "id": event.id,
            "actor_id": event.actor_id,
            "result_id": event.result_id,
            "requested_result_id": event.requested_result_id,
            "outcome": event.outcome,
            "reason": event.reason,
            "created_at": event.created_at.isoformat(),
        }

    @staticmethod
    def _serialise_job(job: AnalysisJob) -> dict[str, object]:
        return {
            "id": job.id,
            "scope_id": job.scope_id,
            "status": job.status,
            "stage": job.stage,
            "estimated_min_seconds": job.estimated_min_seconds,
            "estimated_max_seconds": job.estimated_max_seconds,
            "partial_analysis": job.partial_analysis,
            "excluded_repositories": job.excluded_repositories,
            "failed_repository": job.failed_repository,
            "failure_code": job.failure_code,
            "failure_message": job.failure_message,
            "created_at": job.created_at.isoformat(),
            "updated_at": job.updated_at.isoformat(),
        }

    @staticmethod
    def _serialise_preflight(snapshot: JobPreflightSnapshot) -> dict[str, object]:
        return {
            "id": snapshot.id,
            "scope_id": snapshot.scope_id,
            "selected_job_id": snapshot.selected_job_id,
            "title": snapshot.title,
            "content": snapshot.content,
            "support_status": snapshot.support_status,
            "reason": snapshot.reason,
            "requirements": snapshot.requirements,
            "critical_thresholds": snapshot.critical_thresholds,
            "extractor_metadata": snapshot.extractor_metadata,
            "created_at": snapshot.created_at.isoformat(),
        }


def _draft_from_preflight(
    selected_job_id: int, title: str, content: str, decision: PreflightDecision
) -> JobPreflightDraft:
    return JobPreflightDraft(
        selected_job_id=selected_job_id,
        title=title,
        content=content,
        support_status=decision.support_status,
        reason=decision.reason,
        requirements=decision.requirements,
        critical_thresholds=decision.critical_thresholds,
        extractor_metadata=decision.extractor_metadata,
    )


def _all_assessments(match_input: MatchInput) -> tuple[CapabilityAssessment, ...]:
    return (
        match_input.language_fundamentals,
        match_input.data_processing,
        match_input.execution_model,
        match_input.ecosystem_basics,
        *match_input.required_technologies,
        match_input.practical_experience,
        match_input.verifiable_outcomes,
    )


def _decimal_string(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'))}"
