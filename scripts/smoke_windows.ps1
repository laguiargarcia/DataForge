<#
Aceite em Windows limpo do motor.
Copia so os arquivos da lista (git ls-files -co --exclude-standard, gerada no WSL)
para uma pasta temporaria nova, instala e roda o job de demo (finance_demo) duas vezes. Aborta no
primeiro erro.
#>
param(
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$FileList,
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$utf8 = New-Object System.Text.UTF8Encoding($false)
$ok = $false

function Invoke-Native([string]$Label, [scriptblock]$Cmd) {
    Write-Host "==> $Label"
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Cmd 2>&1 | ForEach-Object { Write-Host "$_" } } finally { $ErrorActionPreference = $prev }
    if ($LASTEXITCODE -ne 0) { throw "$Label falhou (exit $LASTEXITCODE)" }
}

try {
    # 1. copia
    $Dest = Join-Path $env:TEMP ("dataforge-smoke-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
    New-Item -ItemType Directory -Path $Dest | Out-Null
    $Source = (Resolve-Path $Source).Path
    $files = [System.IO.File]::ReadAllLines($FileList, $utf8) | ForEach-Object { $_.TrimEnd("`r") } | Where-Object { $_ }
    foreach ($f in $files) {
        $src = Join-Path $Source $f
        if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { continue }
        $dst = Join-Path $Dest $f
        New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
        Copy-Item -LiteralPath $src -Destination $dst
    }
    Write-Host "Copiados para $Dest"
    $ws = Get-ChildItem (Join-Path $Dest "workspaces") -Directory | ForEach-Object { $_.Name }
    Write-Host "workspaces copiados: $($ws -join ', ')"
    if (@($ws).Count -ne 1 -or $ws -ne "GetFinance") { throw "workspaces copiados deve ser exatamente GetFinance, veio: $($ws -join ', ')" }
    Set-Location $Dest

    # 2. venv + install
    $py = if (Get-Command $Python -ErrorAction SilentlyContinue) { $Python } else { "C:\Program Files\Python313\python.exe" }
    Invoke-Native "python --version" { & $py --version }
    Invoke-Native "python -m venv .venv" { & $py -m venv .venv }
    Invoke-Native "pip install -e ." { & .venv\Scripts\pip install -e . }

    # 3. job, duas vezes
    $env:DATAFORGE_HOME = (Get-Location).Path
    Invoke-Native "dataforge run GetFinance finance_demo" { & .venv\Scripts\dataforge run GetFinance finance_demo }
    Invoke-Native "dataforge run GetFinance finance_demo (2a)" { & .venv\Scripts\dataforge run GetFinance finance_demo }

    $ok = $true
}
finally {
    Set-Location $env:TEMP
    if ($ok) {
        Remove-Item -Recurse -Force $Dest -ErrorAction SilentlyContinue
        Write-Host "ACEITE OK"
    } else {
        Write-Host "FALHOU. Pasta mantida: $Dest"
    }
}
if (-not $ok) { exit 1 }
