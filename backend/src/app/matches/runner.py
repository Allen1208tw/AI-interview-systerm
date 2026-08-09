"""Database-backed analysis runner with atomic claiming and safe repository reads."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult

from app.auth.service import AuthService
from app.documents.models import DocumentVersion
from app.github.client import GitHubAppClient
from app.github.models import GitHubAppInstallation, GitHubRepositoryConnection
from app.matches.engine import CapabilityAssessment, EvidenceSource, EvidenceStatus, MatchInput
from app.matches.evidence import RepositorySnapshotReader, RepositorySourceEvidence
from app.matches.models import AnalysisJob, JobPreflightSnapshot, MatchScope, RepositorySnapshot
from app.matches.service import AnalysisCompletion, MatchError, MatchService


@dataclass(frozen=True)
class CapabilityAssessmentContext:
    """The minimum, immutable input an assessment adapter needs to create a result."""

    job_id: int
    scope_id: int
    resume_version_id: int
    job_version_id: int
    job_title: str
    job_content: str
    requirements: tuple[dict[str, object], ...]
    critical_thresholds: tuple[dict[str, object], ...]
    repositories: tuple[RepositorySourceEvidence, ...]


class CapabilityAssessmentAdapter(Protocol):
    """AI/local assessment boundary; adapters return structured evidence, never scores."""

    def assess(self, context: CapabilityAssessmentContext) -> AnalysisCompletion: ...


class DeterministicCapabilityAssessmentAdapter:
    """Turn traceable resume/repository text into the fixed scoring input."""

    def __init__(self, auth: AuthService) -> None:
        self.auth = auth

    def assess(self, context: CapabilityAssessmentContext) -> AnalysisCompletion:
        with self.auth.sessions() as db:
            resume = db.get(DocumentVersion, context.resume_version_id)
            resume_text = resume.parsed_text if resume is not None else ""
        sources = [("resume", f"resume-version:{context.resume_version_id}", resume_text)]
        sources.extend(
            (
                "repository",
                f"{item.repository}@{item.commit_sha}",
                item.public_source or " ".join(item.private_facts),
            )
            for item in context.repositories
        )

        def evidence(name: str, *, critical: bool = False) -> CapabilityAssessment:
            needle = name.casefold()
            matches = tuple(
                EvidenceSource(kind, reference, f"Found {name} evidence.")
                for kind, reference, text in sources
                if needle in text.casefold()
            )
            return CapabilityAssessment(
                name,
                EvidenceStatus.DIRECT if matches else EvidenceStatus.NONE,
                matches,
                critical,
            )

        practical = evidence("experience")
        if practical.status is EvidenceStatus.NONE:
            practical = evidence("built")
        outcomes = evidence("test")
        if outcomes.status is EvidenceStatus.NONE:
            outcomes = evidence("deployed")
        required = tuple(
            evidence(
                str(item.get("name", "Requirement")),
                critical=item in context.critical_thresholds,
            )
            for item in context.requirements
        )
        return AnalysisCompletion(
            MatchInput(
                evidence("Python"),
                evidence("SQL"),
                evidence("async"),
                evidence("FastAPI"),
                required,
                practical,
                outcomes,
            ),
            "根據履歷與已選取的作品證據完成匹配評估。",
            ("補充可驗證的專案成果與量化影響。",),
        )


class MatchAnalysisRunner:
    """Consume queued work once.  Multiple runners cannot claim the same job."""

    def __init__(
        self,
        auth: AuthService,
        service: MatchService,
        github_client: GitHubAppClient,
        assessor: CapabilityAssessmentAdapter,
    ) -> None:
        self.auth = auth
        self.service = service
        self.reader = RepositorySnapshotReader(github_client)
        self.assessor = assessor

    def run_once(self) -> bool:
        job_id = self.claim_next_queued_job()
        if job_id is None:
            return False
        self._run_claimed_job(job_id)
        return True

    def claim_next_queued_job(self) -> int | None:
        """Atomically move the oldest queued job to running before returning it.

        The conditional update is the ownership check.  A competing worker that read
        the same candidate receives ``rowcount == 0`` and retries the selection.
        """
        while True:
            with self.auth.sessions.begin() as db:
                job_id = db.scalar(
                    select(AnalysisJob.id)
                    .where(AnalysisJob.status == "queued")
                    .order_by(AnalysisJob.created_at, AnalysisJob.id)
                    .limit(1)
                )
                if job_id is None:
                    return None
                claimed = cast(
                    CursorResult[object],
                    db.execute(
                    update(AnalysisJob)
                    .where(AnalysisJob.id == job_id, AnalysisJob.status == "queued")
                    .values(status="running", updated_at=self.service.now())
                    ),
                )
                if claimed.rowcount == 1:
                    return job_id

    def _run_claimed_job(self, job_id: int) -> None:
        job, scope, preflight, snapshots = self._load_job_context(job_id)
        sources: list[RepositorySourceEvidence] = []
        for snapshot in snapshots:
            if snapshot.repository in job.excluded_repositories:
                continue
            installation_id = self._installation_id(job.user_id, snapshot)
            if installation_id is None:
                self.service.pause_for_repository_failure(
                    job_id,
                    snapshot.repository,
                    "connection_unavailable",
                    "The GitHub repository connection is unavailable. Retry or exclude it.",
                )
                return
            try:
                sources.append(
                    self.reader.read(
                        installation_id=installation_id,
                        repository=snapshot.repository,
                        visibility=snapshot.visibility,
                        commit_sha=snapshot.commit_sha,
                        selected_paths=snapshot.selected_paths,
                    )
                )
            except RuntimeError:
                self.service.pause_for_repository_failure(
                    job_id,
                    snapshot.repository,
                    "repository_unavailable",
                    "GitHub could not read this repository. Retry or exclude it.",
                )
                return

        self.service.advance_analysis_stage(job_id, "evidence_extraction")
        self.service.advance_analysis_stage(job_id, "job_analysis")
        completion = self.assessor.assess(
            CapabilityAssessmentContext(
                job_id=job.id,
                scope_id=scope.id,
                resume_version_id=scope.resume_version_id,
                job_version_id=scope.job_version_id,
                job_title=preflight.title,
                job_content=preflight.content,
                requirements=tuple(preflight.requirements),
                critical_thresholds=tuple(preflight.critical_thresholds),
                repositories=tuple(sources),
            )
        )
        self.service.advance_analysis_stage(job_id, "result_generation")
        self.service.complete_analysis(job_id, completion)

    def _load_job_context(
        self, job_id: int
    ) -> tuple[AnalysisJob, MatchScope, JobPreflightSnapshot, Sequence[RepositorySnapshot]]:
        with self.auth.sessions() as db:
            job = db.get(AnalysisJob, job_id)
            if job is None or job.status != "running":
                raise MatchError(409, "Analysis job is no longer claimed by this worker.")
            scope = db.get(MatchScope, job.scope_id)
            preflight = db.scalar(
                select(JobPreflightSnapshot).where(JobPreflightSnapshot.scope_id == job.scope_id)
            )
            if scope is None or preflight is None:
                raise MatchError(404, "Match scope or preflight snapshot was not found.")
            snapshots = db.scalars(
                select(RepositorySnapshot)
                .where(RepositorySnapshot.scope_id == scope.id)
                .order_by(RepositorySnapshot.id)
            ).all()
            return job, scope, preflight, snapshots

    def _installation_id(self, user_id: int, snapshot: RepositorySnapshot) -> int | None:
        if snapshot.github_connection_id is None:
            return None
        with self.auth.sessions() as db:
            installation_id = db.scalar(
                select(GitHubAppInstallation.github_installation_id)
                .join(
                    GitHubRepositoryConnection,
                    GitHubRepositoryConnection.installation_id == GitHubAppInstallation.id,
                )
                .where(
                    GitHubRepositoryConnection.id == snapshot.github_connection_id,
                    GitHubRepositoryConnection.full_name == snapshot.repository,
                    GitHubRepositoryConnection.disconnected_at.is_(None),
                    GitHubAppInstallation.user_id == user_id,
                    GitHubAppInstallation.disconnected_at.is_(None),
                )
            )
            return installation_id


def run_analysis_loop(
    runner: MatchAnalysisRunner,
    *,
    should_continue: Callable[[], bool],
) -> None:
    """Small testable worker loop; deployment code supplies heartbeat and sleeping."""
    while should_continue():
        runner.run_once()
