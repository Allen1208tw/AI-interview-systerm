"""Safe repository evidence snapshots and deterministic analysis estimates."""

from collections.abc import Iterable
from dataclasses import dataclass
from math import ceil

from sqlalchemy import select

from app.auth.models import User
from app.auth.service import AuthError, AuthService
from app.github.client import GitHubAppClient, GitHubRepositoryFile
from app.github.models import GitHubAppInstallation, GitHubRepositoryConnection
from app.matches.service import MatchError, RepositorySnapshotDraft

_DEFAULT_FILENAMES = {
    "readme",
    "readme.md",
    "readme.rst",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "requirements-dev.txt",
    "pipfile",
    "poetry.lock",
}
_SOURCE_SUFFIXES = {".py", ".pyi"}
_DENIED_COMPONENTS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "vendor",
    "site-packages",
    "__pycache__",
    "dist",
    "build",
}
_DENIED_SUFFIXES = {
    ".bin",
    ".dll",
    ".exe",
    ".gif",
    ".ico",
    ".jar",
    ".jpeg",
    ".jpg",
    ".key",
    ".mov",
    ".mp3",
    ".mp4",
    ".pdf",
    ".pem",
    ".png",
    ".so",
    ".tar",
    ".whl",
    ".zip",
}
_SECRET_MARKERS = {"credential", "password", "secret", "token"}
_MAX_REPRESENTATIVE_SOURCE_FILES = 5


@dataclass(frozen=True)
class RepositorySelection:
    connection_id: int
    ref: str | None = None
    additional_paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class RepositoryFailure:
    connection_id: int
    repository: str | None
    code: str
    message: str
    retryable: bool


@dataclass(frozen=True)
class AnalysisTimeEstimate:
    min_seconds: int
    max_seconds: int


@dataclass(frozen=True)
class RepositoryEvidencePreparation:
    snapshots: tuple[RepositorySnapshotDraft, ...]
    failures: tuple[RepositoryFailure, ...]
    estimate: AnalysisTimeEstimate


@dataclass(frozen=True)
class RepositorySourceEvidence:
    """Ephemeral source material plus safe, traceable repository facts.

    Private source bytes are converted to local facts only.  They are never exposed
    through ``public_source`` and callers must discard this object after assessment.
    """

    repository: str
    visibility: str
    commit_sha: str
    selected_paths: tuple[str, ...]
    public_source: str | None
    private_facts: tuple[str, ...]


@dataclass(frozen=True)
class InitialAnalysisRepositoryEvidence:
    """Ephemeral analysis text with the safe trace shown in the result."""

    repository: str
    visibility: str
    branch: str
    commit_sha: str
    paths: tuple[str, ...]
    analysis_text: str

    def serialise(self) -> dict[str, object]:
        return {
            "repository": self.repository,
            "visibility": self.visibility,
            "branch": self.branch,
            "commit": self.commit_sha,
            "paths": list(self.paths),
        }


@dataclass(frozen=True)
class InitialAnalysisEvidencePreparation:
    """Usable repository evidence plus repositories excluded from this analysis."""

    evidence: tuple[InitialAnalysisRepositoryEvidence, ...]
    failures: tuple[RepositoryFailure, ...]


class RepositorySnapshotReader:
    """Read the exact files selected in an immutable snapshot without persistence."""

    def __init__(self, client: GitHubAppClient) -> None:
        self.client = client

    def read(
        self,
        *,
        installation_id: int,
        repository: str,
        visibility: str,
        commit_sha: str,
        selected_paths: Iterable[str],
    ) -> RepositorySourceEvidence:
        paths = tuple(selected_paths)
        with TemporarySourceBuffer() as buffer:
            for path in paths:
                content = self.client.read_repository_file(
                    installation_id, repository, commit_sha, path
                )
                buffer.add(repository, visibility, content)
            public_source = buffer.public_semantic_input(repository)
            private_facts = _private_source_facts(paths) if visibility == "private" else ()
            return RepositorySourceEvidence(
                repository=repository,
                visibility=visibility,
                commit_sha=commit_sha,
                selected_paths=paths,
                public_source=public_source,
                private_facts=private_facts,
            )


class RepositoryEvidenceService:
    """Resolve owner-owned connections to immutable, metadata-only snapshots."""

    def __init__(self, auth: AuthService, client: GitHubAppClient) -> None:
        self.auth = auth
        self.client = client

    def prepare(
        self, token: str | None, selections: Iterable[RepositorySelection]
    ) -> RepositoryEvidencePreparation:
        user = self._user(token)
        snapshots: list[RepositorySnapshotDraft] = []
        failures: list[RepositoryFailure] = []
        for selection in selections:
            connection = self._owned_connection(user.id, selection.connection_id)
            if connection is None:
                failures.append(
                    RepositoryFailure(
                        selection.connection_id,
                        None,
                        "connection_not_found",
                        "The repository connection was not found.",
                        False,
                    )
                )
                continue
            installation, repository = connection
            try:
                ref = selection.ref or repository.default_branch
                commit = self.client.resolve_commit(
                    installation.github_installation_id, repository.full_name, ref
                )
                files = self.client.list_repository_files(
                    installation.github_installation_id, repository.full_name, commit
                )
            except RuntimeError:
                failures.append(
                    RepositoryFailure(
                        selection.connection_id,
                        repository.full_name,
                        "repository_unavailable",
                        "GitHub could not read this repository. Retry or exclude it.",
                        True,
                    )
                )
                continue
            snapshots.append(
                RepositorySnapshotDraft(
                    repository.full_name,
                    repository.visibility,
                    ref,
                    commit,
                    _select_paths(files, selection.additional_paths),
                    selection.connection_id,
                )
            )
        return RepositoryEvidencePreparation(
            tuple(snapshots), tuple(failures), _estimate(snapshots)
        )

    def initial_analysis_evidence(
        self, token: str | None, selections: Iterable[RepositorySelection]
    ) -> InitialAnalysisEvidencePreparation:
        """Read immutable repository inputs; retain source text only in memory."""
        prepared = self.prepare(token, selections)
        user = self._user(token)
        reader = RepositorySnapshotReader(self.client)
        evidence: list[InitialAnalysisRepositoryEvidence] = []
        failures = list(prepared.failures)
        for snapshot in prepared.snapshots:
            if snapshot.github_connection_id is None:
                failures.append(
                    RepositoryFailure(
                        0,
                        snapshot.repository,
                        "connection_not_found",
                        "The repository connection is missing.",
                        False,
                    )
                )
                continue
            connection = self._owned_connection(user.id, snapshot.github_connection_id)
            if connection is None:
                failures.append(
                    RepositoryFailure(
                        snapshot.github_connection_id,
                        snapshot.repository,
                        "connection_not_found",
                        "The repository connection was not found.",
                        False,
                    )
                )
                continue
            installation, _ = connection
            try:
                source = reader.read(
                    installation_id=installation.github_installation_id,
                    repository=snapshot.repository,
                    visibility=snapshot.visibility,
                    commit_sha=snapshot.commit,
                    selected_paths=snapshot.paths,
                )
            except RuntimeError:
                failures.append(
                    RepositoryFailure(
                        snapshot.github_connection_id,
                        snapshot.repository,
                        "repository_unavailable",
                        "GitHub could not read this repository. Retry or exclude it.",
                        True,
                    )
                )
                continue
            material = source.public_source or "\n".join(source.private_facts)
            evidence.append(
                InitialAnalysisRepositoryEvidence(
                    snapshot.repository,
                    snapshot.visibility,
                    snapshot.branch or "",
                    snapshot.commit,
                    tuple(snapshot.paths),
                    f"GitHub project: {snapshot.repository}\n{material}",
                )
            )
        return InitialAnalysisEvidencePreparation(tuple(evidence), tuple(failures))

    def _user(self, token: str | None) -> User:
        try:
            return self.auth.authenticate(token)
        except AuthError as error:
            raise MatchError(error.status_code, error.detail) from error

    def _owned_connection(
        self, user_id: int, connection_id: int
    ) -> tuple[GitHubAppInstallation, GitHubRepositoryConnection] | None:
        with self.auth.sessions() as db:
            row = db.execute(
                select(GitHubAppInstallation, GitHubRepositoryConnection)
                .join(
                    GitHubRepositoryConnection,
                    GitHubRepositoryConnection.installation_id == GitHubAppInstallation.id,
                )
                .where(
                    GitHubRepositoryConnection.id == connection_id,
                    GitHubAppInstallation.user_id == user_id,
                    GitHubAppInstallation.disconnected_at.is_(None),
                    GitHubRepositoryConnection.disconnected_at.is_(None),
                )
            ).one_or_none()
            return None if row is None else row._t


class TemporarySourceBuffer:
    """Ephemeral source holder: only public text can be read and cleanup is guaranteed."""

    def __init__(self) -> None:
        self._public: dict[str, bytearray] = {}
        self._private: dict[str, bytearray] = {}

    def add(self, repository: str, visibility: str, content: bytes) -> None:
        target = self._public if visibility == "public" else self._private
        target[repository] = target.get(repository, bytearray()) + bytearray(content)

    def public_semantic_input(self, repository: str) -> str | None:
        content = self._public.get(repository)
        return None if content is None else content.decode("utf-8", errors="replace")

    def close(self) -> None:
        for contents in (self._public, self._private):
            for content in contents.values():
                content[:] = b"\x00" * len(content)
            contents.clear()

    def __enter__(self) -> "TemporarySourceBuffer":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _select_paths(
    files: Iterable[GitHubRepositoryFile], additional_paths: Iterable[str]
) -> list[str]:
    safe_files = {item.path: item for item in files if _is_safe_path(item.path)}
    selected = {path for path in safe_files if _is_default_path(path)}
    selected.update(
        sorted(path for path in safe_files if _is_source_path(path))[
            :_MAX_REPRESENTATIVE_SOURCE_FILES
        ]
    )
    selected.update(path for path in additional_paths if path in safe_files)
    return sorted(selected)


def _is_safe_path(path: str) -> bool:
    parts = [part for part in path.lower().replace("\\", "/").split("/") if part]
    filename = parts[-1] if parts else ""
    if (
        not filename
        or any(part in _DENIED_COMPONENTS for part in parts)
        or filename == ".env"
        or filename.startswith(".env.")
    ):
        return False
    return not any(marker in filename for marker in _SECRET_MARKERS) and not any(
        filename.endswith(suffix) for suffix in _DENIED_SUFFIXES
    )


def _is_default_path(path: str) -> bool:
    return path.lower().rsplit("/", 1)[-1] in _DEFAULT_FILENAMES


def _is_source_path(path: str) -> bool:
    return any(path.lower().endswith(suffix) for suffix in _SOURCE_SUFFIXES)


def _estimate(snapshots: Iterable[RepositorySnapshotDraft]) -> AnalysisTimeEstimate:
    snapshots = tuple(snapshots)
    file_count = sum(len(snapshot.paths) for snapshot in snapshots)
    return AnalysisTimeEstimate(
        20 + len(snapshots) * 10 + file_count * 2,
        40 + len(snapshots) * 20 + file_count * 4 + ceil(file_count / 5) * 5,
    )


def _private_source_facts(paths: tuple[str, ...]) -> tuple[str, ...]:
    """Return only local structural facts; private source text never leaves the process."""
    python_files = sum(path.lower().endswith((".py", ".pyi")) for path in paths)
    dependency_files = sum(
        path.lower().rsplit("/", 1)[-1] in _DEFAULT_FILENAMES for path in paths
    )
    return (
        f"repository contains {python_files} selected Python source files",
        f"repository contains {dependency_files} selected dependency or project files",
    )
