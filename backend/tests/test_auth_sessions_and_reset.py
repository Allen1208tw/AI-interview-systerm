from collections.abc import Mapping
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.main import create_app


class RecordingMailer:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def send_code(
        self, recipient: str, code: str, smtp_settings: Mapping[str, object]
    ) -> None:
        self.messages.append((recipient, code))


def registered_app(mailer: RecordingMailer) -> object:
    codes = iter(["123456", "654321"])
    return create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        verification_code=lambda: next(codes),
        smtp_ready=True,
    )


def test_password_reset_revokes_existing_sessions_and_allows_new_login() -> None:
    mailer = RecordingMailer()
    app = registered_app(mailer)
    with TestClient(app, base_url="https://testserver") as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Old-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "member@example.com", "code": "123456"},
        )
        client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Old-password-123"},
        )
        assert client.get("/api/v1/auth/me").status_code == 200

        forgot = client.post(
            "/api/v1/auth/password/forgot", json={"email": "member@example.com"}
        )
        assert forgot.status_code == 202
        assert mailer.messages[-1] == ("member@example.com", "654321")
        repeated_forgot = client.post(
            "/api/v1/auth/password/forgot", json={"email": "member@example.com"}
        )
        assert repeated_forgot.status_code == 202
        assert len(mailer.messages) == 2
        reset = client.post(
            "/api/v1/auth/password/reset",
            json={
                "email": "member@example.com",
                "code": "654321",
                "new_password": "New-password-456",
            },
        )
        assert reset.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Old-password-123"},
        ).status_code == 401
        assert client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "New-password-456"},
        ).status_code == 200


def test_logout_revokes_only_current_session() -> None:
    mailer = RecordingMailer()
    app = registered_app(mailer)
    with TestClient(app, base_url="https://testserver") as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "member@example.com", "code": "123456"},
        )
        client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        assert client.post("/api/v1/auth/logout").status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401


def test_authenticated_password_change_revokes_all_old_sessions() -> None:
    mailer = RecordingMailer()
    app = registered_app(mailer)
    with TestClient(app, base_url="https://testserver") as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Old-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "member@example.com", "code": "123456"},
        )
        client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Old-password-123"},
        )
        changed = client.post(
            "/api/v1/auth/password/change",
            json={
                "current_password": "Old-password-123",
                "new_password": "Changed-password-456",
            },
        )
        assert changed.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Changed-password-456"},
        ).status_code == 200


def test_user_can_explicitly_revoke_all_sessions() -> None:
    mailer = RecordingMailer()
    app = registered_app(mailer)
    with TestClient(app, base_url="https://testserver") as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "member@example.com", "code": "123456"},
        )
        client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        first_session = client.cookies.get("session")
        client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        second_session = client.cookies.get("session")

        revoked = client.post(
            "/api/v1/auth/sessions/revoke-all",
            json={"current_password": "Member-password-123"},
        )
        assert revoked.status_code == 204
        for token in (first_session, second_session):
            assert token is not None
            client.cookies.set("session", token)
            assert client.get("/api/v1/auth/me").status_code == 401
