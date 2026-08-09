from collections.abc import Callable
from typing import cast

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, Field

from app.auth.service import AuthError, AuthService
from app.github.client import GitHubAppClient
from app.matches.evidence import RepositoryEvidenceService, RepositorySelection
from app.matches.service import MatchError

from .provider import JobListing, JobSearchProvider
from .service import JobSearchError, JobSearchService, source_health, source_status_issues


class JobSearchRequest(BaseModel):
    keyword: str = Field(min_length=1, max_length=200)
    locations: list[str] = Field(default_factory=list, max_length=20)


class JobImportRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(min_length=1, max_length=2048)
    content: str = Field(min_length=1, max_length=100_000)
    experience: str = ""
    salary: str = ""


class JobSelectRequest(BaseModel):
    source: str = Field(min_length=1, max_length=32)
    external_id: str = Field(min_length=1, max_length=255)
    title: str = Field(min_length=1, max_length=300)
    company: str = ""
    location: str = ""
    experience: str = ""
    salary: str = ""
    summary: str = ""
    url: str = Field(min_length=1, max_length=2048)
    headcount: str = ""
    applicant_count: str = ""
    applicant_count_kind: str = "unavailable"


class JobDetailsRequest(BaseModel):
    jobs: list[JobSelectRequest] = Field(min_length=1, max_length=10)


class RepositoryRequest(BaseModel):
    connection_id: int = Field(gt=0)
    ref: str | None = Field(default=None, max_length=255)
    paths: list[str] = Field(default_factory=list, max_length=20)


class JobAnalyseRequest(BaseModel):
    selected_job_id: int | None = Field(default=None, gt=0)
    resume_version_id: int | None = Field(default=None, gt=0)
    repositories: list[RepositoryRequest] = Field(default_factory=list, max_length=20)


def create_jobs_router(
    auth_provider: Callable[[], AuthService],
    job_provider: JobSearchProvider,
    analyzer: Callable[[str, str], dict[str, object]] | None = None,
    github_client: GitHubAppClient | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])

    @router.post("/search")
    def search(
        payload: JobSearchRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            results = JobSearchService(auth_provider(), job_provider).search(
                session, payload.keyword, payload.locations
            )
        except JobSearchError as error:
            raise HTTPException(error.status_code, detail=error.detail) from error
        source_status = cast(dict[str, str], getattr(job_provider, "last_status", {}))
        return {
            "keyword": payload.keyword.strip(),
            "locations": payload.locations,
            "source_status": source_status,
            "source_health": source_health(source_status),
            "information_issues": source_status_issues(source_status),
            "results": [item.serialise() for item in results],
        }

    @router.post("/import")
    def import_job(
        payload: JobImportRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, str]:
        try:
            auth_provider().authenticate(session)
        except AuthError as error:
            raise HTTPException(401, detail="請先登入") from error
        return {
            "source": "pasted",
            "external_id": payload.url,
            "title": payload.title.strip(),
            "company": "",
            "location": "",
            "experience": payload.experience,
            "salary": payload.salary,
            "summary": payload.content.strip(),
            "url": payload.url,
        }

    @router.post("/select")
    def select(
        payload: JobSelectRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return JobSearchService(auth_provider(), job_provider).select(
                session, JobListing(**payload.model_dump())
            )
        except JobSearchError as error:
            raise HTTPException(error.status_code, detail=error.detail) from error

    @router.post("/details")
    def details(
        payload: JobDetailsRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            results = JobSearchService(auth_provider(), job_provider).details(
                session, [JobListing(**job.model_dump()) for job in payload.jobs]
            )
        except JobSearchError as error:
            raise HTTPException(error.status_code, detail=error.detail) from error
        return {"results": [item.serialise() for item in results]}

    @router.post("/analyze")
    def analyse(
        payload: JobAnalyseRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            repository_context = ""
            repository_trace: list[dict[str, object]] = []
            repository_warnings: list[str] = []
            if payload.repositories:
                if github_client is None:
                    raise JobSearchError(503, "GitHub 尚未設定")
                evidence_service = RepositoryEvidenceService(auth_provider(), github_client)
                try:
                    prepared_evidence = evidence_service.initial_analysis_evidence(
                        session,
                        [
                            RepositorySelection(
                                connection_id=item.connection_id,
                                ref=item.ref,
                                additional_paths=tuple(item.paths),
                            )
                            for item in payload.repositories
                        ],
                    )
                except MatchError as error:
                    raise JobSearchError(error.status_code, error.detail) from error
                repository_context = "\n\n".join(
                    item.analysis_text for item in prepared_evidence.evidence
                )
                repository_trace = [item.serialise() for item in prepared_evidence.evidence]
                repository_warnings = list(
                    dict.fromkeys(
                        failure.message for failure in prepared_evidence.failures
                    )
                )
            result = JobSearchService(auth_provider(), job_provider, analyzer).analyse(
                session,
                payload.selected_job_id,
                payload.resume_version_id,
                repository_context,
                repository_trace,
            )
            result["repository_warnings"] = repository_warnings
            return result
        except JobSearchError as error:
            raise HTTPException(error.status_code, detail=error.detail) from error

    return router
