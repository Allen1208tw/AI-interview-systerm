from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import create_app


class RecordingMailer:
    def __init__(self) -> None:
        self.recipients: list[str] = []

    def send_code(
        self, recipient: str, code: str, smtp_settings: Mapping[str, object]
    ) -> None:
        self.recipients.append(recipient)


def test_registration_is_limited_by_source_ip_and_pending_email() -> None:
    mailer = RecordingMailer()
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        verification_code=lambda: "123456",
        smtp_ready=True,
    )
    with TestClient(app) as client:
        first = client.post(
            "/api/v1/auth/register/request",
            json={"email": "pending@example.com", "password": "Member-password-123"},
        )
        assert first.status_code == 202
        repeated = client.post(
            "/api/v1/auth/register/request",
            json={"email": "pending@example.com", "password": "Member-password-123"},
        )
        assert repeated.status_code == 429
        assert mailer.recipients.count("pending@example.com") == 1

        for index in range(1, 10):
            accepted = client.post(
                "/api/v1/auth/register/request",
                json={
                    "email": f"member{index}@example.com",
                    "password": "Member-password-123",
                },
            )
            assert accepted.status_code == 202
        blocked = client.post(
            "/api/v1/auth/register/request",
            json={"email": "blocked@example.com", "password": "Member-password-123"},
        )
        assert blocked.status_code == 429


def test_unknown_password_reset_email_is_generic_and_rate_limited() -> None:
    mailer = RecordingMailer()
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        smtp_ready=True,
    )
    with TestClient(app) as client:
        for _ in range(3):
            response = client.post(
                "/api/v1/auth/password/forgot", json={"email": "unknown@example.com"}
            )
            assert response.status_code == 202
            assert response.json()["message"] == "若帳號存在，驗證碼將寄到該信箱"
        blocked = client.post(
            "/api/v1/auth/password/forgot", json={"email": "unknown@example.com"}
        )
        assert blocked.status_code == 429
        assert mailer.recipients == []


def test_resending_uses_the_same_ip_and_email_limits() -> None:
    mailer = RecordingMailer()
    current = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)

    def now() -> datetime:
        return current

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=now,
        verification_code=lambda: "123456",
        smtp_ready=True,
    )
    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/register/request",
            json={"email": "resend@example.com", "password": "Member-password-123"},
        ).status_code == 202
        for _ in range(2):
            current += timedelta(seconds=60)
            assert client.post(
                "/api/v1/auth/register/resend", json={"email": "resend@example.com"}
            ).status_code == 202
        current += timedelta(seconds=60)
        assert client.post(
            "/api/v1/auth/register/resend", json={"email": "resend@example.com"}
        ).status_code == 429


def test_caller_supplied_forwarded_for_cannot_bypass_ip_limit() -> None:
    mailer = RecordingMailer()
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        verification_code=lambda: "123456",
        smtp_ready=True,
    )
    with TestClient(app) as client:
        for index in range(10):
            assert client.post(
                "/api/v1/auth/register/request",
                headers={"X-Forwarded-For": f"203.0.113.{index}"},
                json={
                    "email": f"spoof{index}@example.com",
                    "password": "Member-password-123",
                },
            ).status_code == 202
        assert client.post(
            "/api/v1/auth/register/request",
            headers={"X-Forwarded-For": "198.51.100.1"},
            json={"email": "blocked@example.com", "password": "Member-password-123"},
        ).status_code == 429
