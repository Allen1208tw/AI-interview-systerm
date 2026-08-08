from collections.abc import Mapping
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.main import create_app


class ConfigurableMailer:
    def __init__(self) -> None:
        self.fail = False
        self.sent_to: list[str] = []

    def send_code(
        self, recipient: str, code: str, smtp_settings: Mapping[str, object]
    ) -> None:
        if self.fail:
            raise OSError("SMTP authentication failed with secret-password")
        self.sent_to.append(recipient)

    def send_test(self, recipient: str, smtp_settings: Mapping[str, object]) -> None:
        self.send_code(recipient, "test", smtp_settings)


def test_only_reauthenticated_owner_can_configure_smtp_without_reading_secret() -> None:
    mailer = ConfigurableMailer()
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        settings_encryption_key="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    )
    with TestClient(app, base_url="https://testserver") as owner:
        owner.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        )
        wrong_password = owner.put(
            "/api/v1/admin/smtp",
            json={
                "current_password": "wrong-password",
                "host": "smtp.example.com",
                "port": 587,
                "username": "mailer@example.com",
                "password": "secret-password",
                "sender_email": "mailer@example.com",
                "use_tls": True,
            },
        )
        assert wrong_password.status_code == 403

        configured = owner.put(
            "/api/v1/admin/smtp",
            json={
                "current_password": "Owner-password-123",
                "host": "smtp.example.com",
                "port": 587,
                "username": "mailer@example.com",
                "password": "secret-password",
                "sender_email": "mailer@example.com",
                "use_tls": True,
            },
        )
        assert configured.status_code == 200
        assert mailer.sent_to == ["owner@example.com"]
        visible = owner.get("/api/v1/admin/smtp")
        assert visible.status_code == 200
        assert visible.json() == {
            "configured": True,
            "host": "smtp.example.com",
            "port": 587,
            "username": "mailer@example.com",
            "sender_email": "mailer@example.com",
            "use_tls": True,
            "has_password": True,
            "last_test_succeeded": True,
        }
        assert "secret-password" not in visible.text

        deleted = owner.request(
            "DELETE",
            "/api/v1/admin/smtp",
            json={"current_password": "Owner-password-123"},
        )
        assert deleted.status_code == 204
        assert owner.get("/api/v1/admin/smtp").json()["configured"] is False
        assert owner.post(
            "/api/v1/auth/register/request",
            json={"email": "new@example.com", "password": "Member-password-123"},
        ).status_code == 503


def test_smtp_failure_pauses_registration_but_existing_login_still_works() -> None:
    mailer = ConfigurableMailer()
    mailer.fail = True
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        settings_encryption_key="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    )
    with TestClient(app, base_url="https://testserver") as owner:
        login = owner.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        )
        assert login.status_code == 200
        failed = owner.put(
            "/api/v1/admin/smtp",
            json={
                "current_password": "Owner-password-123",
                "host": "smtp.example.com",
                "port": 587,
                "username": "mailer@example.com",
                "password": "secret-password",
                "sender_email": "mailer@example.com",
                "use_tls": True,
            },
        )
        assert failed.status_code == 502
        assert "secret-password" not in failed.text
        assert owner.get("/api/v1/auth/me").status_code == 200
        registration = owner.post(
            "/api/v1/auth/register/request",
            json={"email": "new@example.com", "password": "Member-password-123"},
        )
        assert registration.status_code == 503


def test_owner_can_suspend_member_without_private_content_fields() -> None:
    mailer = ConfigurableMailer()
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=mailer,
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        verification_code=lambda: "123456",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
    )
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
        assert client.get("/api/v1/admin/members").status_code == 403
        member_session = client.cookies.get("session")

        client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        )
        listed = client.get("/api/v1/admin/members")
        assert listed.status_code == 200
        member_row = next(row for row in listed.json() if row["role"] == "member")
        assert set(member_row) == {"id", "email", "role", "status"}
        assert client.patch(
            f"/api/v1/admin/members/{member_row['id']}", json={"status": "suspended"}
        ).status_code == 200

        assert member_session is not None
        client.cookies.set("session", member_session)
        assert client.get("/api/v1/auth/me").status_code == 401
