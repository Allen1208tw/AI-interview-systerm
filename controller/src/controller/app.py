from fastapi import FastAPI
from pydantic import BaseModel, Field

from .service import DockerSandbox


class ExecutionRequest(BaseModel):
    source: str = Field(min_length=1, max_length=50_000)


def create_app(sandbox: DockerSandbox | None = None) -> FastAPI:
    app = FastAPI(title="AI Interview Sandbox Controller")
    executor = sandbox or DockerSandbox()

    @app.post("/v1/executions")
    def execute(payload: ExecutionRequest) -> dict[str, str]:
        return executor.execute(payload.source)
    return app


app = create_app()
