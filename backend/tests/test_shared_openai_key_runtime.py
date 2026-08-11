from datetime import UTC, datetime
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.auth.models import SharedOpenAIKeyConfiguration
from app.auth.service import AuthService
from app.auth.shared_openai_key import SharedOpenAIKeyUnavailable


class AcceptingMailer:
    def send_code(self, recipient: str, code: str, smtp_settings: object) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: object) -> None:
        del recipient, smtp_settings


def _service(database_url: str, encryption_key: str) -> AuthService:
    return AuthService(
        database_url,
        mailer=AcceptingMailer(),
        now=lambda: datetime(2026, 8, 10, 12, 0, tzinfo=UTC),
        verification_code=lambda: "123456",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
        settings_encryption_key=encryption_key,
    )


def _configure(service: AuthService, value: str = "sk-proj-shared-key") -> None:
    _owner, token = service.login("owner@example.com", "Owner-password-123")
    service.configure_shared_openai_key(
        token,
        "Owner-password-123",
        value,
        validate=lambda _key: None,
    )


def test_ciphertext_is_the_only_persisted_key_material() -> None:
    encryption_key = Fernet.generate_key().decode()
    service = _service("sqlite+pysqlite:///:memory:", encryption_key)

    _configure(service)

    with service.sessions() as db:
        config = db.get(SharedOpenAIKeyConfiguration, 1)
    assert config is not None
    assert config.ciphertext != "sk-proj-shared-key"
    assert service.shared_openai_key_for_runtime() == "sk-proj-shared-key"


def test_wrong_server_key_cannot_recover_saved_shared_key() -> None:
    database = Path(__file__).with_name("shared-openai-key-wrong-server-key.db")
    database.unlink(missing_ok=True)
    database_url = f"sqlite+pysqlite:///{database.as_posix()}"
    writer = _service(database_url, Fernet.generate_key().decode())
    _configure(writer)
    reader = _service(database_url, Fernet.generate_key().decode())

    with pytest.raises(SharedOpenAIKeyUnavailable, match="unavailable"):
        reader.shared_openai_key_for_runtime()
    reader.close()
    writer.close()
    database.unlink(missing_ok=True)


def test_missing_or_invalid_server_key_fails_closed() -> None:
    service = _service("sqlite+pysqlite:///:memory:", "")

    with pytest.raises(SharedOpenAIKeyUnavailable, match="unavailable"):
        service.shared_openai_key_for_runtime()


def test_key_configuration_has_no_host_specific_runtime_dependency() -> None:
    encryption_key = Fernet.generate_key().decode()
    service = _service("sqlite+pysqlite:///:memory:", encryption_key)

    _configure(service)

    assert service.shared_openai_key_for_runtime() == "sk-proj-shared-key"
