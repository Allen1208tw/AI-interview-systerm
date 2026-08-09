from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, EmailStr, Field

from app.auth.service import AuthError, AuthService
from app.matches.service import MatchError, MatchService


class SmtpUpdate(BaseModel):
    current_password: str
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535)
    username: str
    password: str = Field(min_length=1)
    sender_email: EmailStr
    use_tls: bool = True


class MemberStatusUpdate(BaseModel):
    status: Literal["active", "suspended"]


class SensitiveAction(BaseModel):
    current_password: str


def create_admin_router(provider: Callable[[], AuthService]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

    def translate(error: AuthError) -> HTTPException:
        return HTTPException(status_code=error.status_code, detail=error.detail)

    def translate_match(error: MatchError) -> HTTPException:
        return HTTPException(status_code=error.status_code, detail=error.detail)

    def matches() -> MatchService:
        auth = provider()
        return MatchService(auth, auth.now)

    @router.get("/smtp")
    def smtp_status(session: str | None = Cookie(default=None)) -> dict[str, object]:
        try:
            return provider().smtp_status(session)
        except AuthError as error:
            raise translate(error) from error

    @router.put("/smtp")
    def update_smtp(
        payload: SmtpUpdate, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return provider().configure_smtp(
                session,
                payload.current_password,
                host=payload.host,
                port=payload.port,
                username=payload.username,
                password=payload.password,
                sender_email=str(payload.sender_email),
                use_tls=payload.use_tls,
            )
        except AuthError as error:
            raise translate(error) from error

    @router.delete("/smtp", status_code=204)
    def delete_smtp(
        payload: SensitiveAction,
        session: str | None = Cookie(default=None),
    ) -> None:
        try:
            provider().delete_smtp(session, payload.current_password)
        except AuthError as error:
            raise translate(error) from error

    @router.get("/members")
    def members(session: str | None = Cookie(default=None)) -> list[dict[str, object]]:
        try:
            return provider().list_members(session)
        except AuthError as error:
            raise translate(error) from error

    @router.patch("/members/{user_id}")
    def update_member(
        user_id: int,
        payload: MemberStatusUpdate,
        session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        try:
            return provider().set_member_status(session, user_id, payload.status)
        except AuthError as error:
            raise translate(error) from error

    @router.get("/match-results/{result_id}/summary")
    def match_result_summary(
        result_id: int, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return matches().get_administrator_summary(session, result_id)
        except MatchError as error:
            raise translate_match(error) from error

    @router.get("/match-summary-audit-events")
    def match_summary_audit_events(
        session: str | None = Cookie(default=None),
    ) -> list[dict[str, object]]:
        try:
            return matches().list_administrator_summary_audits(session)
        except MatchError as error:
            raise translate_match(error) from error

    return router
