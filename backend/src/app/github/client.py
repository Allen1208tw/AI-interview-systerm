import base64
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


@dataclass(frozen=True)
class GitHubRepository:
    """Safe metadata returned by a GitHub App installation."""

    repository_id: int
    full_name: str
    visibility: str
    default_branch: str


@dataclass(frozen=True)
class GitHubRepositoryFile:
    """Repository tree metadata; source content is never retained here."""

    path: str
    size: int


class GitHubAppClient(Protocol):
    def installation_url(self, state: str) -> str: ...

    def installation_account(self, installation_id: int) -> str: ...

    def list_repositories(self, installation_id: int) -> list[GitHubRepository]: ...

    def resolve_commit(self, installation_id: int, repository: str, ref: str) -> str: ...

    def list_repository_files(
        self, installation_id: int, repository: str, commit_sha: str
    ) -> list[GitHubRepositoryFile]: ...

    def read_repository_file(
        self, installation_id: int, repository: str, commit_sha: str, path: str
    ) -> bytes: ...


class UnconfiguredGitHubAppClient:
    """Safe default which never makes network calls without GitHub App settings."""

    def installation_url(self, state: str) -> str:
        del state
        raise RuntimeError("GitHub App 尚未設定")

    def installation_account(self, installation_id: int) -> str:
        del installation_id
        raise RuntimeError("GitHub App 尚未設定")

    def list_repositories(self, installation_id: int) -> list[GitHubRepository]:
        del installation_id
        raise RuntimeError("GitHub App 尚未設定")


    def resolve_commit(self, installation_id: int, repository: str, ref: str) -> str:
        del installation_id, repository, ref
        raise RuntimeError("GitHub App is not configured.")

    def list_repository_files(
        self, installation_id: int, repository: str, commit_sha: str
    ) -> list[GitHubRepositoryFile]:
        del installation_id, repository, commit_sha
        raise RuntimeError("GitHub App is not configured.")

    def read_repository_file(
        self, installation_id: int, repository: str, commit_sha: str, path: str
    ) -> bytes:
        del installation_id, repository, commit_sha, path
        raise RuntimeError("GitHub App is not configured.")


class LazyGitHubAppClient:
    """Defer environment-backed GitHub App construction until the feature is used."""

    def __init__(self, factory: Callable[[], GitHubAppClient]) -> None:
        self.factory = factory

    def installation_url(self, state: str) -> str:
        return self.factory().installation_url(state)

    def installation_account(self, installation_id: int) -> str:
        return self.factory().installation_account(installation_id)

    def list_repositories(self, installation_id: int) -> list[GitHubRepository]:
        return self.factory().list_repositories(installation_id)

    def resolve_commit(self, installation_id: int, repository: str, ref: str) -> str:
        return self.factory().resolve_commit(installation_id, repository, ref)

    def list_repository_files(
        self, installation_id: int, repository: str, commit_sha: str
    ) -> list[GitHubRepositoryFile]:
        return self.factory().list_repository_files(installation_id, repository, commit_sha)

    def read_repository_file(
        self, installation_id: int, repository: str, commit_sha: str, path: str
    ) -> bytes:
        return self.factory().read_repository_file(installation_id, repository, commit_sha, path)


class GitHubAppApiClient:
    """Small GitHub App API adapter with ephemeral installation tokens only."""

    api_base_url = "https://api.github.com"

    def __init__(self, app_id: int, app_slug: str, private_key: str) -> None:
        self.app_id = app_id
        self.app_slug = app_slug
        self.private_key = private_key

    def installation_url(self, state: str) -> str:
        query = urlencode({"state": state})
        return f"https://github.com/apps/{self.app_slug}/installations/new?{query}"

    def installation_account(self, installation_id: int) -> str:
        payload = self._request_json(
            f"/app/installations/{installation_id}", self._app_token()
        )
        account = payload.get("account")
        if not isinstance(account, dict) or not isinstance(account.get("login"), str):
            raise RuntimeError("GitHub App 安裝資訊格式無效")
        return str(account["login"])

    def list_repositories(self, installation_id: int) -> list[GitHubRepository]:
        token_payload = self._request_json(
            f"/app/installations/{installation_id}/access_tokens",
            self._app_token(),
            method="POST",
        )
        token = token_payload.get("token")
        if not isinstance(token, str) or not token:
            raise RuntimeError("GitHub 未回傳 installation token")
        repositories_payload = self._request_json("/installation/repositories", token)
        raw_repositories = repositories_payload.get("repositories")
        if not isinstance(raw_repositories, list):
            raise RuntimeError("GitHub repository 清單格式無效")
        repositories: list[GitHubRepository] = []
        for item in raw_repositories:
            if not isinstance(item, dict):
                continue
            repository_id = item.get("id")
            full_name = item.get("full_name")
            visibility = item.get("visibility")
            default_branch = item.get("default_branch")
            if (
                isinstance(repository_id, int)
                and isinstance(full_name, str)
                and visibility in {"public", "private"}
                and isinstance(default_branch, str)
            ):
                repositories.append(
                    GitHubRepository(repository_id, full_name, visibility, default_branch)
                )
        return repositories

    def resolve_commit(self, installation_id: int, repository: str, ref: str) -> str:
        payload = self._request_json(
            f"/repos/{repository}/commits/{ref}", self._installation_token(installation_id)
        )
        sha = payload.get("sha")
        if not isinstance(sha, str) or not sha:
            raise RuntimeError("GitHub commit response was invalid.")
        return sha

    def list_repository_files(
        self, installation_id: int, repository: str, commit_sha: str
    ) -> list[GitHubRepositoryFile]:
        payload = self._request_json(
            f"/repos/{repository}/git/trees/{commit_sha}?recursive=1",
            self._installation_token(installation_id),
        )
        tree = payload.get("tree")
        if not isinstance(tree, list):
            raise RuntimeError("GitHub repository tree response was invalid.")
        files: list[GitHubRepositoryFile] = []
        for item in tree:
            if not isinstance(item, dict) or item.get("type") != "blob":
                continue
            path = item.get("path")
            size = item.get("size")
            if isinstance(path, str) and isinstance(size, int) and size >= 0:
                files.append(GitHubRepositoryFile(path, size))
        return files

    def read_repository_file(
        self, installation_id: int, repository: str, commit_sha: str, path: str
    ) -> bytes:
        payload = self._request_json(
            f"/repos/{repository}/contents/{quote(path)}?ref={quote(commit_sha)}",
            self._installation_token(installation_id),
        )
        content = payload.get("content")
        encoding = payload.get("encoding")
        if not isinstance(content, str) or encoding != "base64":
            raise RuntimeError("GitHub repository file response was invalid.")
        try:
            return base64.b64decode("".join(content.split()), validate=True)
        except ValueError as error:
            raise RuntimeError("GitHub repository file content was invalid.") from error

    def _installation_token(self, installation_id: int) -> str:
        token_payload = self._request_json(
            f"/app/installations/{installation_id}/access_tokens",
            self._app_token(),
            method="POST",
        )
        token = token_payload.get("token")
        if not isinstance(token, str) or not token:
            raise RuntimeError("GitHub installation token was missing.")
        return token

    def _app_token(self) -> str:
        now = int(time.time())
        header = _base64_url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        payload = _base64_url(
            json.dumps({"iat": now - 60, "exp": now + 540, "iss": str(self.app_id)}).encode()
        )
        signing_input = f"{header}.{payload}".encode()
        key = serialization.load_pem_private_key(self.private_key.encode(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise RuntimeError("GitHub App 私鑰必須是 RSA private key")
        signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        return f"{header}.{payload}.{_base64_url(signature)}"

    def _request_json(self, path: str, token: str, method: str = "GET") -> dict[str, object]:
        request = Request(
            f"{self.api_base_url}{path}",
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with urlopen(request, timeout=10) as response:  # noqa: S310
                payload: object = json.loads(response.read().decode())
        except Exception as error:
            raise RuntimeError("GitHub App API 呼叫失敗") from error
        if not isinstance(payload, dict):
            raise RuntimeError("GitHub App API 回應格式無效")
        return payload


def _base64_url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()
