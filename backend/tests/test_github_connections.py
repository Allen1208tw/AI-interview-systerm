from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.routes import create_auth_router
from app.auth.service import AuthService
from app.documents import models as document_models
from app.github.client import GitHubRepository, GitHubRepositoryFile
from app.github.routes import create_github_router
from app.jobs import models as job_models
from app.matches.routes import create_matches_router

assert document_models and job_models


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


class FakeGitHubAppClient:
    def installation_url(self, state: str) -> str:
        return f"https://github.example/install?state={state}"

    def installation_account(self, installation_id: int) -> str:
        assert installation_id == 42
        return "octo"

    def list_repositories(self, installation_id: int) -> list[GitHubRepository]:
        assert installation_id == 42
        return [
            GitHubRepository(100, "octo/public-project", "public", "main"),
            GitHubRepository(101, "octo/private-project", "private", "trunk"),
        ]

    def resolve_commit(self, installation_id: int, repository: str, ref: str) -> str:
        assert installation_id == 42
        assert repository == "octo/public-project"
        return {"main": "immutable-default-sha", "feature/matching": "immutable-feature-sha"}[ref]

    def list_repository_files(
        self, installation_id: int, repository: str, commit_sha: str
    ) -> list[GitHubRepositoryFile]:
        assert installation_id == 42
        assert repository == "octo/public-project"
        assert commit_sha in {"immutable-default-sha", "immutable-feature-sha"}
        return [GitHubRepositoryFile("README.md", 100)]


def _app() -> TestClient:
    auth = AuthService(
        "sqlite+pysqlite:///:memory:",
        mailer=Mailer(),
        now=lambda: datetime(2026, 8, 8, 12, 0, tzinfo=UTC),
        verification_code=lambda: "000000",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
    )
    app = FastAPI()

    def provider() -> AuthService:
        return auth

    app.include_router(create_auth_router(provider))
    github = FakeGitHubAppClient()
    app.include_router(create_matches_router(provider, github))
    app.include_router(create_github_router(provider, github))
    return TestClient(app)


def _register_and_login(client: TestClient, email: str) -> str:
    assert (
        client.post(
            "/api/v1/auth/register/request",
            json={"email": email, "password": "Member-password-123"},
        ).status_code
        == 201
    )
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "Member-password-123"}
    )
    assert response.status_code == 200
    token = response.cookies.get("session")
    assert token is not None
    return token


def test_github_app_connection_is_owner_scoped_one_time_and_returns_only_safe_metadata() -> None:
    with _app() as client:
        token = _register_and_login(client, "member@example.com")
        client.cookies.set("session", token)

        begin = client.post("/api/v1/github/installations/authorize")
        assert begin.status_code == 201
        state = parse_qs(urlparse(begin.json()["installation_url"]).query)["state"][0]

        completed = client.post(
            "/api/v1/github/installations/callback",
            json={"state": state, "installation_id": 42, "token": "never-store-me"},
        )
        assert completed.status_code == 201
        assert completed.json() == {
            "id": 1,
            "account_login": "octo",
            "repositories": [
                {
                    "repository": "octo/public-project",
                    "visibility": "public",
                    "default_branch": "main",
                },
                {
                    "repository": "octo/private-project",
                    "visibility": "private",
                    "default_branch": "trunk",
                },
            ],
        }
        assert "never-store-me" not in completed.text
        assert (
            client.post(
                "/api/v1/github/installations/callback",
                json={"state": state, "installation_id": 42},
            ).status_code
            == 400
        )

        repositories = client.get("/api/v1/github/repositories")
        assert repositories.status_code == 200
        assert repositories.json()[0] == {
            "id": 2,
            "repository": "octo/private-project",
            "visibility": "private",
            "default_branch": "trunk",
        }

        assert client.delete("/api/v1/github/repositories/2").status_code == 204
        assert client.get("/api/v1/github/repositories").json() == [
            {
                "id": 1,
                "repository": "octo/public-project",
                "visibility": "public",
                "default_branch": "main",
            }
        ]


def test_disconnect_hides_connection_from_other_users() -> None:
    with _app() as client:
        first_token = _register_and_login(client, "first@example.com")
        second_token = _register_and_login(client, "second@example.com")
        client.cookies.set("session", first_token)
        state = parse_qs(
            urlparse(
                client.post("/api/v1/github/installations/authorize").json()["installation_url"]
            ).query
        )["state"][0]
        assert (
            client.post(
                "/api/v1/github/installations/callback",
                json={"state": state, "installation_id": 42},
            ).status_code
            == 201
        )
        assert client.delete("/api/v1/github/installations/1").status_code == 204
        assert client.get("/api/v1/github/installations").json() == []

        client.cookies.set("session", second_token)
        assert client.get("/api/v1/github/installations").json() == []
        assert client.delete("/api/v1/github/installations/1").status_code == 404


def test_scope_resolves_selected_repository_branch_to_an_immutable_commit() -> None:
    with _app() as client:
        token = _register_and_login(client, "member@example.com")
        client.cookies.set("session", token)
        state = parse_qs(
            urlparse(
                client.post("/api/v1/github/installations/authorize").json()["installation_url"]
            ).query
        )["state"][0]
        assert (
            client.post(
                "/api/v1/github/installations/callback",
                json={"state": state, "installation_id": 42},
            ).status_code
            == 201
        )

        scope = client.post(
            "/api/v1/matches/scopes",
            json={
                "resume_version_id": 10,
                "job_version_id": 20,
                "repositories": [
                    {
                        "connection_id": 1,
                        "branch": "feature/matching",
                        "paths": ["README.md"],
                    }
                ],
            },
        )

        assert scope.status_code == 201
        assert scope.json()["repositories"] == [
            {
                "repository": "octo/public-project",
                "visibility": "public",
                "branch": "feature/matching",
                "commit": "immutable-feature-sha",
                "paths": ["README.md"],
            }
        ]


def test_scope_uses_the_repository_default_branch_when_no_branch_is_selected() -> None:
    with _app() as client:
        token = _register_and_login(client, "default-branch@example.com")
        client.cookies.set("session", token)
        state = parse_qs(
            urlparse(
                client.post("/api/v1/github/installations/authorize").json()["installation_url"]
            ).query
        )["state"][0]
        assert (
            client.post(
                "/api/v1/github/installations/callback",
                json={"state": state, "installation_id": 42},
            ).status_code
            == 201
        )

        scope = client.post(
            "/api/v1/matches/scopes",
            json={
                "resume_version_id": 10,
                "job_version_id": 20,
                "repositories": [{"connection_id": 1}],
            },
        )

        assert scope.status_code == 201
        assert scope.json()["repositories"][0]["branch"] == "main"
        assert scope.json()["repositories"][0]["commit"] == "immutable-default-sha"
