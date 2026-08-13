from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, Field

from app.auth.service import AuthService
from app.documents.parser import parse_content
from app.documents.service import DocumentError, DocumentService


class DocumentCreateRequest(BaseModel):
    kind: str = Field(pattern="^(resume|job)$")
    raw_text: str | None = Field(default=None, max_length=200_000)
    # 8 MiB decoded input plus Base64 overhead. Caddy also enforces a whole-body cap.
    content_base64: str | None = Field(default=None, max_length=11_184_812)
    source_type: str = Field(default="text", pattern="^(text|pdf|docx)$")
    filename: str | None = Field(default=None, max_length=255)
    source_uri: str | None = Field(default=None, max_length=2048)


def create_documents_router(provider: Callable[[], AuthService]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/documents", tags=["documents"])

    def service() -> DocumentService:
        return DocumentService(provider(), lambda: provider().now())

    def error(exc: DocumentError) -> HTTPException:
        return HTTPException(exc.status_code, detail=exc.detail)

    @router.post("/versions")
    def create(
        payload: DocumentCreateRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            values = payload.model_dump()
            text, confidence = parse_content(
                values.pop("source_type"), values.pop("raw_text"), values.pop("content_base64")
            )
            return service().create_version(
                session,
                **values,
                raw_text=text,
                source_type=payload.source_type,
                confidence=confidence,
            )
        except DocumentError as exc:
            raise error(exc) from exc

    @router.get("/{kind}/versions")
    def list_versions(
        kind: str, session: str | None = Cookie(default=None)
    ) -> list[dict[str, object]]:
        try:
            return service().list_versions(session, kind)
        except DocumentError as exc:
            raise error(exc) from exc

    @router.post("/versions/{version_id}/confirm")
    def confirm(version_id: int, session: str | None = Cookie(default=None)) -> dict[str, object]:
        try:
            return service().confirm(session, version_id)
        except DocumentError as exc:
            raise error(exc) from exc

    @router.delete("/versions/{version_id}", status_code=204)
    def delete(version_id: int, session: str | None = Cookie(default=None)) -> None:
        try:
            service().delete_version(session, version_id)
        except DocumentError as exc:
            raise error(exc) from exc

    @router.post("/versions/{version_id}/reparse")
    def reparse(version_id: int, session: str | None = Cookie(default=None)) -> dict[str, object]:
        try:
            return service().reparse(session, version_id)
        except DocumentError as exc:
            raise error(exc) from exc

    return router
