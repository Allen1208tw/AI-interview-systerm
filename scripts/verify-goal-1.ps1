$ErrorActionPreference = 'Stop'

function Invoke-Checked {
    param([scriptblock]$Command, [string]$Name)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Name 失敗，結束代碼：$LASTEXITCODE"
    }
}

Invoke-Checked { python -m pytest backend/tests -q } '後端測試'
Invoke-Checked { python -m ruff check backend } 'Ruff'
Invoke-Checked { python -m mypy backend/src } 'mypy'
Invoke-Checked { npm test --prefix frontend } '前端測試'
Invoke-Checked { npm run lint --prefix frontend } '前端 lint'
Invoke-Checked { npm run build --prefix frontend } '前端建置'
Invoke-Checked { docker compose config --no-env-resolution --no-interpolate --quiet } 'Compose 契約'
Write-Output 'Goal 1 驗證通過'
