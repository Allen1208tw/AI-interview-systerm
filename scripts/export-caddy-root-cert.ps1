param(
    [string]$OutputPath = "certs\caddy-root.crt"
)

$ErrorActionPreference = "Stop"

$outputFile = [System.IO.Path]::GetFullPath($OutputPath)
$outputDirectory = Split-Path -Parent $outputFile
if (-not (Test-Path $outputDirectory)) {
    New-Item -ItemType Directory -Path $outputDirectory | Out-Null
}

$containerId = docker compose ps -q caddy
if (-not $containerId) {
    throw "Caddy is not running. Start it with: docker compose up -d"
}

docker compose cp "caddy:/data/caddy/pki/authorities/local/root.crt" $outputFile
if ($LASTEXITCODE -ne 0) {
    throw "Could not export the Caddy root certificate."
}

Write-Output "Root certificate exported to $outputFile"
Write-Output "Install it manually in the operating system trust store."
