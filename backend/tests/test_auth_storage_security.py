from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


class AcceptingMailer:
    def send_code(
        self, recipient: str, code: str, smtp_settings: Mapping[str, object]
    ) -> None:
        return None

    def send_test(self, recipient: str, smtp_settings: Mapping[str, object]) -> None:
        return None


def test_database_never_contains_plaintext_password_code_or_smtp_secret() -> None:
    database_path = Path(__file__).with_name("auth-storage-test.db")
    database_path.unlink(missing_ok=True)
    app = create_app(
        auth_database_url=f"sqlite+pysqlite:///{database_path.as_posix()}",
        mailer=AcceptingMailer(),
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        verification_code=lambda: "482913",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
        settings_encryption_key="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    )
    with TestClient(app, base_url="https://testserver") as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        )
        client.put(
            "/api/v1/admin/smtp",
            json={
                "current_password": "Owner-password-123",
                "host": "smtp.example.com",
                "port": 587,
                "username": "mailer@example.com",
                "password": "smtp-secret-password",
                "sender_email": "mailer@example.com",
                "use_tls": True,
            },
        )

    stored = database_path.read_bytes()
    assert b"Member-password-123" not in stored
    assert b"Owner-password-123" not in stored
    assert b"482913" not in stored
    assert b"smtp-secret-password" not in stored
    database_path.unlink(missing_ok=True)
