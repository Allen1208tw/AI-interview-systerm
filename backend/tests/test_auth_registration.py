from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.main import create_app


def _app():
    return create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
    )


def test_registration_activates_account_without_smtp_or_verification_code() -> None:
    with TestClient(_app()) as client:
        too_short = client.post(
            "/api/v1/auth/register/request",
            json={"email": "short@example.com", "password": "1234567"},
        )
        assert too_short.status_code == 422

        created = client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        assert created.status_code == 201
        assert created.json() == {"message": "帳號已建立，現在可以登入"}

        login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        assert login.status_code == 200
        assert login.json()["status"] == "active"


def test_registration_keeps_rate_limits_without_sending_mail() -> None:
    with TestClient(_app()) as client:
        for index in range(10):
            assert client.post(
                "/api/v1/auth/register/request",
                json={"email": f"member{index}@example.com", "password": "Member-password-123"},
            ).status_code == 201
        limited = client.post(
            "/api/v1/auth/register/request",
            json={"email": "member10@example.com", "password": "Member-password-123"},
        )
        assert limited.status_code == 429
