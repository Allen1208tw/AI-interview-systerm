from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.main import create_app


def _app() -> object:
    return create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
    )


def test_immediate_registration_is_limited_by_source_ip_and_duplicate_email() -> None:
    with TestClient(_app()) as client:
        first = client.post(
            "/api/v1/auth/register/request",
            json={"email": "member0@example.com", "password": "Member-password-123"},
        )
        assert first.status_code == 201
        assert (
            client.post(
                "/api/v1/auth/register/request",
                json={"email": "member0@example.com", "password": "Member-password-123"},
            ).status_code
            == 409
        )
        # The duplicate attempt counts against the same source-IP limiter.
        for index in range(1, 9):
            assert (
                client.post(
                    "/api/v1/auth/register/request",
                    json={"email": f"member{index}@example.com", "password": "Member-password-123"},
                ).status_code
                == 201
            )
        assert (
            client.post(
                "/api/v1/auth/register/request",
                json={"email": "blocked@example.com", "password": "Member-password-123"},
            ).status_code
            == 429
        )


def test_removed_mail_recovery_endpoints_are_not_exposed() -> None:
    with TestClient(_app()) as client:
        assert (
            client.post(
                "/api/v1/auth/password/forgot", json={"email": "unknown@example.com"}
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/v1/auth/register/resend", json={"email": "unknown@example.com"}
            ).status_code
            == 404
        )


def test_caller_supplied_forwarded_for_cannot_bypass_ip_limit() -> None:
    with TestClient(_app()) as client:
        for index in range(10):
            assert (
                client.post(
                    "/api/v1/auth/register/request",
                    headers={"X-Forwarded-For": f"203.0.113.{index}"},
                    json={
                        "email": f"spoof{index}@example.com",
                        "password": "Member-password-123",
                    },
                ).status_code
                == 201
            )
        assert (
            client.post(
                "/api/v1/auth/register/request",
                headers={"X-Forwarded-For": "198.51.100.1"},
                json={"email": "blocked@example.com", "password": "Member-password-123"},
            ).status_code
            == 429
        )


def test_login_cookie_is_secure_and_password_guessing_is_limited() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
    )
    with TestClient(app, base_url="https://testserver") as client:
        success = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        )
        cookie = success.headers["set-cookie"].lower()
        assert "secure" in cookie
        assert "httponly" in cookie
        assert "samesite=strict" in cookie

        for _ in range(9):
            assert (
                client.post(
                    "/api/v1/auth/login",
                    json={"email": "owner@example.com", "password": "wrong-password"},
                ).status_code
                == 401
            )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "owner@example.com", "password": "wrong-password"},
            ).status_code
            == 429
        )
