from pathlib import Path

import yaml


def test_compose_has_required_services_and_local_bindings() -> None:
    path = Path(__file__).parents[2] / "compose.yaml"
    compose = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert set(compose["services"]) == {"web", "api", "worker", "mysql", "redis"}
    assert compose["services"]["web"]["ports"] == ["127.0.0.1:5173:5173"]
    assert compose["services"]["api"]["ports"] == ["127.0.0.1:8000:8000"]
    assert "ports" not in compose["services"]["mysql"]
    assert "ports" not in compose["services"]["redis"]
    api_health_command = compose["services"]["api"]["healthcheck"]["test"][-1]
    assert "http://127.0.0.1:8000/api/v1/health', timeout=2" in api_health_command


def test_goal_one_has_single_verification_entrypoint() -> None:
    script = Path(__file__).parents[2] / "scripts" / "verify-goal-1.ps1"
    assert script.is_file()
    assert "docker compose config --quiet" in script.read_text(encoding="utf-8")
