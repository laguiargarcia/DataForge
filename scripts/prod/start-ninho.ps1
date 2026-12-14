<#
Start the ninho server on the prod machine and keep it up (df-8x0m.23.66).

  start-ninho.ps1 -VenvPath <venv> -Config <ninho-servidor.env> -LogFile <log>

The Task Scheduler task \ninho\servidor runs it when the machine starts (register-ninho-task.ps1
registers the task; update-prod.ps1 installs both scripts in <DataForgeHome>\ninho-servidor).

What it does, until the task is stopped:
  1. Reads -Config, the file no deploy writes: one NAME=value per line, '#' starts a comment.
     Only names that start with NINHO_ are accepted; NINHO_WORKSPACE and NINHO_BANCO are required,
     NINHO_DATAFORGE is optional (the server then uses the dataforge.exe of its own venv), and so is
     NINHO_FINANCAS_ESTADO (the GetFinance state folder; unset, the workspace folder), and so is
     NINHO_DEPLOY (the deploy.json that scripts/prod/deploy.sh writes and the admin panel reads,
     df-fghwr; unset, deploy.json in <DataForgeHome>, the folder above this script's).
     A file that is missing or wrong at the first read ends the script with exit 2, said in the
     log; at a later read (the owner may be editing it) it is said in the log and read again
     after -RestartSeconds.
  2. Runs the server from the venv (uvicorn ninho.servidor.app:app on 127.0.0.1:8100) with those
     values in its environment and its output appended to -LogFile (moved to <LogFile>.1 when it
     passes 5 MB).
  3. When the server ends, however it ends, waits -RestartSeconds and goes back to 1. This loop is
     what brings the server back: the Task Scheduler does not restart a task whose action exits
     non-zero (checked on Windows 11, df-muzy), so "restart on failure" there would do nothing.

To stop the server, stop the task (Stop-ScheduledTask). That ends only this script's process
(checked on Windows 11), so the script first puts itself in a Windows job object that ends every
process in it when its last handle closes: the server, and anything the server started, end with
the script however the script ends. Stopping only the server process makes this script start it
again.

-MaxStarts <n> ends the script after the n-th server run, with that run's exit code (0, the
default, means no limit). The tests use it; the task does not pass it.

Windows PowerShell 5.1 compatible. Text is ASCII on purpose: 5.1 reads a BOM-less file as ANSI.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$VenvPath,
    [Parameter(Mandatory = $true)][string]$Config,
    [Parameter(Mandatory = $true)][string]$LogFile,
    [int]$RestartSeconds = 10,
    [int]$MaxStarts = 0
)
$ErrorActionPreference = "Stop"
$utf8 = New-Object System.Text.UTF8Encoding($false)
$required = @("NINHO_WORKSPACE", "NINHO_BANCO")
$maxLogBytes = 5MB

function Write-Log([string]$Text) {
    $line = "{0} start-ninho: {1}" -f (Get-Date).ToString("s"), $Text
    [System.IO.File]::AppendAllText($LogFile, $line + "`r`n", $utf8)
}

function Read-Config {
    if (-not (Test-Path -LiteralPath $Config -PathType Leaf)) { throw "the configuration file $Config does not exist" }
    $values = @{}
    foreach ($raw in [System.IO.File]::ReadAllLines($Config, $utf8)) {
        $line = $raw.Trim()
        if (-not $line -or $line.StartsWith("#")) { continue }
        $at = $line.IndexOf("=")
        if ($at -lt 1) { throw "$Config has a line that is not NAME=value: $line" }
        $name = $line.Substring(0, $at).Trim()
        $value = $line.Substring($at + 1).Trim()
        if ($value.Length -ge 2 -and $value.StartsWith('"') -and $value.EndsWith('"')) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        if ($name -notmatch "^NINHO_[A-Z0-9_]+$") { throw "$Config sets $name, which is not a NINHO_ name" }
        $values[$name] = $value
    }
    foreach ($name in $required) {
        if (-not $values[$name]) { throw "$Config does not set $name" }
    }
    if (-not $values["NINHO_DEPLOY"]) { $values["NINHO_DEPLOY"] = Join-Path (Split-Path -Parent $PSScriptRoot) "deploy.json" }
    return $values
}

function Join-KillOnCloseJob {
    # This process holds the job's only handle, and its children are born inside the job.
    Add-Type -Namespace Ninho -Name Job -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
public static extern IntPtr CreateJobObject(IntPtr attributes, string name);
[DllImport("kernel32.dll", SetLastError = true)]
public static extern bool SetInformationJobObject(IntPtr job, int infoClass, byte[] info, int length);
[DllImport("kernel32.dll", SetLastError = true)]
public static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
[DllImport("kernel32.dll")]
public static extern IntPtr GetCurrentProcess();
'@
    if ([IntPtr]::Size -ne 8) { throw "not a 64-bit PowerShell" }
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (class 9) is 144 bytes in a 64-bit process; LimitFlags is
    # the 4 bytes at offset 16, and 0x2000 is JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE.
    $info = New-Object byte[] 144
    $info[17] = 0x20
    $job = [Ninho.Job]::CreateJobObject([IntPtr]::Zero, $null)
    if ($job -eq [IntPtr]::Zero) { throw "CreateJobObject failed" }
    if (-not [Ninho.Job]::SetInformationJobObject($job, 9, $info, $info.Length)) { throw "SetInformationJobObject failed" }
    if (-not [Ninho.Job]::AssignProcessToJobObject($job, [Ninho.Job]::GetCurrentProcess())) { throw "AssignProcessToJobObject failed" }
}

function Add-ServerLine([string]$Line) {
    $script:lines++
    if ($script:lines % 500 -eq 0 -and (Get-Item -LiteralPath $LogFile).Length -gt $maxLogBytes) {
        Move-Item -Force -LiteralPath $LogFile -Destination "$LogFile.1"
    }
    [System.IO.File]::AppendAllText($LogFile, $Line + "`r`n", $utf8)
}

function Invoke-Server {
    # The server's exit code. Native stderr under ErrorActionPreference=Stop aborts the script in
    # 5.1, and uvicorn logs to stderr, hence Continue.
    if (-not (Test-Path -LiteralPath $py)) {
        Write-Log "$py does not exist"
        return 1
    }
    $ErrorActionPreference = "Continue"
    & $py -m uvicorn ninho.servidor.app:app --host 127.0.0.1 --port 8100 2>&1 |
        ForEach-Object { Add-ServerLine "$_" }
    return $LASTEXITCODE
}

$py = Join-Path $VenvPath "Scripts\python.exe"
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $LogFile) | Out-Null
$lines = 0
try { Join-KillOnCloseJob } catch {
    Write-Log "WARNING: no job object ($_): stopping the task will leave the server running"
}
# The server writes each line as it happens, in UTF-8, and this script reads it as UTF-8.
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONIOENCODING = "utf-8"
try { [Console]::OutputEncoding = $utf8 } catch { Write-Log "WARNING: the console encoding stays as it is ($_)" }
$starts = 0
while ($true) {
    try { $values = Read-Config } catch {
        Write-Log "REFUSED: $_"
        if ($starts -eq 0) {
            Write-Host "REFUSED: $_"
            exit 2
        }
        Start-Sleep -Seconds $RestartSeconds
        continue
    }
    Get-ChildItem Env:NINHO_* | ForEach-Object { Remove-Item -LiteralPath "Env:$($_.Name)" }
    foreach ($name in $values.Keys) { Set-Item -LiteralPath "Env:$name" -Value $values[$name] }
    $starts++
    Write-Log "starting the server (run $starts)"
    $code = Invoke-Server
    if ($MaxStarts -gt 0 -and $starts -ge $MaxStarts) {
        Write-Log "the server ended (exit $code); -MaxStarts $MaxStarts reached"
        exit $code
    }
    Write-Log "the server ended (exit $code); starting it again in $RestartSeconds s"
    Start-Sleep -Seconds $RestartSeconds
}
