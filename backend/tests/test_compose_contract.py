from pathlib import Path

import yaml


def test_compose_has_goal_one_services_behind_the_security_entrypoint() -> None:
    path = Path(__file__).parents[2] / "compose.yaml"
    compose = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert {"web", "api", "worker", "mysql", "redis"} <= set(compose["services"])
    assert "ports" not in compose["services"]["web"]
    assert "ports" not in compose["services"]["api"]
    assert "ports" not in compose["services"]["mysql"]
    assert "ports" not in compose["services"]["redis"]
    api_health_command = compose["services"]["api"]["healthcheck"]["test"][-1]
    assert "http://127.0.0.1:8000/api/v1/health/live', timeout=2" in api_health_command


def test_goal_one_has_single_verification_entrypoint() -> None:
    scripts = Path(__file__).parents[2] / "scripts"
    for name in ("verify-goal-1.ps1", "verify-goal-3.ps1"):
        script = scripts / name
        assert script.is_file()
        assert (
            "docker compose config --no-env-resolution --no-interpolate --quiet"
            in script.read_text(encoding="utf-8")
        )
