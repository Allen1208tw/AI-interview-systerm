$ErrorActionPreference = 'Stop'

function Invoke-Checked {
    param([scriptblock]$Command, [string]$Name)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed with exit code $LASTEXITCODE"
    }
}

$env:PYTHONPATH = "$PWD\backend\src;$PWD\controller\src"
Invoke-Checked { python -m pytest backend/tests -q --basetemp backend/.pytest-goal11-release } 'Backend and quality tests'
Invoke-Checked { python -m ruff check backend/src backend/tests } 'Ruff'
Invoke-Checked { python -m mypy backend/src } 'mypy'
Invoke-Checked { npm.cmd test --prefix frontend -- --run } 'Frontend tests'
Invoke-Checked { npm.cmd run lint --prefix frontend } 'Frontend lint'
Invoke-Checked { npm.cmd run build --prefix frontend } 'Frontend build'
Invoke-Checked { docker compose config --no-env-resolution --no-interpolate --quiet } 'Compose contract'

Write-Output 'Goal 11 automated release verification passed. Complete the manual Windows/macOS checks in docs/goal-11-acceptance-matrix.md.'
