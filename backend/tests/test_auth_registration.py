from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import create_app


class RecordingMailer:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, Mapping[str, object]]] = []

    def send_code(
        self, recipient: str, code: str, smtp_settings: Mapping[str, object]
    ) -> None:
        self.messages.append((recipient, code, smtp_settings))


class MutableClock:
    def __init__(self) -> None:
        self.value = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.value

    def advance(self, **kwargs: float) -> None:
        self.value += timedelta(**kwargs)


def test_password_requires_at_least_eight_characters() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=RecordingMailer(),
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        verification_code=lambda: "482913",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
    )

    with TestClient(app) as client:
        too_short = client.post(
            "/api/v1/auth/register/request",
            json={"email": "short@example.com", "password": "1234567"},
        )
        assert too_short.status_code == 422

        accepted = client.post(
            "/api/v1/auth/register/request",
            json={"email": "eight@example.com", "password": "12345678"},
        )
        assert accepted.status_code == 202

        verified = client.post(
            "/api/v1/auth/register/verify",
            json={"email": "eight@example.com", "code": "482913"},
        )
        assert verified.status_code == 200

        login = client.post(
            "/api/v1/auth/login",
            json={"email": "eight@example.com", "password": "12345678"},
        )
        assert login.status_code == 200


def test_user_can_verify_email_and_sign_in() -> None:
    mailer = RecordingMailer()
    database_url = "sqlite+pysqlite:///:memory:"
    app = create_app(
        auth_database_url=database_url,
        mailer=mailer,
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        verification_code=lambda: "482913",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
    )

    with TestClient(app) as client:
        requested = client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        assert requested.status_code == 202
        assert mailer.messages[0][0:2] == ("member@example.com", "482913")

        pending_login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        assert pending_login.status_code == 403

        verified = client.post(
            "/api/v1/auth/register/verify",
            json={"email": "member@example.com", "code": "482913"},
        )
        assert verified.status_code == 200

        login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        assert login.status_code == 200
        assert login.json() == {
            "email": "member@example.com",
            "role": "member",
            "status": "active",
        }
        assert login.cookies.get("session") is not None
        cookie_header = login.headers["set-cookie"].lower()
        assert "httponly" in cookie_header
        assert "secure" not in cookie_header
        assert "samesite=strict" in cookie_header


def test_verification_code_limits_attempts_expiry_and_resending() -> None:
    mailer = RecordingMailer()
    clock = MutableClock()
    codes = iter(["111111", "222222"])
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=clock,
        verification_code=lambda: next(codes),
        smtp_ready=True,
    )

    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/register/request",
            json={"email": "limited@example.com", "password": "Member-password-123"},
        ).status_code == 202
        too_soon = client.post(
            "/api/v1/auth/register/resend", json={"email": "limited@example.com"}
        )
        assert too_soon.status_code == 429

        clock.advance(seconds=60)
        assert client.post(
            "/api/v1/auth/register/resend", json={"email": "limited@example.com"}
        ).status_code == 202
        assert [message[1] for message in mailer.messages] == ["111111", "222222"]

        for _ in range(5):
            wrong = client.post(
                "/api/v1/auth/register/verify",
                json={"email": "limited@example.com", "code": "000000"},
            )
            assert wrong.status_code == 400
        correct_after_limit = client.post(
            "/api/v1/auth/register/verify",
            json={"email": "limited@example.com", "code": "222222"},
        )
        assert correct_after_limit.status_code == 400
        assert correct_after_limit.json()["detail"] == "驗證碼已失效"

        clock.advance(minutes=10, seconds=1)
        expired = client.post(
            "/api/v1/auth/register/verify",
            json={"email": "limited@example.com", "code": "222222"},
        )
        assert expired.status_code == 400
