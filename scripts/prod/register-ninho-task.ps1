<#
Register the Task Scheduler task that keeps the ninho server on (df-8x0m.23.66).

  register-ninho-task.ps1 [-DataForgeHome <prod folder>] [-VenvPath <venv>] [-WhatIf]

Run once, by the owner of the machine, in an ELEVATED PowerShell ("Run as administrator"): a task
that starts with the machine and runs with nobody logged on needs administrator permission to be
registered. It asks for no password (logon type S4U, as the job triggers: df-18s6). Run it again
only when this script changes the task; a deploy that only changes start-ninho.ps1 needs nothing.

What it does:
  1. Writes <DataForgeHome>\ninho-servidor.env when it does not exist, with the values of this
     prod folder (NINHO_WORKSPACE, NINHO_BANCO, and NINHO_FINANCAS_ESTADO, the GetFinance state
     folder ninho-dados\financas: df-8x0m.23.14.13.7). It never changes an existing one: that file
     belongs to the owner, and no deploy and no session writes it.
  2. Registers (or replaces) the task \ninho\servidor: at startup, as the current user, whether
     logged on or not, with no time limit, at normal priority, one instance at a time. Its action runs
     start-ninho.ps1 (beside this script), which starts the server and starts it again when it
     ends; the server's output goes to <DataForgeHome>\logs\ninho-servidor.log.
  3. Lets the same user start and stop the task from a process that is not elevated (read and
     execute on the task), which is how a deploy stops the server and starts it again.
  4. Starts the task, so the server is up without a reboot. Stop a server started by hand first:
     two cannot share the port.

It always prints the task's definition, and the lines step 1 writes, as one line of JSON. With -WhatIf it prints that and
changes nothing, elevated or not (the tests use it).

Defaults: -DataForgeHome is the folder above this script's (update-prod.ps1 installs it in
<DataForgeHome>\ninho-servidor), -VenvPath is <DataForgeHome>\.venv-prod.

Windows PowerShell 5.1 compatible. Text is ASCII on purpose: 5.1 reads a BOM-less file as ANSI.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$DataForgeHome,
    [string]$VenvPath
)
$ErrorActionPreference = "Stop"
$utf8 = New-Object System.Text.UTF8Encoding($false)
$taskPath = "\ninho\"
$taskName = "servidor"

if (-not $DataForgeHome) { $DataForgeHome = Split-Path -Parent $PSScriptRoot }
$DataForgeHome = (Resolve-Path -LiteralPath $DataForgeHome).Path
if (-not $VenvPath) { $VenvPath = Join-Path $DataForgeHome ".venv-prod" }
# A path that ends in a backslash would escape the quote that closes it in the task's arguments.
$VenvPath = $VenvPath.TrimEnd("\")
$start = Join-Path $PSScriptRoot "start-ninho.ps1"
$config = Join-Path $DataForgeHome "ninho-servidor.env"
$log = Join-Path $DataForgeHome "logs\ninho-servidor.log"
if (-not (Test-Path -LiteralPath $start)) { throw "$start is missing: it is installed beside this script" }

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$elevated = (New-Object System.Security.Principal.WindowsPrincipal($identity)).IsInRole(
    [System.Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $elevated -and -not $WhatIfPreference) {
    throw "not elevated: open PowerShell with 'Run as administrator' and run this script again (no password is asked)"
}

$arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" -VenvPath "{1}" -Config "{2}" -LogFile "{3}"' -f
    $start, $VenvPath, $config, $log
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arguments
$trigger = New-ScheduledTaskTrigger -AtStartup
# No -RestartCount/-RestartInterval: the Task Scheduler does not restart a task whose action exits
# non-zero (df-muzy); start-ninho.ps1 restarts the server itself. ExecutionTimeLimit zero: the
# default would end the server after 72 hours. Priority 5 is a normal process; the default, 7, is
# below normal.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 5
$principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType S4U -RunLevel Limited

# What step 1 writes when the file does not exist. One statement per line: inside @( ... ) a comma
# binds tighter than +, which split each NAME= from its value (the first registration on prod).
$workspaceLine = "NINHO_WORKSPACE=" + (Join-Path $DataForgeHome "workspaces\GetFinance")
$bancoLine = "NINHO_BANCO=" + (Join-Path $DataForgeHome "ninho-dados\ninho.db")
$estadoLine = "NINHO_FINANCAS_ESTADO=" + (Join-Path $DataForgeHome "ninho-dados\financas")
$newConfig = @(
    "# The ninho server's configuration, read by ninho-servidor\start-ninho.ps1 at each start.",
    "# This file is the owner's: no deploy writes it.",
    $workspaceLine,
    $bancoLine,
    $estadoLine
)

[ordered]@{
    task = $taskPath + $taskName
    execute = $action.Execute
    arguments = $action.Arguments
    trigger = $trigger.CimClass.CimClassName
    logonType = [string]$principal.LogonType
    runLevel = [string]$principal.RunLevel
    executionTimeLimit = $settings.ExecutionTimeLimit
    multipleInstances = [string]$settings.MultipleInstances
    priority = $settings.Priority
    startWhenAvailable = $settings.StartWhenAvailable
    stopIfGoingOnBatteries = $settings.StopIfGoingOnBatteries
    disallowStartIfOnBatteries = $settings.DisallowStartIfOnBatteries
    config = $config
    newConfig = $newConfig
} | ConvertTo-Json -Compress

if (-not (Test-Path -LiteralPath $config)) {
    if ($PSCmdlet.ShouldProcess($config, "write the server's configuration")) {
        [System.IO.File]::WriteAllLines($config, [string[]]$newConfig, $utf8)
        Write-Host "Wrote $config"
    }
}
if ($PSCmdlet.ShouldProcess($taskPath + $taskName, "register and start the scheduled task")) {
    Register-ScheduledTask -TaskPath $taskPath -TaskName $taskName -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal -Force | Out-Null
    # A task registered from an elevated process gives its user read access only.
    $service = New-Object -ComObject Schedule.Service
    $service.Connect()
    $task = $service.GetFolder($taskPath.TrimEnd("\")).GetTask($taskName)
    $ace = "(A;;FRFX;;;$($identity.User.Value))"
    $sddl = $task.GetSecurityDescriptor(4)
    if ($sddl.IndexOf($ace) -lt 0) { $task.SetSecurityDescriptor($sddl + $ace, 0) }
    Start-ScheduledTask -TaskPath $taskPath -TaskName $taskName
    Write-Host "REGISTERED: $taskPath$taskName, started. The server's log: $log"
}
