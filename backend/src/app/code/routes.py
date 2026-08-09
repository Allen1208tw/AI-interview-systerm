from collections.abc import Callable

from fastapi import APIRouter, Cookie, HTTPException
from pydantic import BaseModel, Field

from app.auth.service import AuthError, AuthService

from .judging import judge_submission
from .service import CodeExecutionError, CodeExecutor


class ExecutionRequest(BaseModel):
    source: str = Field(min_length=1, max_length=50_000)
    task_id: str | None = Field(default=None, max_length=128)


def create_code_router(provider: Callable[[], AuthService], executor: CodeExecutor) -> APIRouter:
    router = APIRouter(prefix="/api/v1/code-executions", tags=["code-executions"])

    @router.post("")
    def execute(
        payload: ExecutionRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            provider().authenticate(session)
            if payload.task_id:
                return judge_submission(executor, payload.source, payload.task_id)
            return executor(payload.source)
        except ValueError as error:
            raise HTTPException(422, detail=str(error)) from error
        except AuthError as error:
            raise HTTPException(error.status_code, detail=error.detail) from error
        except CodeExecutionError as error:
            raise HTTPException(error.status_code, detail=error.detail) from error
    return router
