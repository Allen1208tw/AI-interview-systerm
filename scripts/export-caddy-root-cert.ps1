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
    throw "Caddy 尚未啟動，請先執行 docker compose up -d。"
}

docker compose cp "caddy:/data/caddy/pki/authorities/local/root.crt" $outputFile
if ($LASTEXITCODE -ne 0) {
    throw "無法從 Caddy 取得根憑證；請確認 caddy-data volume 已建立。"
}

Write-Output "根憑證已匯出至 $outputFile"
Write-Output "請依作業系統信任流程手動安裝；此工具不會自動修改憑證信任。"
