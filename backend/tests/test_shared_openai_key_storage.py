from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


class AcceptingMailer:
    def send_code(
        self, recipient: str, code: str, smtp_settings: Mapping[str, object]
    ) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: Mapping[str, object]) -> None:
        del recipient, smtp_settings


def _app(database_url: str):
    return create_app(
        auth_database_url=database_url,
        mailer=AcceptingMailer(),
        now=lambda: datetime(2026, 8, 9, 12, 0, tzinfo=UTC),
        verification_code=lambda: "123456",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
        shared_openai_key_validator=lambda _key: None,
        settings_encryption_key="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    )


def test_only_owner_can_read_shared_openai_key_status_without_secret() -> None:
    app = _app("sqlite+pysqlite:///:memory:")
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
        assert client.get("/api/v1/admin/openai-key").status_code == 403

        client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        )
        response = client.get("/api/v1/admin/openai-key")

    assert response.status_code == 200
    assert response.json() == {
        "configured": False,
        "key_fingerprint": None,
        "last_test_succeeded": False,
        "last_tested_at": None,
        "updated_at": None,
    }


def test_shared_openai_key_is_encrypted_at_rest_and_only_fingerprint_is_exposed() -> None:
    database_path = Path(__file__).with_name("shared-openai-key-test.db")
    database_path.unlink(missing_ok=True)
    secret = "sk-proj-never-store-this-plaintext"
    app = _app(f"sqlite+pysqlite:///{database_path.as_posix()}")
    with TestClient(app, base_url="https://testserver") as client:
        client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        )
        configured = client.put(
            "/api/v1/admin/openai-key",
            json={"current_password": "Owner-password-123", "api_key": secret},
        )
        assert configured.status_code == 200
        response = client.get("/api/v1/admin/openai-key")

    assert response.status_code == 200
    assert response.json()["configured"] is True
    assert response.json()["key_fingerprint"].startswith("sha256:")
    assert secret not in response.text
    assert secret.encode() not in database_path.read_bytes()
    database_path.unlink(missing_ok=True)
