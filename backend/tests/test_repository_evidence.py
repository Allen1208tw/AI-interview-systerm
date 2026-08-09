from datetime import UTC, datetime

import pytest

from app.auth.service import AuthService
from app.github.client import GitHubRepositoryFile
from app.github.models import GitHubAppInstallation, GitHubRepositoryConnection
from app.matches.evidence import (
    RepositoryEvidenceService,
    RepositorySelection,
    TemporarySourceBuffer,
)
from app.matches.service import MatchError


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


class FakeEvidenceClient:
    def __init__(
        self, *, fail: bool = False, unreadable_repositories: set[str] | None = None
    ) -> None:
        self.fail = fail
        self.unreadable_repositories = unreadable_repositories or set()
        self.calls: list[tuple[str, str]] = []

    def resolve_commit(self, installation_id: int, repository: str, ref: str) -> str:
        assert installation_id == 42
        self.calls.append((repository, ref))
        if self.fail:
            raise RuntimeError("unavailable")
        return "immutable-commit-sha"

    def list_repository_files(
        self, installation_id: int, repository: str, commit_sha: str
    ) -> list[GitHubRepositoryFile]:
        assert installation_id == 42
        assert repository in {"octo/private-project", "octo/secondary-project"}
        assert commit_sha == "immutable-commit-sha"
        return [
            GitHubRepositoryFile("README.md", 20),
            GitHubRepositoryFile("pyproject.toml", 30),
            GitHubRepositoryFile("src/app.py", 40),
            GitHubRepositoryFile("src/token_helper.py", 40),
            GitHubRepositoryFile(".env", 20),
            GitHubRepositoryFile("node_modules/ignored.py", 20),
            GitHubRepositoryFile("assets/logo.png", 20),
            GitHubRepositoryFile("docs/guide.md", 20),
        ]

    def read_repository_file(
        self, installation_id: int, repository: str, commit_sha: str, path: str
    ) -> bytes:
        assert installation_id == 42
        assert repository in {"octo/private-project", "octo/secondary-project"}
        assert commit_sha == "immutable-commit-sha"
        assert path
        if repository in self.unreadable_repositories:
            raise RuntimeError("unavailable")
        return b"private project source"


def _auth() -> tuple[AuthService, str]:
    auth = AuthService(
        "sqlite+pysqlite:///:memory:",
        mailer=Mailer(),
        now=lambda: datetime(2026, 8, 8, 12, 0, tzinfo=UTC),
        verification_code=lambda: "000000",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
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
        db.add(
            GitHubRepositoryConnection(
                installation_id=installation.id,
                github_repository_id=100,
                full_name="octo/private-project",
                visibility="private",
                default_branch="main",
                connected_at=auth.now(),
            )
        )
        db.add(
            GitHubRepositoryConnection(
                installation_id=installation.id,
                github_repository_id=101,
                full_name="octo/secondary-project",
                visibility="private",
                default_branch="main",
                connected_at=auth.now(),
            )
        )
    return auth, token


def test_evidence_uses_owner_connection_immutable_commit_safe_paths_and_stable_estimate() -> None:
    auth, token = _auth()
    client = FakeEvidenceClient()
    service = RepositoryEvidenceService(auth, client)  # type: ignore[arg-type]

    first = service.prepare(
        token, [RepositorySelection(1, additional_paths=("docs/guide.md", ".env"))]
    )
    second = service.prepare(
        token, [RepositorySelection(1, additional_paths=("docs/guide.md", ".env"))]
    )

    assert client.calls == [("octo/private-project", "main"), ("octo/private-project", "main")]
    assert first.failures == ()
    assert first.snapshots[0].commit == "immutable-commit-sha"
    assert first.snapshots[0].paths == [
        "README.md",
        "docs/guide.md",
        "pyproject.toml",
        "src/app.py",
    ]
    assert first.estimate == second.estimate
    assert first.estimate.min_seconds < first.estimate.max_seconds
    assert "private source" not in repr(first).lower()


def test_evidence_returns_structured_owner_and_github_failures_without_a_partial_snapshot() -> None:
    auth, token = _auth()
    unavailable = RepositoryEvidenceService(auth, FakeEvidenceClient(fail=True))  # type: ignore[arg-type]
    failure = unavailable.prepare(token, [RepositorySelection(1)])
    assert failure.snapshots == ()
    assert failure.failures[0].code == "repository_unavailable"
    assert failure.failures[0].retryable is True

    service = RepositoryEvidenceService(auth, FakeEvidenceClient())  # type: ignore[arg-type]
    missing = service.prepare(token, [RepositorySelection(999)])
    assert missing.failures == (missing.failures[0],)
    assert missing.failures[0].code == "connection_not_found"
    assert missing.failures[0].retryable is False


def test_initial_analysis_keeps_usable_repository_evidence_when_another_selection_fails() -> None:
    auth, token = _auth()
    service = RepositoryEvidenceService(auth, FakeEvidenceClient())  # type: ignore[arg-type]

    prepared = service.initial_analysis_evidence(
        token, [RepositorySelection(1), RepositorySelection(999)]
    )

    assert [item.repository for item in prepared.evidence] == ["octo/private-project"]
    assert [failure.code for failure in prepared.failures] == ["connection_not_found"]


def test_initial_analysis_keeps_usable_evidence_when_a_repository_file_is_unreadable() -> None:
    auth, token = _auth()
    service = RepositoryEvidenceService(
        auth,
        FakeEvidenceClient(unreadable_repositories={"octo/secondary-project"}),
    )  # type: ignore[arg-type]

    prepared = service.initial_analysis_evidence(
        token, [RepositorySelection(1), RepositorySelection(2)]
    )

    assert [item.repository for item in prepared.evidence] == ["octo/private-project"]
    assert [(failure.repository, failure.code) for failure in prepared.failures] == [
        ("octo/secondary-project", "repository_unavailable")
    ]


def test_private_content_is_not_exposed_and_temporary_buffers_are_cleared_on_all_exits() -> None:
    with TemporarySourceBuffer() as source:
        source.add("octo/public", "public", b"public code")
        source.add("octo/private", "private", b"private code")
        assert source.public_semantic_input("octo/public") == "public code"
        assert source.public_semantic_input("octo/private") is None
    assert source.public_semantic_input("octo/public") is None

    auth, token = _auth()
    service = RepositoryEvidenceService(auth, FakeEvidenceClient())  # type: ignore[arg-type]
    with pytest.raises(MatchError):
        service.prepare(None, [RepositorySelection(1)])
    assert service.prepare(token, [RepositorySelection(1)]).snapshots
