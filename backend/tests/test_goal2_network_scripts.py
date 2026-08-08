from pathlib import Path


def test_firewall_rule_is_private_tcp_443_only() -> None:
    script = (
        Path(__file__).parents[2] / "scripts" / "set-private-443-firewall-rule.ps1"
    ).read_text(encoding="utf-8")

    assert "-Protocol TCP" in script
    assert "-LocalPort 443" in script
    assert "-Profile Private" in script


def test_fixed_ip_check_rejects_missing_address() -> None:
    script = (Path(__file__).parents[2] / "scripts" / "check-fixed-ip.ps1").read_text(
        encoding="utf-8"
    )

    assert "Get-NetIPAddress" in script
    assert "$addresses -notcontains $ExpectedAddress" in script
