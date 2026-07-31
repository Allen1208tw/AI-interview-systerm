from fastapi import FastAPI

from app.health.probes import get_health_service
from app.health.routes import create_health_router
from app.health.service import HealthService


def create_app(health_service: HealthService | None = None) -> FastAPI:
    app = FastAPI(title="AI 履歷分析與模擬面試系統", version="0.1.0")

    def fixed_provider() -> HealthService:
        assert health_service is not None
        return health_service

    provider = get_health_service if health_service is None else fixed_provider
    app.include_router(create_health_router(provider))

    @app.get("/api/v1/health/live")
    def liveness() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
