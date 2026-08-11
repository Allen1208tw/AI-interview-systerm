import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")

from app.auth.models import (
    SharedOpenAIKeyAuditEvent,
    SharedOpenAIKeyConfiguration,
)
from app.auth.openai_key_validation import openai_key_validator
from app.main import create_app


class AcceptingMailer:
    def send_code(self, recipient: str, code: str, smtp_settings: object) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: object) -> None:
        del recipient, smtp_settings


def _app(*, validator=lambda _key: None):
    return create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=AcceptingMailer(),
        now=lambda: datetime(2026, 8, 9, 12, 0, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
        settings_encryption_key="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        shared_openai_key_validator=validator,
    )


def _login(client: TestClient) -> None:
    assert client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "Owner-password-123"},
    ).status_code == 200


def test_owner_can_test_save_replace_and_delete_key_without_exposing_it() -> None:
    tested: list[str] = []
    app = _app(validator=tested.append)
    first_key = "sk-proj-first-secret"
    replacement_key = "sk-proj-replacement-secret"
    with TestClient(app, base_url="https://testserver") as client:
        _login(client)
        test = client.post(
            "/api/v1/admin/openai-key/test",
            json={"current_password": "Owner-password-123", "api_key": first_key},
        )
        assert test.status_code == 204
        assert client.get("/api/v1/admin/openai-key").json()["configured"] is False

        saved = client.put(
            "/api/v1/admin/openai-key",
            json={"current_password": "Owner-password-123", "api_key": first_key},
        )
        assert saved.status_code == 200
        assert saved.json()["configured"] is True
        assert saved.json()["last_test_succeeded"] is True
        assert saved.json()["last_tested_at"] == "2026-08-09T12:00:00"
        assert saved.json()["key_fingerprint"].startswith("sha256:")
        assert first_key not in saved.text

        replaced = client.put(
            "/api/v1/admin/openai-key",
            json={"current_password": "Owner-password-123", "api_key": replacement_key},
        )
        assert replaced.status_code == 200
        assert replacement_key not in replaced.text
        assert tested == [first_key, first_key, replacement_key]

        assert client.request(
            "DELETE",
            "/api/v1/admin/openai-key",
            json={"current_password": "Owner-password-123"},
        ).status_code == 204
        assert client.get("/api/v1/admin/openai-key").json()["configured"] is False
        with app.state.auth_service.sessions() as db:
            assert db.get(SharedOpenAIKeyConfiguration, 1) is None
            events = db.scalars(select(SharedOpenAIKeyAuditEvent)).all()
    assert [(event.action, event.outcome) for event in events] == [
        ("test", "succeeded"),
        ("configure", "succeeded"),
        ("configure", "succeeded"),
        ("delete", "succeeded"),
    ]


def test_failed_validation_keeps_existing_configuration_and_records_no_secret() -> None:
    def validator(key: str) -> None:
        if key == "sk-proj-bad-key":
            raise RuntimeError("provider rejected key")

    app = _app(validator=validator)
    with TestClient(app, base_url="https://testserver") as client:
        _login(client)
        assert client.put(
            "/api/v1/admin/openai-key",
            json={"current_password": "Owner-password-123", "api_key": "sk-proj-good-key"},
        ).status_code == 200
        failed = client.put(
            "/api/v1/admin/openai-key",
            json={"current_password": "Owner-password-123", "api_key": "sk-proj-bad-key"},
        )
        assert failed.status_code == 502
        assert "sk-proj-bad-key" not in failed.text
        with app.state.auth_service.sessions() as db:
            config = db.get(SharedOpenAIKeyConfiguration, 1)
            events = db.scalars(select(SharedOpenAIKeyAuditEvent)).all()
    assert config is not None and "sk-proj-good-key" not in config.ciphertext
    assert events[-1].action == "configure"
    assert events[-1].outcome == "validation_fail"


def test_openai_key_actions_require_owner_reauthentication() -> None:
    app = _app()
    with TestClient(app, base_url="https://testserver") as client:
        _login(client)
        response = client.put(
            "/api/v1/admin/openai-key",
            json={"current_password": "wrong", "api_key": "sk-proj-secret"},
        )
    assert response.status_code == 403
    assert "sk-proj-secret" not in response.text


def test_key_validation_uses_low_cost_non_persistent_responses_request() -> None:
    requests = []

    @contextmanager
    def opener(request, *, timeout: int):
        requests.append((request, timeout))

        class Response:
            def read(self) -> bytes:
                return b'{"id":"resp_test"}'

        yield Response()

    openai_key_validator(model="gpt-4.1-mini", opener=opener)("sk-proj-secret")

    request, timeout = requests[0]
    assert timeout == 20
    assert request.get_header("Authorization") == "Bearer sk-proj-secret"
    assert json.loads(request.data) == {
        "model": "gpt-4.1-mini",
        "input": "Reply with OK.",
        "max_output_tokens": 16,
        "store": False,
    }
