from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, Field

from app.auth.service import AuthService

from .provider import JobSearchProvider
from .service import JobSearchError, JobSearchService


class JobSearchRequest(BaseModel):
    keyword: str = Field(min_length=1, max_length=200)


def create_jobs_router(
    auth_provider: Callable[[], AuthService],
    job_provider: JobSearchProvider,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])

    @router.post("/search")
    def search(
        payload: JobSearchRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            results = JobSearchService(auth_provider(), job_provider).search(
                session, payload.keyword
            )
        except JobSearchError as error:
            raise HTTPException(error.status_code, detail=error.detail) from error
        return {
            "keyword": payload.keyword.strip(),
            "results": [item.serialise() for item in results],
        }

    return router
