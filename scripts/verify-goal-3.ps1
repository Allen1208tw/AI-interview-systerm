$ErrorActionPreference = 'Stop'

function Invoke-Checked {
    param([scriptblock]$Command, [string]$Name)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Name 失敗，結束代碼：$LASTEXITCODE"
    }
}

$env:PYTHONPATH = "$PWD\backend\src;$PWD\controller\src"
Invoke-Checked { python -m pytest backend/tests -q -p no:cacheprovider } '後端測試'
Invoke-Checked { python -m ruff check backend --no-cache } 'Ruff'
Invoke-Checked { python -m mypy backend/src } 'mypy'
Invoke-Checked { npm test --prefix frontend } '前端測試'
Invoke-Checked { npm run lint --prefix frontend } '前端 lint'
Invoke-Checked { npm run build --prefix frontend } '前端建置'
Invoke-Checked { docker compose config --no-env-resolution --no-interpolate --quiet } 'Compose 契約'
Write-Output 'Goal 3 驗證通過'
