from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .service import DockerSandbox, SandboxCapacityError


class ExecutionRequest(BaseModel):
    source: str = Field(min_length=1, max_length=50_000)


def create_app(sandbox: DockerSandbox | None = None) -> FastAPI:
    app = FastAPI(title="AI Interview Sandbox Controller")
    executor = sandbox or DockerSandbox()

    @app.post("/v1/executions")
    def execute(payload: ExecutionRequest) -> dict[str, str]:
        try:
            return executor.execute(payload.source)
        except SandboxCapacityError as error:
            raise HTTPException(429, detail="程式執行服務忙碌中，請稍後再試。") from error
    return app


app = create_app()
