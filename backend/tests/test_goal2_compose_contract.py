from pathlib import Path

import yaml


def load_compose() -> dict[str, object]:
    return yaml.safe_load((Path(__file__).parents[2] / "compose.yaml").read_text(encoding="utf-8"))


def test_caddy_is_the_only_public_entrypoint() -> None:
    compose = load_compose()
    services = compose["services"]

    assert set(services) == {
        "caddy", "web", "api", "worker", "mysql", "redis",
        "sandbox-controller", "sandbox-runner", "backup-init",
    }
    assert services["caddy"]["ports"] == ["443:443"]
    assert services["caddy"]["environment"]["APP_ADDRESS"] == (
        "${APP_ADDRESS:?APP_ADDRESS is required}"
    )
    for name in (
        "web",
        "api",
        "worker",
        "mysql",
        "redis",
        "sandbox-controller",
        "sandbox-runner",
        "backup-init",
    ):
        assert "ports" not in services[name]


def test_caddy_uses_internal_tls_and_persistent_state() -> None:
    compose = load_compose()
    caddyfile = (Path(__file__).parents[2] / "caddy" / "Caddyfile").read_text(encoding="utf-8")

    assert "tls internal" in caddyfile
    assert "{$APP_ADDRESS}:443" in caddyfile
    assert "caddy-data:/data" in compose["services"]["caddy"]["volumes"]
    assert "caddy-config:/config" in compose["services"]["caddy"]["volumes"]
    assert "header_up X-Real-IP {remote_host}" in caddyfile
