from datetime import UTC, datetime

from app.auth.service import AuthService
from app.documents import models as document_models  # noqa: F401
from app.github.client import GitHubRepositoryFile
from app.github.models import GitHubAppInstallation, GitHubRepositoryConnection
from app.jobs import models as job_models  # noqa: F401
from app.matches.engine import CapabilityAssessment, EvidenceSource, EvidenceStatus, MatchInput
from app.matches.runner import CapabilityAssessmentContext, MatchAnalysisRunner
from app.matches.service import (
    AnalysisCompletion,
    AnalysisJobDraft,
    JobPreflightDraft,
    MatchService,
    RepositorySnapshotDraft,
)


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


class FakeGitHubClient:
    def __init__(self, *, unavailable: bool = False) -> None:
        self.unavailable = unavailable
        self.read_calls: list[tuple[str, str, str]] = []

    def read_repository_file(
        self, installation_id: int, repository: str, commit_sha: str, path: str
    ) -> bytes:
        assert installation_id == 42
        self.read_calls.append((repository, commit_sha, path))
        if self.unavailable:
            raise RuntimeError("unavailable")
        return b"print('public project')" if path.endswith(".py") else b"[project]\nname='demo'"

    def resolve_commit(self, installation_id: int, repository: str, ref: str) -> str:
        del installation_id, repository, ref
        return "commit"

    def list_repository_files(
        self, installation_id: int, repository: str, commit_sha: str
    ) -> list[GitHubRepositoryFile]:
        del installation_id, repository, commit_sha
        return []


class FakeAssessor:
    def __init__(self) -> None:
        self.contexts: list[CapabilityAssessmentContext] = []

    def assess(self, context: CapabilityAssessmentContext) -> AnalysisCompletion:
        self.contexts.append(context)
        source = (EvidenceSource("resume", "resume:1", "direct"),)
        direct = lambda name: CapabilityAssessment(name, EvidenceStatus.DIRECT, source)  # noqa: E731
        return AnalysisCompletion(
            MatchInput(
                language_fundamentals=direct("language"),
                data_processing=direct("data"),
                execution_model=direct("execution"),
                ecosystem_basics=direct("ecosystem"),
                required_technologies=(direct("FastAPI"),),
                practical_experience=direct("experience"),
                verifiable_outcomes=direct("outcomes"),
            ),
            "safe summary",
        )


def _service() -> tuple[AuthService, MatchService, str, int]:
    auth = AuthService(
        "sqlite+pysqlite:///:memory:",
        Mailer(),
        lambda: datetime(2026, 8, 8, tzinfo=UTC),
        lambda: "000000",
        ("owner@example.com", "Owner-password-123"),
        True,
    )
    _, token = auth.login("owner@example.com", "Owner-password-123")
    with auth.sessions.begin() as db:
        user = auth.authenticate(token)
        installation = GitHubAppInstallation(
            user_id=user.id,
            github_installation_id=42,
            account_login="octo",
            connected_at=auth.now(),
        )
        db.add(installation)
        db.flush()
        connection = GitHubRepositoryConnection(
            installation_id=installation.id,
            github_repository_id=1,
            full_name="octo/project",
            visibility="public",
            default_branch="main",
            connected_at=auth.now(),
        )
        db.add(connection)
        db.flush()
        connection_id = connection.id
    return auth, MatchService(auth, auth.now), token, connection_id


def _queued_job(
    service: MatchService, token: str, connection_id: int, *, visibility: str = "public"
) -> int:
    scope = service.create_scope(
        token,
        resume_version_id=1,
        job_version_id=2,
        repositories=[
            RepositorySnapshotDraft(
                "octo/project", visibility, "main", "commit", ["src/main.py"], connection_id
            )
        ],
    )
    scope_id = int(scope["id"])
    service.save_preflight(
        token,
        scope_id,
        JobPreflightDraft(
            None,
            "Python engineer",
            "Build Python services",
            "supported",
            None,
            [{"name": "Python"}],
            [],
            {},
        ),
    )
    estimate = service.estimate_analysis(token, scope_id)
    job = service.queue_analysis(
        token,
        scope_id,
        AnalysisJobDraft(int(estimate["min_seconds"]), int(estimate["max_seconds"])),
    )
    return int(job["id"])


def test_runner_atomically_claims_processes_and_traces_public_snapshot() -> None:
    auth, service, token, connection_id = _service()
    job_id = _queued_job(service, token, connection_id)
    client = FakeGitHubClient()
    assessor = FakeAssessor()
    first = MatchAnalysisRunner(auth, service, client, assessor)  # type: ignore[arg-type]
    second = MatchAnalysisRunner(auth, service, client, assessor)  # type: ignore[arg-type]

    assert first.claim_next_queued_job() == job_id
    assert second.claim_next_queued_job() is None
    first._run_claimed_job(job_id)

    assert service.get_analysis_job(token, job_id)["status"] == "completed"
    context = assessor.contexts[0]
    assert context.repositories[0].commit_sha == "commit"
    assert context.repositories[0].public_source == "print('public project')"
    assert client.read_calls == [("octo/project", "commit", "src/main.py")]


def test_runner_pauses_then_can_ignore_an_unavailable_repository() -> None:
    auth, service, token, connection_id = _service()
    job_id = _queued_job(service, token, connection_id)
    unavailable = MatchAnalysisRunner(
        auth, service, FakeGitHubClient(unavailable=True), FakeAssessor()  # type: ignore[arg-type]
    )

    assert unavailable.run_once() is True
    paused = service.get_analysis_job(token, job_id)
    assert paused["status"] == "paused"
    assert paused["failed_repository"] == "octo/project"

    service.ignore_repository(token, job_id)
    assessor = FakeAssessor()
    recovered = MatchAnalysisRunner(auth, service, FakeGitHubClient(), assessor)  # type: ignore[arg-type]
    assert recovered.run_once() is True
    assert service.get_analysis_job(token, job_id)["status"] == "completed"
    assert assessor.contexts[0].repositories == ()


def test_private_snapshot_exposes_only_local_facts_to_the_assessor() -> None:
    auth, service, token, connection_id = _service()
    _queued_job(service, token, connection_id, visibility="private")
    assessor = FakeAssessor()
    runner = MatchAnalysisRunner(auth, service, FakeGitHubClient(), assessor)  # type: ignore[arg-type]

    assert runner.run_once() is True
    source = assessor.contexts[0].repositories[0]
    assert source.public_source is None
    assert source.private_facts == (
        "repository contains 1 selected Python source files",
        "repository contains 0 selected dependency or project files",
    )
