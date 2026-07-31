from app.health.service import HealthService


def test_failed_component_does_not_hide_other_components() -> None:
    result = HealthService({"database": lambda: True, "redis": lambda: False}).check()
    assert result.status == "degraded"
    assert [(item.name, item.status) for item in result.components] == [
        ("database", "ok"),
        ("redis", "error"),
    ]
