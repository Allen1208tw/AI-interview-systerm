from datetime import UTC, datetime, timedelta
from pathlib import Path
from shutil import rmtree

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.models import (
    EncryptedBusinessBackup,
    SessionRecord,
    SharedOpenAIKeyConfiguration,
    User,
)
from app.auth.service import AuthService
from app.backups.service import BackupService
from app.documents.models import DocumentVersion, SourceSnapshot
from app.main import create_app


class SilentMailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        pass

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        pass


def _backup_directory() -> str:
    path = Path(".pytest-goal10-backups")
    rmtree(path, ignore_errors=True)
    return str(path)


def test_backup_and_restore_excludes_security_state_and_deleted_accounts() -> None:
    app = create_app(
        auth_database_url="sqlite:///:memory:",
        mailer=SilentMailer(),
        now=lambda: datetime(2026, 8, 10, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        settings_encryption_key=Fernet.generate_key().decode(),
        backup_directory=_backup_directory(),
    )
    with TestClient(app, base_url="https://testserver") as owner:
        assert (
            owner.post(
                "/api/v1/auth/login",
                json={"email": "owner@example.com", "password": "Owner-password-123"},
            ).status_code
            == 200
        )
        assert (
            owner.post(
                "/api/v1/auth/register/request",
                json={"email": "member@example.com", "password": "Member-password-123"},
            ).status_code
            == 201
        )
        auth = app.state.auth_service
        with auth.sessions.begin() as db:
            member = db.scalar(select(User).where(User.email == "member@example.com"))
            assert member is not None
            source = SourceSnapshot(
                user_id=member.id,
                kind="resume",
                source_type="text",
                filename=None,
                source_uri=None,
                raw_text="resume",
                content_hash="a" * 64,
                created_at=auth.now(),
            )
            db.add(source)
            db.flush()
            db.add(
                DocumentVersion(
                    user_id=member.id,
                    kind="resume",
                    version=1,
                    source_snapshot_id=source.id,
                    parsed_text="resume",
                    parsed_structure="{}",
                    content_hash="a" * 64,
                    confidence=100,
                    confirmed_at=auth.now(),
                    created_at=auth.now(),
                )
            )
            db.add(
                SharedOpenAIKeyConfiguration(
                    id=1,
                    ciphertext="secret-must-not-backup",
                    key_fingerprint="sha256:test",
                    last_test_succeeded=True,
                    last_tested_at=auth.now(),
                    updated_at=auth.now(),
                )
            )
        created = owner.post(
            "/api/v1/admin/backups", json={"current_password": "Owner-password-123"}
        )
        assert created.status_code == 200
        backup_id = created.json()["id"]

        # Delete the member after the snapshot, then replace the current key.
        member_id = auth.sessions().scalar(
            select(User.id).where(User.email == "member@example.com")
        )
        assert member_id is not None
        assert (
            owner.request(
                "DELETE",
                f"/api/v1/admin/members/{member_id}",
                json={"current_password": "Owner-password-123"},
            ).status_code
            == 204
        )
        with auth.sessions.begin() as db:
            key = db.get(SharedOpenAIKeyConfiguration, 1)
            assert key is not None
            key.ciphertext = "new-secret-remains-current"
        restored = owner.post(
            f"/api/v1/admin/backups/{backup_id}/restore",
            json={"current_password": "Owner-password-123"},
        )
        assert restored.status_code == 200
        with auth.sessions() as db:
            assert db.scalar(select(User).where(User.email == "member@example.com")) is None
            assert db.scalar(select(DocumentVersion)) is None
            key = db.get(SharedOpenAIKeyConfiguration, 1)
            assert key is not None and key.ciphertext == "new-secret-remains-current"
            assert db.scalar(select(SessionRecord)) is not None


def test_backup_requires_owner_reauthentication() -> None:
    app = create_app(
        auth_database_url="sqlite:///:memory:",
        mailer=SilentMailer(),
        now=lambda: datetime(2026, 8, 10, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        settings_encryption_key=Fernet.generate_key().decode(),
        backup_directory=_backup_directory(),
    )
    with TestClient(app, base_url="https://testserver") as owner:
        owner.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        )
        denied = owner.post("/api/v1/admin/backups", json={"current_password": "wrong-password"})
        assert denied.status_code == 403


def test_daily_weekly_and_shutdown_backup_retention_is_bounded() -> None:
    current = [datetime(2026, 8, 1, tzinfo=UTC)]
    auth = AuthService(
        "sqlite+pysqlite:///:memory:",
        SilentMailer(),
        lambda: current[0],
        lambda: "000000",
        ("owner@example.com", "Owner-password-123"),
        False,
        settings_encryption_key=Fernet.generate_key().decode(),
    )
    service = BackupService(auth, _backup_directory())

    for kind, amount in (("daily", 8), ("weekly", 5), ("shutdown", 8)):
        for _ in range(amount):
            service._create(kind)  # noqa: SLF001 - retention belongs to the creation contract.
            current[0] += timedelta(minutes=1)

    with auth.sessions() as db:
        counts = {
            kind: len(
                db.query(EncryptedBusinessBackup)
                .filter(EncryptedBusinessBackup.kind == kind)
                .all()
            )
            for kind in ("daily", "weekly", "shutdown")
        }
    assert counts == {"daily": 7, "weekly": 4, "shutdown": 7}
