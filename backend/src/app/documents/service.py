import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.auth.models import User
from app.auth.service import AuthError, AuthService
from app.documents.models import DocumentKind, DocumentVersion, SourceSnapshot


class DocumentError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class DocumentService:
    def __init__(self, auth: AuthService, now: Callable[[], datetime]) -> None:
        self.auth = auth
        def normalised_now() -> datetime:
            value = now()
            return value if value.tzinfo is None else value.astimezone(UTC).replace(tzinfo=None)

        self.now = normalised_now

    def _user(self, token: str | None) -> User:
        try:
            return self.auth.authenticate(token)
        except AuthError as error:
            raise DocumentError(error.status_code, error.detail) from error

    def create_version(
        self,
        token: str | None,
        *,
        kind: str,
        raw_text: str,
        source_type: str,
        filename: str | None = None,
        source_uri: str | None = None,
        confidence: int = 100,
    ) -> dict[str, object]:
        if kind not in (DocumentKind.RESUME, DocumentKind.JOB):
            raise DocumentError(422, "文件類型不受支援")
        if not raw_text.strip():
            raise DocumentError(422, "文件內容不可為空")
        user = self._user(token)
        digest = _hash(raw_text)
        now = self.now()
        with self.auth.sessions.begin() as db:
            latest = db.scalar(
                select(func.max(DocumentVersion.version)).where(
                    DocumentVersion.user_id == user.id, DocumentVersion.kind == kind
                )
            ) or 0
            snapshot = SourceSnapshot(
                user_id=user.id,
                kind=kind,
                source_type=source_type,
                filename=filename,
                source_uri=source_uri,
                raw_text=raw_text,
                content_hash=digest,
                created_at=now,
            )
            db.add(snapshot)
            db.flush()
            version = DocumentVersion(
                user_id=user.id,
                kind=kind,
                version=latest + 1,
                source_snapshot_id=snapshot.id,
                parsed_text=raw_text,
                parsed_structure=json.dumps({"text": raw_text}, ensure_ascii=False),
                content_hash=digest,
                confidence=confidence,
                created_at=now,
            )
            db.add(version)
            db.flush()
            return self._serialise(version)

    def delete_version(self, token: str | None, version_id: int) -> None:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            version = db.scalar(
                select(DocumentVersion).where(
                    DocumentVersion.id == version_id, DocumentVersion.user_id == user.id
                )
            )
            if version is None:
                raise DocumentError(404, "找不到文件版本")
            snapshot = db.get(SourceSnapshot, version.source_snapshot_id)
            db.delete(version)
            if snapshot is not None:
                db.delete(snapshot)

    def reparse(self, token: str | None, version_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions() as db:
            version = db.scalar(
                select(DocumentVersion).where(
                    DocumentVersion.id == version_id, DocumentVersion.user_id == user.id
                )
            )
            if version is None:
                raise DocumentError(404, "找不到文件版本")
            snapshot = db.get(SourceSnapshot, version.source_snapshot_id)
            if snapshot is None:
                raise DocumentError(409, "找不到原始來源快照")
            kind = snapshot.kind
            raw_text = snapshot.raw_text
            source_type = snapshot.source_type
            filename = snapshot.filename
            source_uri = snapshot.source_uri
            confidence = version.confidence
        return self.create_version(
            token,
            kind=kind,
            raw_text=raw_text,
            source_type=source_type,
            filename=filename,
            source_uri=source_uri,
            confidence=confidence,
        )

    def list_versions(self, token: str | None, kind: str) -> list[dict[str, object]]:
        user = self._user(token)
        if kind not in (DocumentKind.RESUME, DocumentKind.JOB):
            raise DocumentError(422, "文件類型不受支援")
        with self.auth.sessions() as db:
            versions = db.scalars(
                select(DocumentVersion)
                .where(DocumentVersion.user_id == user.id, DocumentVersion.kind == kind)
                .order_by(DocumentVersion.version.desc())
            ).all()
            return [self._serialise(version) for version in versions]

    def confirm(self, token: str | None, version_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            version = db.scalar(
                select(DocumentVersion).where(
                    DocumentVersion.id == version_id, DocumentVersion.user_id == user.id
                )
            )
            if version is None:
                raise DocumentError(404, "找不到文件版本")
            version.confirmed_at = self.now()
            return self._serialise(version)

    @staticmethod
    def _serialise(version: DocumentVersion) -> dict[str, object]:
        return {
            "id": version.id,
            "kind": version.kind,
            "version": version.version,
            "content_hash": version.content_hash,
            "parsed_text": version.parsed_text,
            "confidence": version.confidence,
            "needs_review": version.confidence < 100,
            "confirmed": version.confirmed_at is not None,
            "created_at": version.created_at.isoformat(),
        }
