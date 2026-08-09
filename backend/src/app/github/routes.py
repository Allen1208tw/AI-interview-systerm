from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.auth.service import AuthService
from app.github.client import GitHubAppClient
from app.github.service import (
    GitHubConnectionError,
    GitHubConnectionService,
    InstallationCallback,
)


class GitHubAppCallbackRequest(BaseModel):
    state: str = Field(min_length=32, max_length=512)
    installation_id: int = Field(gt=0)


def create_github_router(
    provider: Callable[[], AuthService], client: GitHubAppClient
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/github", tags=["github"])

    def service() -> GitHubConnectionService:
        auth = provider()
        return GitHubConnectionService(auth, client, auth.now)

    def translate(error: GitHubConnectionError) -> HTTPException:
        return HTTPException(error.status_code, detail=error.detail)

    @router.post("/installations/authorize", status_code=status.HTTP_201_CREATED)
    def begin_installation(session: str | None = Cookie(default=None)) -> dict[str, object]:
        try:
            return service().begin_installation(session)
        except GitHubConnectionError as error:
            raise translate(error) from error

    @router.post("/installations/callback", status_code=status.HTTP_201_CREATED)
    def complete_installation(
        payload: GitHubAppCallbackRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().complete_installation(
                session, InstallationCallback(**payload.model_dump())
            )
        except GitHubConnectionError as error:
            raise translate(error) from error

    @router.get("/installations")
    def list_installations(session: str | None = Cookie(default=None)) -> list[dict[str, object]]:
        try:
            return service().list_installations(session)
        except GitHubConnectionError as error:
            raise translate(error) from error

    @router.get("/repositories")
    def list_repositories(session: str | None = Cookie(default=None)) -> list[dict[str, object]]:
        try:
            return service().list_repositories(session)
        except GitHubConnectionError as error:
            raise translate(error) from error

    @router.delete("/repositories/{repository_id}", status_code=status.HTTP_204_NO_CONTENT)
    def remove_repository(repository_id: int, session: str | None = Cookie(default=None)) -> None:
        try:
            service().remove_repository(session, repository_id)
        except GitHubConnectionError as error:
            raise translate(error) from error

    @router.delete("/installations/{installation_id}", status_code=status.HTTP_204_NO_CONTENT)
    def disconnect_installation(
        installation_id: int,
        delete_results: bool = Query(default=False),
        session: str | None = Cookie(default=None),
    ) -> None:
        try:
            service().disconnect_installation(
                session, installation_id, delete_results=delete_results
            )
        except GitHubConnectionError as error:
            raise translate(error) from error

    return router
