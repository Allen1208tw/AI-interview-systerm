from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field

from app.auth.service import AuthError, AuthService


class RegistrationRequest(BaseModel):
    email: EmailStr
    password: str


class VerificationRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class EmailRequest(BaseModel):
    email: EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class PasswordResetRequest(VerificationRequest):
    new_password: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str


class CurrentPasswordRequest(BaseModel):
    current_password: str


def create_auth_router(provider: Callable[[], AuthService]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

    def translate_error(error: AuthError) -> HTTPException:
        return HTTPException(status_code=error.status_code, detail=error.detail)

    def source_ip(request: Request) -> str:
        forwarded = request.headers.get("x-real-ip")
        if forwarded:
            return forwarded.strip()
        return request.client.host if request.client is not None else "unknown"

    @router.post("/register/request", status_code=202)
    def request_registration(payload: RegistrationRequest, request: Request) -> dict[str, str]:
        try:
            provider().request_registration(
                str(payload.email), payload.password, source_ip(request)
            )
        except AuthError as error:
            raise translate_error(error) from error
        return {"message": "驗證碼已寄出"}

    @router.post("/register/verify")
    def verify_registration(payload: VerificationRequest) -> dict[str, str]:
        try:
            provider().verify_registration(str(payload.email), payload.code)
        except AuthError as error:
            raise translate_error(error) from error
        return {"message": "電子郵件驗證完成"}

    @router.post("/register/resend", status_code=202)
    def resend_registration(payload: EmailRequest, request: Request) -> dict[str, str]:
        try:
            provider().resend_registration(str(payload.email), source_ip(request))
        except AuthError as error:
            raise translate_error(error) from error
        return {"message": "驗證碼已重新寄出"}

    @router.post("/login")
    def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, str]:
        try:
            user, token = provider().login(str(payload.email), payload.password)
        except AuthError as error:
            raise translate_error(error) from error
        response.set_cookie(
            "session",
            token,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
            path="/",
        )
        return {"email": user.email, "role": user.role, "status": user.status}

    @router.get("/me")
    def me(session: str | None = Cookie(default=None)) -> dict[str, str]:
        try:
            user = provider().authenticate(session)
        except AuthError as error:
            raise translate_error(error) from error
        return {"email": user.email, "role": user.role, "status": user.status}

    @router.post("/logout", status_code=204)
    def logout(response: Response, session: str | None = Cookie(default=None)) -> None:
        provider().logout(session)
        response.delete_cookie("session", path="/")

    @router.post("/password/forgot", status_code=202)
    def forgot_password(payload: EmailRequest, request: Request) -> dict[str, str]:
        try:
            provider().request_password_reset(str(payload.email), source_ip(request))
        except AuthError as error:
            raise translate_error(error) from error
        return {"message": "若帳號存在，驗證碼將寄到該信箱"}

    @router.post("/password/reset")
    def reset_password(payload: PasswordResetRequest) -> dict[str, str]:
        try:
            provider().reset_password(
                str(payload.email), payload.code, payload.new_password
            )
        except AuthError as error:
            raise translate_error(error) from error
        return {"message": "密碼已重設，請重新登入"}

    @router.post("/password/change")
    def change_password(
        payload: PasswordChangeRequest,
        session: str | None = Cookie(default=None),
    ) -> dict[str, str]:
        try:
            provider().change_password(
                session, payload.current_password, payload.new_password
            )
        except AuthError as error:
            raise translate_error(error) from error
        return {"message": "密碼已變更，所有裝置需要重新登入"}

    @router.post("/sessions/revoke-all", status_code=204)
    def revoke_all_sessions(
        payload: CurrentPasswordRequest,
        response: Response,
        session: str | None = Cookie(default=None),
    ) -> None:
        try:
            provider().revoke_all_sessions(session, payload.current_password)
        except AuthError as error:
            raise translate_error(error) from error
        response.delete_cookie("session", path="/")

    return router
