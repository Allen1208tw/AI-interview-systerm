from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.auth.service import AuthService

from .service import ReportError, ReportService


class ReportCreateRequest(BaseModel):
    match_result_id: int = Field(gt=0)
    interview_session_id: int | None = Field(default=None, gt=0)


def create_reports_router(provider: Callable[[], AuthService]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/reports", tags=["reports"])

    def service() -> ReportService:
        return ReportService(provider(), provider().now)

    def translate(error: ReportError) -> HTTPException:
        return HTTPException(error.status_code, detail=error.detail)

    @router.post("", status_code=status.HTTP_201_CREATED)
    def create(
        payload: ReportCreateRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().create(session, payload.match_result_id, payload.interview_session_id)
        except ReportError as error:
            raise translate(error) from error

    @router.get("")
    def list_reports(session: str | None = Cookie(default=None)) -> list[dict[str, object]]:
        try:
            return service().list(session)
        except ReportError as error:
            raise translate(error) from error

    @router.get("/{report_id}")
    def get(report_id: int, session: str | None = Cookie(default=None)) -> dict[str, object]:
        try:
            return service().get(session, report_id)
        except ReportError as error:
            raise translate(error) from error

    @router.get("/{report_id}/comparison")
    def compare_latest(
        report_id: int, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().compare_latest(session, report_id)
        except ReportError as error:
            raise translate(error) from error

    @router.get("/{report_id}/pdf")
    def pdf(report_id: int, session: str | None = Cookie(default=None)) -> Response:
        try:
            content = service().pdf(session, report_id)
        except ReportError as error:
            raise translate(error) from error
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="report-{report_id}.pdf"'},
        )

    @router.get("/{report_id}/comparison/pdf")
    def comparison_pdf(report_id: int, session: str | None = Cookie(default=None)) -> Response:
        try:
            content = service().comparison_pdf(session, report_id)
        except ReportError as error:
            raise HTTPException(error.status_code, detail=error.detail) from error
        return Response(
            content=content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="report-comparison-{report_id}.pdf"'
            },
        )

    return router
