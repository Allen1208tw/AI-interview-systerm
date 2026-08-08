from fastapi.testclient import TestClient

from app.health.service import HealthService
from app.main import create_app


def test_health_route_returns_503_for_failed_dependency() -> None:
    app = create_app(health_service=HealthService({"database": lambda: False}))
    response = TestClient(app).get("/api/v1/health")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
