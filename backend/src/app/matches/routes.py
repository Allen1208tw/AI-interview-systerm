from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException, status
from pydantic import BaseModel, Field

from app.auth.service import AuthService
from app.github.client import GitHubAppClient, UnconfiguredGitHubAppClient
from app.matches.evidence import RepositoryEvidenceService, RepositorySelection
from app.matches.preflight import Extractor, PreflightError
from app.matches.service import (
    AnalysisJobDraft,
    MatchError,
    MatchResultDraft,
    MatchService,
)


class RepositorySelectionRequest(BaseModel):
    connection_id: int = Field(gt=0)
    branch: str | None = Field(default=None, max_length=255)
    paths: list[str] = Field(default_factory=list)


class MatchScopeRequest(BaseModel):
    resume_version_id: int = Field(gt=0)
    job_version_id: int = Field(gt=0)
    repositories: list[RepositorySelectionRequest] = Field(default_factory=list)


class MatchResultRequest(BaseModel):
    total_score: int = Field(ge=0, le=100)
    python_core_score: int = Field(ge=0, le=30)
    required_technology_score: int = Field(ge=0, le=45)
    practical_experience_score: int = Field(ge=0, le=25)
    conclusion: str = Field(min_length=1, max_length=32)
    summary: str = Field(max_length=10000)


class PreflightRequest(BaseModel):
    selected_job_id: int = Field(gt=0)


class AnalysisJobRequest(BaseModel):
    estimated_min_seconds: int = Field(ge=0)
    estimated_max_seconds: int = Field(ge=0)


def create_matches_router(
    provider: Callable[[], AuthService],
    github_client: GitHubAppClient | None = None,
    preflight_extractor: Extractor | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/matches", tags=["matches"])

    def service() -> MatchService:
        return MatchService(provider(), provider().now, preflight_extractor)

    def evidence() -> RepositoryEvidenceService:
        return RepositoryEvidenceService(provider(), github_client or UnconfiguredGitHubAppClient())

    def translate(error: MatchError) -> HTTPException:
        return HTTPException(error.status_code, detail=error.detail)

    def translate_preflight(error: PreflightError) -> HTTPException:
        return HTTPException(
            error.status_code, detail={"message": error.detail, "retryable": error.retryable}
        )

    @router.post("/scopes", status_code=status.HTTP_201_CREATED)
    def create_scope(
        payload: MatchScopeRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            preparation = evidence().prepare(
                session,
                [
                    RepositorySelection(
                        item.connection_id,
                        ref=item.branch,
                        additional_paths=tuple(item.paths),
                    )
                    for item in payload.repositories
                ],
            )
            if preparation.failures:
                raise MatchError(
                    409,
                    "Selected repositories must be readable before creating an analysis scope.",
                )
            return service().create_scope(
                session,
                resume_version_id=payload.resume_version_id,
                job_version_id=payload.job_version_id,
                repositories=list(preparation.snapshots),
            )
        except MatchError as error:
            raise translate(error) from error

    @router.get("/scopes/{scope_id}")
    def get_scope(scope_id: int, session: str | None = Cookie(default=None)) -> dict[str, object]:
        try:
            return service().get_scope(session, scope_id)
        except MatchError as error:
            raise translate(error) from error

    @router.post("/scopes/{scope_id}/preflight", status_code=status.HTTP_201_CREATED)
    def preflight_selected_job(
        scope_id: int,
        payload: PreflightRequest,
        session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        try:
            return service().preflight_selected_job(session, scope_id, payload.selected_job_id)
        except PreflightError as error:
            raise translate_preflight(error) from error
        except MatchError as error:
            raise translate(error) from error

    @router.get("/scopes/{scope_id}/preflight")
    def get_preflight(
        scope_id: int, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().get_preflight(session, scope_id)
        except MatchError as error:
            raise translate(error) from error

    @router.post("/scopes/{scope_id}/results", status_code=status.HTTP_201_CREATED)
    def create_result(
        scope_id: int,
        payload: MatchResultRequest,
        session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        try:
            return service().save_result(
                session,
                scope_id,
                MatchResultDraft(**payload.model_dump()),
            )
        except MatchError as error:
            raise translate(error) from error

    @router.get("/scopes/{scope_id}/analysis-estimate")
    def analysis_estimate(
        scope_id: int, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().estimate_analysis(session, scope_id)
        except MatchError as error:
            raise translate(error) from error

    @router.post("/scopes/{scope_id}/analysis-jobs", status_code=status.HTTP_201_CREATED)
    def queue_analysis(
        scope_id: int,
        payload: AnalysisJobRequest,
        session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        try:
            return service().queue_analysis(
                session, scope_id, AnalysisJobDraft(**payload.model_dump())
            )
        except MatchError as error:
            raise translate(error) from error

    @router.get("/analysis-jobs/{job_id}")
    def get_analysis_job(
        job_id: int, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().get_analysis_job(session, job_id)
        except MatchError as error:
            raise translate(error) from error

    @router.post("/analysis-jobs/{job_id}/cancel")
    def cancel_analysis(
        job_id: int, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().cancel_analysis(session, job_id)
        except MatchError as error:
            raise translate(error) from error

    @router.post("/analysis-jobs/{job_id}/retry-repository")
    def retry_repository(
        job_id: int, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().retry_repository(session, job_id)
        except MatchError as error:
            raise translate(error) from error

    @router.post("/analysis-jobs/{job_id}/ignore-repository")
    def ignore_repository(
        job_id: int, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().ignore_repository(session, job_id)
        except MatchError as error:
            raise translate(error) from error

    @router.get("/results")
    def list_results(session: str | None = Cookie(default=None)) -> list[dict[str, object]]:
        try:
            return service().list_results(session)
        except MatchError as error:
            raise translate(error) from error

    @router.get("/results/{result_id}")
    def get_result(result_id: int, session: str | None = Cookie(default=None)) -> dict[str, object]:
        try:
            return service().get_result(session, result_id)
        except MatchError as error:
            raise translate(error) from error

    return router
