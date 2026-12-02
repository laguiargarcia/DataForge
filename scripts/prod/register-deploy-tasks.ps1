<#
Register the two Task Scheduler tasks of the automatic deploy (df-8glmv).

  register-deploy-tasks.ps1 [-RunnerDir <folder>] [-Distro Ubuntu] [-Checkout ~/src/DataForge] [-WhatIf]

The deploy itself is Linux (scripts/prod/deploy.sh, in the clone inside WSL), and nothing keeps WSL
on: it stops when its last terminal closes. So what starts a deploy lives in Windows, and each
start goes through wsl.exe, which turns WSL on when it is off.

  \dataforge\deploy-runner  GitHub's Actions runner of this machine (<RunnerDir>\run.cmd), which
                            runs the workflow `deploy` as soon as the CI of a push to main is
                            green. From the logon on, with no time limit; every 30 minutes the
                            task is started again when the runner has ended (a start while it
                            runs is ignored).
  \dataforge\deploy-retry   scripts/prod/auto-deploy.sh in the main checkout, at the logon and
                            every 5 minutes after: it tries a refused deploy again and deploys
                            what the runner missed (the machine was off, GitHub Actions was down).
                            What the last run said: ~/.cache/dataforge-auto-deploy.last in WSL.

Both run as the current user, only while that user is logged on, with no window (conhost
--headless), so registering them needs no administrator and no password. Run it from the user's
own PowerShell, or from WSL:
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w scripts/prod/register-deploy-tasks.ps1)"
Run it again only when this script changes a task. The runner is installed first
(docs/commands.md, "The runner"); without <RunnerDir>\run.cmd only deploy-retry is registered.

It always prints the tasks' definitions as one line of JSON. With -WhatIf it prints that and
changes nothing (the tests use it).

Windows PowerShell 5.1 compatible. Text is ASCII on purpose: 5.1 reads a BOM-less file as ANSI.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$RunnerDir = (Join-Path $env:USERPROFILE "actions-runner"),
    [string]$Distro = "Ubuntu",
    [string]$Checkout = "~/src/DataForge"
)
$ErrorActionPreference = "Stop"
$taskPath = "\dataforge\"
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$RunnerDir = $RunnerDir.TrimEnd("\")
$runCmd = Join-Path $RunnerDir "run.cmd"
$hasRunner = Test-Path -LiteralPath $runCmd

# bash -l: the login shell puts ~/.local/bin (uv) on PATH; wsl.exe adds the Windows folders.
# The script works on the checkout it is started in, and wsl.exe starts in a Windows folder.
$retryCommand = "cd $Checkout && scripts/prod/auto-deploy.sh 2>&1 | tail -n 50 > ~/.cache/dataforge-auto-deploy.last"
$tasks = @(
    [ordered]@{
        name = "deploy-runner"
        arguments = '--headless cmd.exe /c "{0}"' -f $runCmd
        everyMinutes = 30          # started again when run.cmd has ended; ignored while it runs
        limit = [TimeSpan]::Zero   # the default would end the runner after 72 hours
        register = $hasRunner
    },
    [ordered]@{
        name = "deploy-retry"
        arguments = '--headless wsl.exe -d {0} -- bash -lc "{1}"' -f $Distro, $retryCommand
        everyMinutes = 5
        # A deploy takes about five minutes. The limit ends only conhost, which frees the task for
        # its next run; a deploy still at work goes on, and deploy.sh's lock refuses a second one.
        limit = New-TimeSpan -Minutes 40
        register = $true
    }
)

$tasks | ForEach-Object {
    [ordered]@{
        task = $taskPath + $_.name
        execute = "conhost.exe"
        arguments = $_.arguments
        trigger = "AtLogOn of $user"
        everyMinutes = $_.everyMinutes
        executionTimeLimit = $_.limit.ToString()
        register = $_.register
    }
} | ConvertTo-Json -Compress

foreach ($task in $tasks) {
    $name = $taskPath + $task.name
    if (-not $task.register) {
        Write-Host "SKIPPED: $name ($runCmd is missing: install the runner, then run this again)"
        continue
    }
    if (-not $PSCmdlet.ShouldProcess($name, "register and start the scheduled task")) { continue }
    $action = New-ScheduledTaskAction -Execute "conhost.exe" -Argument $task.arguments
    $trigger = @(New-ScheduledTaskTrigger -AtLogOn -User $user)
    if ($task.everyMinutes -gt 0) {
        # A second trigger, from now on and for ever (no duration): the Task Scheduler gives a
        # logon trigger with a repetition no next run.
        $trigger += New-ScheduledTaskTrigger -Once -At (Get-Date) `
            -RepetitionInterval (New-TimeSpan -Minutes $task.everyMinutes)
    }
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -MultipleInstances IgnoreNew -ExecutionTimeLimit $task.limit
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskPath $taskPath -TaskName $task.name -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal -Force | Out-Null
    Start-ScheduledTask -TaskPath $taskPath -TaskName $task.name
    Write-Host "REGISTERED: $name, started"
}
