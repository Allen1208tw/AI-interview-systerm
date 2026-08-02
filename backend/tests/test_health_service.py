import app.health.probes as health_probes

from app.health.probes import _database_connect_args
from app.health.service import HealthService


def test_failed_component_does_not_hide_other_components() -> None:
    result = HealthService({"database": lambda: True, "redis": lambda: False}).check()
    assert result.status == "degraded"
    assert [(item.name, item.status) for item in result.components] == [
        ("database", "ok"),
        ("redis", "error"),
    ]


def test_sqlite_health_probe_uses_sqlite_timeout_parameter() -> None:
    assert _database_connect_args("sqlite+pysqlite:///runtime/app.sqlite3") == {
        "timeout": 2
    }


def test_mysql_health_probe_uses_mysql_connect_timeout_parameter() -> None:
    assert _database_connect_args("mysql+pymysql://user:password@mysql/app") == {
        "connect_timeout": 2
    }


def test_health_service_is_not_cached_between_readiness_checks(monkeypatch) -> None:
    services = iter([object(), object()])
    monkeypatch.setattr(health_probes, "build_health_service", lambda _: next(services))
    monkeypatch.setattr(health_probes, "get_settings", object)

    assert health_probes.get_health_service() is not health_probes.get_health_service()
