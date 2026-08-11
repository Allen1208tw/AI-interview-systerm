from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, Field

from app.auth.openai_key_validation import OpenAIKeyValidator
from app.auth.service import AuthError, AuthService
from app.matches.service import MatchError, MatchService


class MemberStatusUpdate(BaseModel):
    status: Literal["active", "suspended"]


class SensitiveAction(BaseModel):
    current_password: str


class SharedOpenAIKeyUpdate(SensitiveAction):
    api_key: str = Field(min_length=1, max_length=512)


class MemberPasswordReset(SensitiveAction):
    new_password: str = Field(min_length=8, max_length=256)


def create_admin_router(
    provider: Callable[[], AuthService],
    *,
    shared_openai_key_validator: OpenAIKeyValidator | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

    def translate(error: AuthError) -> HTTPException:
        return HTTPException(status_code=error.status_code, detail=error.detail)

    def translate_match(error: MatchError) -> HTTPException:
        return HTTPException(status_code=error.status_code, detail=error.detail)

    def matches() -> MatchService:
        auth = provider()
        return MatchService(auth, auth.now)

    def require_key_validator() -> OpenAIKeyValidator:
        if shared_openai_key_validator is None:
            raise AuthError(503, "OpenAI Key 驗證服務尚未設定")
        return shared_openai_key_validator

    @router.get("/openai-key")
    def shared_openai_key_status(
        session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        try:
            return provider().shared_openai_key_status(session)
        except AuthError as error:
            raise translate(error) from error

    @router.post("/openai-key/test", status_code=204)
    def test_shared_openai_key(
        payload: SharedOpenAIKeyUpdate,
        session: str | None = Cookie(default=None),
    ) -> None:
        try:
            provider().test_shared_openai_key(
                session,
                payload.current_password,
                payload.api_key,
                validate=require_key_validator(),
            )
        except AuthError as error:
            raise translate(error) from error

    @router.put("/openai-key")
    def configure_shared_openai_key(
        payload: SharedOpenAIKeyUpdate,
        session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        try:
            return provider().configure_shared_openai_key(
                session,
                payload.current_password,
                payload.api_key,
                validate=require_key_validator(),
            )
        except AuthError as error:
            raise translate(error) from error

    @router.delete("/openai-key", status_code=204)
    def delete_shared_openai_key(
        payload: SensitiveAction,
        session: str | None = Cookie(default=None),
    ) -> None:
        try:
            provider().delete_shared_openai_key(session, payload.current_password)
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

    @router.put("/members/{user_id}/password", status_code=204)
    def reset_member_password(
        user_id: int,
        payload: MemberPasswordReset,
        session: str | None = Cookie(default=None),
    ) -> None:
        try:
            provider().reset_member_password(
                session, user_id, payload.current_password, payload.new_password
            )
        except AuthError as error:
            raise translate(error) from error

    @router.delete("/members/{user_id}", status_code=204)
    def delete_member_account(
        user_id: int,
        payload: SensitiveAction,
        session: str | None = Cookie(default=None),
    ) -> None:
        try:
            provider().delete_member_account(
                session,
                user_id,
                payload.current_password,
            )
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
