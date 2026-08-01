from pathlib import Path


def test_root_certificate_export_is_explicit_and_non_silent() -> None:
    script = (Path(__file__).parents[2] / "scripts" / "export-caddy-root-cert.ps1").read_text(
        encoding="utf-8"
    )

    assert "docker compose cp" in script
    assert "/data/caddy/pki/authorities/local/root.crt" in script
    assert "Install it manually" in script
