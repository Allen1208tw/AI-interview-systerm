import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from cryptography.fernet import InvalidToken
from sqlalchemy import delete, select
from sqlalchemy.sql.schema import Table

from app.auth.models import Base, EncryptedBusinessBackup, User
from app.auth.security import verify_password
from app.auth.service import AuthError, AuthService
from app.documents import models as document_models  # noqa: F401
from app.interviews import models as interview_models  # noqa: F401
from app.jobs import models as job_models  # noqa: F401
from app.matches import models as match_models  # noqa: F401
from app.reports import models as report_models  # noqa: F401

SECURITY_TABLES = {
    "users",
    "verification_challenges",
    "sessions",
    "smtp_configuration",
    "shared_openai_key_configuration",
    "shared_openai_key_audit_events",
    "encrypted_business_backups",
    "rate_limit_events",
    "github_app_installations",
    "github_repository_connections",
    "github_app_authorization_states",
}
RETENTION = {"daily": 7, "weekly": 4, "shutdown": 7}


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return {"$datetime": value.isoformat()}
    if isinstance(value, date):
        return {"$date": value.isoformat()}
    if isinstance(value, bytes):
        return {"$bytes": value.hex()}
    return value


def _restore_value(value: Any) -> Any:
    if isinstance(value, dict) and set(value) == {"$datetime"}:
        return datetime.fromisoformat(value["$datetime"])
    if isinstance(value, dict) and set(value) == {"$date"}:
        return date.fromisoformat(value["$date"])
    if isinstance(value, dict) and set(value) == {"$bytes"}:
        return bytes.fromhex(value["$bytes"])
    return value


class BackupService:
    def __init__(self, auth: AuthService, backup_directory: str) -> None:
        self.auth = auth
        self.directory = Path(backup_directory)

    def _require_owner_password(self, token: str | None, password: str) -> None:
        owner = self.auth._require_owner(token)  # noqa: SLF001
        if not verify_password(password, owner.password_hash):
            raise AuthError(403, "目前密碼不正確")

    def _business_tables(self) -> list[Table]:
        return [
            table
            for table in Base.metadata.sorted_tables
            if table.name not in SECURITY_TABLES
        ]

    def _snapshot(self) -> dict[str, object]:
        tables: dict[str, list[dict[str, Any]]] = {}
        with self.auth.engine.connect() as connection:
            for table in self._business_tables():
                rows = connection.execute(select(table)).mappings().all()
                tables[table.name] = [
                    {key: _json_value(value) for key, value in row.items()}
                    for row in rows
                ]
        return {"version": 1, "created_at": self.auth.now().isoformat(), "tables": tables}

    def _create(self, kind: str) -> EncryptedBusinessBackup:
        if self.auth.fernet is None:
            raise AuthError(503, "備份加密金鑰無效")
        self.directory.mkdir(parents=True, exist_ok=True)
        created_at = self.auth.now()
        filename = (
            f"{kind}-{created_at.strftime('%Y%m%dT%H%M%S')}-{uuid4().hex[:8]}.backup"
        )
        plaintext = json.dumps(
            self._snapshot(), ensure_ascii=False, separators=(",", ":")
        ).encode()
        ciphertext = self.auth.fernet.encrypt(plaintext)
        path = self.directory / filename
        path.write_bytes(ciphertext)
        record = EncryptedBusinessBackup(
            kind=kind,
            filename=filename,
            sha256=hashlib.sha256(ciphertext).hexdigest(),
            created_at=created_at,
        )
        with self.auth.sessions.begin() as db:
            db.add(record)
        self._prune(kind)
        return record

    def _prune(self, kind: str) -> None:
        keep = RETENTION.get(kind)
        if keep is None:
            return
        with self.auth.sessions.begin() as db:
            records = db.scalars(
                select(EncryptedBusinessBackup)
                .where(EncryptedBusinessBackup.kind == kind)
                .order_by(
                    EncryptedBusinessBackup.created_at.desc(),
                    EncryptedBusinessBackup.id.desc(),
                )
            ).all()
            for record in records[keep:]:
                (self.directory / record.filename).unlink(missing_ok=True)
                db.delete(record)

    @staticmethod
    def _record(record: EncryptedBusinessBackup) -> dict[str, object]:
        return {
            "id": record.id,
            "kind": record.kind,
            "filename": record.filename,
            "sha256": record.sha256,
            "created_at": record.created_at.isoformat(),
        }

    def list_backups(self, token: str | None) -> list[dict[str, object]]:
        self.auth._require_owner(token)  # noqa: SLF001
        with self.auth.sessions() as db:
            records = db.scalars(
                select(EncryptedBusinessBackup).order_by(
                    EncryptedBusinessBackup.created_at.desc()
                )
            ).all()
            return [self._record(record) for record in records]

    def create_manual_backup(
        self, token: str | None, current_password: str
    ) -> dict[str, object]:
        self._require_owner_password(token, current_password)
        return self._record(self._create("manual"))

    def scheduled_backups(self) -> None:
        now = self.auth.now()
        with self.auth.sessions() as db:
            latest_daily = db.scalar(
                select(EncryptedBusinessBackup.created_at)
                .where(EncryptedBusinessBackup.kind == "daily")
                .order_by(EncryptedBusinessBackup.created_at.desc())
                .limit(1)
            )
            latest_weekly = db.scalar(
                select(EncryptedBusinessBackup.created_at)
                .where(EncryptedBusinessBackup.kind == "weekly")
                .order_by(EncryptedBusinessBackup.created_at.desc())
                .limit(1)
            )
        if latest_daily is None or latest_daily.date() != now.date():
            self._create("daily")
        if latest_weekly is None or latest_weekly.isocalendar()[:2] != now.isocalendar()[:2]:
            self._create("weekly")

    def create_shutdown_backup(self) -> None:
        self._create("shutdown")

    def restore(
        self, backup_id: int, token: str | None, current_password: str
    ) -> None:
        self._require_owner_password(token, current_password)
        if self.auth.fernet is None:
            raise AuthError(503, "備份加密金鑰無效")
        with self.auth.sessions() as db:
            record = db.get(EncryptedBusinessBackup, backup_id)
            if record is None:
                raise AuthError(404, "找不到備份")
            filename, expected_hash = record.filename, record.sha256
        path = self.directory / filename
        try:
            ciphertext = path.read_bytes()
        except OSError as error:
            raise AuthError(404, "找不到備份檔案") from error
        if hashlib.sha256(ciphertext).hexdigest() != expected_hash:
            raise AuthError(400, "備份檔案已損毀")
        try:
            payload = json.loads(self.auth.fernet.decrypt(ciphertext))
        except (InvalidToken, ValueError, json.JSONDecodeError) as error:
            raise AuthError(400, "備份檔案無法解密") from error
        snapshot: dict[str, list[dict[str, Any]]] = payload.get("tables", {})
        tables = self._business_tables()
        with self.auth.sessions() as db:
            active_user_ids = set(db.scalars(select(User.id)).all())
        included_ids: dict[str, set[Any]] = {}
        filtered: dict[str, list[dict[str, Any]]] = {}
        for table in tables:
            accepted: list[dict[str, Any]] = []
            for encoded in snapshot.get(table.name, []):
                row = {key: _restore_value(value) for key, value in encoded.items()}
                if "user_id" in row and row["user_id"] not in active_user_ids:
                    continue
                valid = True
                for foreign_key in table.foreign_keys:
                    parent = foreign_key.column.table.name
                    if parent in SECURITY_TABLES:
                        continue
                    value = row.get(foreign_key.parent.name)
                    if value is not None and value not in included_ids.get(parent, set()):
                        valid = False
                        break
                if valid:
                    accepted.append(row)
            filtered[table.name] = accepted
            primary_key = next(iter(table.primary_key.columns), None)
            included_ids[table.name] = (
                {row[primary_key.name] for row in accepted}
                if primary_key is not None
                else set()
            )
        with self.auth.engine.begin() as connection:
            for table in reversed(tables):
                connection.execute(delete(table))
            for table in tables:
                rows = filtered.get(table.name, [])
                if rows:
                    connection.execute(table.insert(), rows)
