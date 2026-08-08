from collections.abc import Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.health.contracts import ComponentHealth, SystemHealth
from app.health.service import HealthService


def create_health_router(provider: Callable[[], HealthService]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/health", tags=["health"])

    @router.get("")
    def readiness() -> JSONResponse:
        try:
            result = provider().check()
        except Exception as exc:
            result = SystemHealth(
                status="degraded",
                components=[
                    ComponentHealth(
                        name="configuration", status="error", detail=type(exc).__name__
                    )
                ],
            )
        status_code = 200 if result.status == "ok" else 503
        return JSONResponse(status_code=status_code, content=result.model_dump())

    return router
