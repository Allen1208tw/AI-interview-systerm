from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel

from app.auth.service import AuthError, AuthService
from app.backups.service import BackupService


class SensitiveBackupAction(BaseModel):
    current_password: str


def create_backup_router(
    provider: Callable[[], AuthService], backup_directory: str
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/admin/backups", tags=["backups"])

    def service() -> BackupService:
        return BackupService(provider(), backup_directory)

    def translate(error: AuthError) -> HTTPException:
        return HTTPException(status_code=error.status_code, detail=error.detail)

    @router.get("")
    def list_backups(session: str | None = Cookie(default=None)) -> list[dict[str, object]]:
        try:
            return service().list_backups(session)
        except AuthError as error:
            raise translate(error) from error

    @router.post("")
    def create_backup(
        payload: SensitiveBackupAction,
        session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        try:
            return service().create_manual_backup(session, payload.current_password)
        except AuthError as error:
            raise translate(error) from error

    @router.post("/{backup_id}/restore")
    def restore_backup(
        backup_id: int,
        payload: SensitiveBackupAction,
        session: str | None = Cookie(default=None),
    ) -> dict[str, str]:
        try:
            service().restore(backup_id, session, payload.current_password)
            return {"message": "備份已還原"}
        except AuthError as error:
            raise translate(error) from error

    return router
