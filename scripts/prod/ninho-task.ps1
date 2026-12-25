<#
Stop and start the ninho server around a deploy, and run its smoke test (df-8x0m.23.67).

  ninho-task.ps1 -Stop -VenvPath <venv> [-TimeoutSeconds 60]
  ninho-task.ps1 -Start -VenvPath <venv>
  ninho-task.ps1 -Smoke [-BaseUrl http://127.0.0.1:8100] [-TimeoutSeconds 90]

scripts/prod/deploy.sh runs it from the release it deploys. The server runs from the Task
Scheduler task \ninho\servidor (register-ninho-task.ps1, start-ninho.ps1; df-8x0m.23.66).

-Stop   Stops the task when it is registered and runs the server from -VenvPath, then waits until
        the task is no longer Running and nothing listens on the server's port: Stop-ScheduledTask
        returns at once, and the server's processes (another Windows session, which a process
        that is not elevated cannot see) end a moment later. Exit 0: stopped, or it already was.
        Exit 2: no task runs the server from -VenvPath (not registered yet, disabled, or another
        venv's), so there is nothing to stop and nothing to start. A disabled task that still runs
        the server makes update-prod.ps1 refuse (exit 3). Exit 3: still up after -TimeoutSeconds.
        It never looks at jobs: update-prod.ps1 -Check refuses while one runs, before this runs,
        since stopping the task ends a job the server started.
-Start  Starts the task when it is registered, enabled and runs the server from -VenvPath (exit 0
        when it does not; it says which).
-Smoke  From this machine, with no session: waits up to -TimeoutSeconds for / to answer
        200, then /calendario/ must answer 200, and /api/eu and one route of each module 401.
        Prints one "<route> <status>" line each; exit 0 when all match, 1 otherwise.

Windows PowerShell 5.1 compatible. Text is ASCII on purpose: 5.1 reads a BOM-less file as ANSI.
#>
[CmdletBinding()]
param(
    [Parameter(ParameterSetName = "Stop", Mandatory = $true)][switch]$Stop,
    [Parameter(ParameterSetName = "Start", Mandatory = $true)][switch]$Start,
    [Parameter(ParameterSetName = "Smoke", Mandatory = $true)][switch]$Smoke,
    [Parameter(ParameterSetName = "Stop", Mandatory = $true)]
    [Parameter(ParameterSetName = "Start", Mandatory = $true)][string]$VenvPath,
    [Parameter(ParameterSetName = "Smoke")][string]$BaseUrl = "http://127.0.0.1:8100",
    [int]$TimeoutSeconds = 0
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$taskPath = "\ninho\"
$taskName = "servidor"
$port = 8100   # start-ninho.ps1 serves here
# One route of each module behind the session, and whose the session is (ninho/servidor/app.py).
# /api/pessoas is not here: "Quem e voce?" reads it with no session (df-szrn9).
$closedRoutes = @("/api/eu", "/api/financas/meses", "/api/lista/itens", "/api/desejos", "/api/calendario/dias")

function Get-OurTask {
    # The task, when its action runs start-ninho.ps1 with -VenvPath "<this venv>"; otherwise $null.
    $venv = (Resolve-Path -LiteralPath $VenvPath).Path.TrimEnd("\")
    $task = Get-ScheduledTask -TaskPath $taskPath -TaskName $taskName -ErrorAction SilentlyContinue
    if (-not $task) {
        Write-Host "The task $taskPath$taskName is not registered."
        return $null
    }
    if ($task.Actions[0].Arguments.IndexOf($venv + '"', [System.StringComparison]::OrdinalIgnoreCase) -lt 0) {
        Write-Host "The task $taskPath$taskName does not run the server from $venv."
        return $null
    }
    if ($task.State -eq "Disabled") {
        Write-Host "The task $taskPath$taskName is disabled: the deploy neither stops nor starts it."
        return $null
    }
    return $task
}

function Test-Listening {
    return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Get-Status([string]$Route) {
    # The HTTP status of a GET, 0 when nothing answers. 5.1 throws on any status >= 400.
    try {
        return [int](Invoke-WebRequest -UseBasicParsing -Uri ($BaseUrl.TrimEnd("/") + $Route) -TimeoutSec 10).StatusCode
    } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return 0
    }
}

if ($Stop) {
    if ($TimeoutSeconds -le 0) { $TimeoutSeconds = 60 }
    $task = Get-OurTask
    if (-not $task) { exit 2 }
    Stop-ScheduledTask -TaskPath $taskPath -TaskName $taskName
    $limit = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-ScheduledTask -TaskPath $taskPath -TaskName $taskName).State -eq "Running" -or (Test-Listening)) {
        if ((Get-Date) -gt $limit) {
            Write-Host "STILL UP: after $TimeoutSeconds s the task is $((Get-ScheduledTask -TaskPath $taskPath -TaskName $taskName).State) and port $port listening: $(Test-Listening)"
            exit 3
        }
        Start-Sleep -Milliseconds 500
    }
    Write-Host "STOPPED: $taskPath$taskName, and nothing listens on port $port"
    exit 0
}

if ($Start) {
    if (Get-OurTask) {
        Start-ScheduledTask -TaskPath $taskPath -TaskName $taskName
        Write-Host "STARTED: $taskPath$taskName"
    }
    exit 0
}

if ($TimeoutSeconds -le 0) { $TimeoutSeconds = 90 }
$limit = (Get-Date).AddSeconds($TimeoutSeconds)
$root = Get-Status "/"
while ($root -ne 200 -and (Get-Date) -lt $limit) {
    Start-Sleep -Seconds 1
    $root = Get-Status "/"
}
$ok = $root -eq 200
Write-Host "/ $root"
$calendar = Get-Status "/calendario/"
Write-Host "/calendario/ $calendar"
if ($calendar -ne 200) { $ok = $false }
foreach ($route in $closedRoutes) {
    $code = Get-Status $route
    Write-Host "$route $code"
    if ($code -ne 401) { $ok = $false }
}
if ($ok) { Write-Host "SMOKE OK: $BaseUrl"; exit 0 }
Write-Host "SMOKE FAILED: $BaseUrl (expected / and /calendario/ 200 and 401 on the rest)"
exit 1
