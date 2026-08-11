param(
    [string]$RuleName = "AI Interview HTTPS (Private LAN)"
)

$ErrorActionPreference = "Stop"

New-NetFirewallRule `
    -DisplayName $RuleName `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort 443 `
    -Profile Private `
    -Description "Allow the AI Interview Caddy entrypoint on the private LAN only." `
    -ErrorAction Stop | Out-Null

Write-Output "Created Private-profile TCP 443 firewall rule: $RuleName"
