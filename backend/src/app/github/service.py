import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.security import hash_secret
from app.auth.service import AuthError, AuthService
from app.github.client import GitHubAppClient, GitHubRepository
from app.github.models import (
    GitHubAppAuthorizationState,
    GitHubAppInstallation,
    GitHubRepositoryConnection,
)
from app.matches.models import MatchResult, MatchScope, RepositorySnapshot


class GitHubConnectionError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class InstallationCallback:
    state: str
    installation_id: int


class GitHubConnectionService:
    state_lifetime = timedelta(minutes=10)

    def __init__(
        self,
        auth: AuthService,
        client: GitHubAppClient,
        now: Callable[[], datetime],
    ) -> None:
        self.auth = auth
        self.client = client
        self.now = now

    def _user(self, token: str | None) -> User:
        try:
            return self.auth.authenticate(token)
        except AuthError as error:
            raise GitHubConnectionError(error.status_code, error.detail) from error

    def begin_installation(self, token: str | None) -> dict[str, object]:
        user = self._user(token)
        state = secrets.token_urlsafe(32)
        expires_at = self.now() + self.state_lifetime
        with self.auth.sessions.begin() as db:
            db.add(
                GitHubAppAuthorizationState(
                    user_id=user.id,
                    state_hash=hash_secret(state, self.auth.secret_pepper),
                    expires_at=expires_at,
                )
            )
        try:
            url = self.client.installation_url(state)
        except RuntimeError as error:
            raise GitHubConnectionError(503, str(error)) from error
        return {"installation_url": url, "expires_at": expires_at.isoformat()}

    def complete_installation(
        self, token: str | None, callback: InstallationCallback
    ) -> dict[str, object]:
        user = self._user(token)
        state_hash = hash_secret(callback.state, self.auth.secret_pepper)
        with self.auth.sessions.begin() as db:
            state = db.scalar(
                select(GitHubAppAuthorizationState).where(
                    GitHubAppAuthorizationState.user_id == user.id,
                    GitHubAppAuthorizationState.state_hash == state_hash,
                )
            )
            if state is None or state.consumed_at is not None or state.expires_at <= self.now():
                raise GitHubConnectionError(400, "GitHub App 連結狀態無效或已逾期")
            state.consumed_at = self.now()
        try:
            account_login = self.client.installation_account(callback.installation_id)
            repositories = self.client.list_repositories(callback.installation_id)
        except RuntimeError as error:
            raise GitHubConnectionError(502, "無法讀取 GitHub App 安裝資訊") from error
        with self.auth.sessions.begin() as db:
            installation = db.scalar(
                select(GitHubAppInstallation).where(
                    GitHubAppInstallation.github_installation_id == callback.installation_id
                )
            )
            if installation is not None and installation.user_id != user.id:
                raise GitHubConnectionError(409, "此 GitHub App 安裝已連結至其他使用者")
            if installation is None:
                installation = GitHubAppInstallation(
                    user_id=user.id,
                    github_installation_id=callback.installation_id,
                    account_login=account_login,
                    connected_at=self.now(),
                )
                db.add(installation)
                db.flush()
            else:
                installation.account_login = account_login
                installation.disconnected_at = None
            self._synchronise_repositories(db, installation, repositories)
            db.flush()
            return self._serialise_installation(installation, repositories)

    def list_installations(self, token: str | None) -> list[dict[str, object]]:
        user = self._user(token)
        with self.auth.sessions() as db:
            installations = db.scalars(
                select(GitHubAppInstallation)
                .where(
                    GitHubAppInstallation.user_id == user.id,
                    GitHubAppInstallation.disconnected_at.is_(None),
                )
                .order_by(GitHubAppInstallation.id)
            ).all()
            return [self._serialise_saved_installation(db, item) for item in installations]

    def list_repositories(self, token: str | None) -> list[dict[str, object]]:
        user = self._user(token)
        with self.auth.sessions() as db:
            repositories = db.scalars(
                select(GitHubRepositoryConnection)
                .join(GitHubAppInstallation)
                .where(
                    GitHubAppInstallation.user_id == user.id,
                    GitHubAppInstallation.disconnected_at.is_(None),
                    GitHubRepositoryConnection.disconnected_at.is_(None),
                )
                .order_by(GitHubRepositoryConnection.full_name)
            ).all()
            return [self._serialise_repository(item) for item in repositories]

    def remove_repository(self, token: str | None, repository_id: int) -> None:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            repository = db.scalar(
                select(GitHubRepositoryConnection)
                .join(GitHubAppInstallation)
                .where(
                    GitHubRepositoryConnection.id == repository_id,
                    GitHubAppInstallation.user_id == user.id,
                    GitHubAppInstallation.disconnected_at.is_(None),
                    GitHubRepositoryConnection.disconnected_at.is_(None),
                )
            )
            if repository is None:
                raise GitHubConnectionError(404, "找不到 GitHub repository 連結")
            repository.disconnected_at = self.now()

    def disconnect_installation(
        self, token: str | None, installation_id: int, *, delete_results: bool
    ) -> None:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            installation = db.scalar(
                select(GitHubAppInstallation).where(
                    GitHubAppInstallation.id == installation_id,
                    GitHubAppInstallation.user_id == user.id,
                    GitHubAppInstallation.disconnected_at.is_(None),
                )
            )
            if installation is None:
                raise GitHubConnectionError(404, "找不到 GitHub App 安裝")
            installation.disconnected_at = self.now()
            repositories = db.scalars(
                select(GitHubRepositoryConnection).where(
                    GitHubRepositoryConnection.installation_id == installation.id,
                    GitHubRepositoryConnection.disconnected_at.is_(None),
                )
            ).all()
            for repository in repositories:
                repository.disconnected_at = self.now()
            snapshots = db.scalars(
                select(RepositorySnapshot)
                .join(MatchScope, MatchScope.id == RepositorySnapshot.scope_id)
                .where(MatchScope.user_id == user.id)
            ).all()
            repository_names = {repository.full_name for repository in repositories}
            affected_scope_ids = {
                snapshot.scope_id
                for snapshot in snapshots
                if snapshot.repository in repository_names
            }
            if delete_results:
                for result in db.scalars(
                    select(MatchResult).where(MatchResult.scope_id.in_(affected_scope_ids))
                ).all():
                    db.delete(result)
            else:
                for result in db.scalars(
                    select(MatchResult).where(MatchResult.scope_id.in_(affected_scope_ids))
                ).all():
                    result.github_disconnected = True

    def _synchronise_repositories(
        self,
        db: Session,
        installation: GitHubAppInstallation,
        repositories: list[GitHubRepository],
    ) -> None:
        existing = {
            item.github_repository_id: item
            for item in db.scalars(
                select(GitHubRepositoryConnection).where(
                    GitHubRepositoryConnection.installation_id == installation.id
                )
            ).all()
        }
        seen: set[int] = set()
        for repository in repositories:
            seen.add(repository.repository_id)
            connected = existing.get(repository.repository_id)
            if connected is None:
                db.add(
                    GitHubRepositoryConnection(
                        installation_id=installation.id,
                        github_repository_id=repository.repository_id,
                        full_name=repository.full_name,
                        visibility=repository.visibility,
                        default_branch=repository.default_branch,
                        connected_at=self.now(),
                    )
                )
            else:
                connected.full_name = repository.full_name
                connected.visibility = repository.visibility
                connected.default_branch = repository.default_branch
                connected.disconnected_at = None
        for repository_id, connected in existing.items():
            if repository_id not in seen and connected.disconnected_at is None:
                connected.disconnected_at = self.now()

    @staticmethod
    def _serialise_repository(repository: GitHubRepositoryConnection) -> dict[str, object]:
        return {
            "id": repository.id,
            "repository": repository.full_name,
            "visibility": repository.visibility,
            "default_branch": repository.default_branch,
        }

    def _serialise_installation(
        self, installation: GitHubAppInstallation, repositories: list[GitHubRepository]
    ) -> dict[str, object]:
        return {
            "id": installation.id,
            "account_login": installation.account_login,
            "repositories": [
                {
                    "repository": repository.full_name,
                    "visibility": repository.visibility,
                    "default_branch": repository.default_branch,
                }
                for repository in repositories
            ],
        }

    def _serialise_saved_installation(
        self, db: Session, installation: GitHubAppInstallation
    ) -> dict[str, object]:
        repositories = db.scalars(
            select(GitHubRepositoryConnection).where(
                GitHubRepositoryConnection.installation_id == installation.id,
                GitHubRepositoryConnection.disconnected_at.is_(None),
            )
        ).all()
        return {
            "id": installation.id,
            "account_login": installation.account_login,
            "repositories": [self._serialise_repository(item) for item in repositories],
        }
