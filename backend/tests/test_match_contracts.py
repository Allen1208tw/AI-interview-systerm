from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.main import create_app


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


def _app() -> TestClient:
    return TestClient(
        create_app(
            auth_database_url="sqlite+pysqlite:///:memory:",
            mailer=Mailer(),
            now=lambda: datetime(2026, 8, 8, 12, 0, tzinfo=UTC),
            verification_code=lambda: "000000",
            bootstrap_owner=("owner@example.com", "Owner-password-123"),
            smtp_ready=True,
        )
    )


def _register_and_login(client: TestClient, email: str) -> str:
    assert client.post(
        "/api/v1/auth/register/request", json={"email": email, "password": "Member-password-123"}
    ).status_code == 202
    assert client.post(
        "/api/v1/auth/register/verify", json={"email": email, "code": "000000"}
    ).status_code == 200
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "Member-password-123"}
    )
    assert response.status_code == 200
    token = response.cookies.get("session")
    assert token is not None
    return token


def test_match_scopes_and_results_are_owner_isolated_and_do_not_expose_source_code() -> None:
    with _app() as client:
        first_token = _register_and_login(client, "first@example.com")
        second_token = _register_and_login(client, "second@example.com")
        client.cookies.set("session", first_token)
        scope = client.post(
            "/api/v1/matches/scopes",
            json={
                "resume_version_id": 10,
                "job_version_id": 20,
                "repositories": [],
            },
        )
        assert scope.status_code == 201
        scope_data = scope.json()
        assert scope_data["repositories"] == []
        assert "source_code" not in scope.text
        assert "github_token" not in scope.text

        result = client.post(
            f"/api/v1/matches/scopes/{scope_data['id']}/results",
            json={
                "total_score": 75,
                "python_core_score": 30,
                "required_technology_score": 25,
                "practical_experience_score": 20,
                "conclusion": "matched",
                "summary": "safe summary",
            },
        )
        assert result.status_code == 410

        client.cookies.set("session", second_token)
        assert client.get(f"/api/v1/matches/scopes/{scope_data['id']}").status_code == 404


def test_client_controlled_formal_scores_are_deprecated() -> None:
    with _app() as client:
        token = _register_and_login(client, "member@example.com")
        client.cookies.set("session", token)
        scope = client.post(
            "/api/v1/matches/scopes",
            json={"resume_version_id": 10, "job_version_id": 20, "repositories": []},
        ).json()
        response = client.post(
            f"/api/v1/matches/scopes/{scope['id']}/results",
            json={
                "total_score": 60,
                "python_core_score": 30,
                "required_technology_score": 20,
                "practical_experience_score": 10,
                "conclusion": "matched",
                "summary": "client supplied score",
            },
        )
        assert response.status_code == 410
