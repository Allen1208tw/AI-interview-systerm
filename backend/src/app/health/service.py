from collections.abc import Callable, Mapping
from typing import Literal

from app.health.contracts import ComponentHealth, SystemHealth


class HealthService:
    def __init__(self, checks: Mapping[str, Callable[[], bool]]) -> None:
        self._checks = checks

    def check(self) -> SystemHealth:
        components: list[ComponentHealth] = []
        for name, check in self._checks.items():
            try:
                component_status: Literal["ok", "error"] = "ok" if check() else "error"
                components.append(ComponentHealth(name=name, status=component_status))
            except Exception as exc:
                components.append(
                    ComponentHealth(name=name, status="error", detail=type(exc).__name__)
                )
        system_status: Literal["ok", "degraded"] = (
            "ok" if all(item.status == "ok" for item in components) else "degraded"
        )
        return SystemHealth(status=system_status, components=components)
