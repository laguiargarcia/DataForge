<#
Update or roll back a NON-editable DataForge install in a Windows venv (df-qryy).

  update-prod.ps1 -VenvPath <venv> -Wheel <wheel>[,<wheel>...]
  update-prod.ps1 -VenvPath <venv> -Rollback
  update-prod.ps1 -VenvPath <venv> -Check

  Add -Constraints <file> to pin the dependencies (scripts/prod/deploy.sh passes uv.lock's
  versions, exported with uv export) and -Requirements <file>[,<file>...] for packages the
  workspaces need that are not DataForge dependencies (none today: list them in pyproject.toml).
  Add -Python <major.minor> (the release's .python-version) to move the venv to that Python: when
  the venv runs another one, uv updates itself and installs that Python, the venv is renamed to
  <venv>.py<old>-<stamp> and a new one is made (uv venv --seed); the release history moves into
  the new venv. Any failure along that move puts the old venv back as it was and exits 4, so the
  caller does not roll back (df-n8ac.30). -Rollback does not cross a Python change: rename the old
  venv back by hand.

What it does:
  1. Refuses while DataForge is in use, changing nothing: exit 5 for a job_runs row still
     'running'/'pending' in <DataForgeHome>\dataforge.db (a job runs: wait for it to end), exit 3
     for a process running from the venv or the task \ninho\servidor running the ninho server
     from the venv. -Check makes only these checks, minus the task's, and exits 0 when none
     refuses: scripts/prod/deploy.sh runs it before it stops the ninho server, so a job the server
     runs is never killed (df-8x0m.23.67).
     Exit 4: a Python move failed and the old venv is back, nothing changed either.
  2. Records what is installed now (pip freeze, source of the dataforge distribution).
  3. Installs the wheels non-editable (every wheel of the build: dataforge, and the product's when it
     is a package of its own, df-8x0m.23.14.8), then lets pip add whatever dependency is missing,
     together with the -Requirements files, in one resolve under the same -Constraints. Each
     distribution installed must come from its wheel (sha256).
  4. Keeps every installed wheel under <StateDir>\releases, with current.json and
     previous.json naming the active release and the one -Rollback returns to. While an install
     is under way attempt.json names the release it replaces: an install that fails leaves
     that file, and -Rollback then returns to that release, not to the
     one in previous.json, which is one release older (df-p8fn3).
  5. Copies the ninho server's scripts of this release (start-ninho.ps1, register-ninho-task.ps1,
     beside this one) to <DataForgeHome>\ninho-servidor (df-8x0m.23.66), and keeps a copy in the
     release's folder, so -Rollback puts back the scripts of the release it returns to (a release
     recorded before df-8x0m.23.67 has no copy: its rollback leaves the scripts as they are). It
     registers no task, never stops or starts it (deploy.sh does, through ninho-task.ps1) and never
     writes <DataForgeHome>\ninho-servidor.env: the owner runs register-ninho-task.ps1 once.

Limits, by design of the engine today:
  - The engine has no lock or PID file. The two checks above are the best signal there is, and
    a job the scheduler starts DURING the install is not blocked. Run it away from the schedule.
  - A process killed mid-run leaves its job_runs row 'running' forever. When the row is known
    to be stale, pass -IgnoreRunRows; the process check still applies.
  - A release is identified by its wheels' sha256, never by a version: the wheel's own when there
    is one (as before df-8x0m.23.14.8.1), and with several the sha256 of their sorted sha256s. The
    wheels come from scripts/prod/deploy.sh, which builds the ninho screens into them; this script
    builds none (df-n8ac.56.6).
  - Before any install, an update or a -Rollback uninstalls every distribution the venv got from a
    local file (the deploy's own wheels, or an editable source; dependencies come from the index).
    Two wheels may share files across releases (dataforge 0.1.0 held ninho/, which the ninho wheel
    holds after df-8x0m.23.14.8), and pip, which installs in its own order, would delete what one
    just wrote while uninstalling the other. So a release never keeps a distribution of another.
  - Dependencies are not pinned in pyproject.toml. pip keeps an installed dependency that still
    satisfies the range; pass -Constraints <file> to pin them. -Rollback restores the versions
    the release had (its pip freeze) but does not uninstall packages added later.

Windows PowerShell 5.1 compatible. Text is ASCII on purpose: 5.1 reads a BOM-less file as ANSI.
#>
[CmdletBinding(DefaultParameterSetName = "Wheel")]
param(
    [Parameter(Mandatory = $true)][string]$VenvPath,
    [Parameter(ParameterSetName = "Wheel", Mandatory = $true)][string[]]$Wheel,
    [Parameter(ParameterSetName = "Rollback", Mandatory = $true)][switch]$Rollback,
    [Parameter(ParameterSetName = "Check", Mandatory = $true)][switch]$Check,
    [string]$DataForgeHome = $env:DATAFORGE_HOME,
    [string]$StateDir,
    [string]$Constraints,
    [string[]]$Requirements = @(),
    [string]$Python,
    [string]$Uv = "uv",
    [switch]$IgnoreRunRows
)
$ErrorActionPreference = "Stop"
$utf8 = New-Object System.Text.UTF8Encoding($false)
# Prod has no C compiler. A package with no wheel for the venv's Python is built from source, and
# PyYAML's build then fails asking for MSVC instead of falling back to pure Python (Python 3.15:
# no PyYAML wheel yet, df-gwjh). This makes it build the pure-Python PyYAML, which
# dataforge/yamlio.py reads and writes the same (df-xbn9). A PyYAML wheel, when there is one, wins.
# CI's windows-smoke runs this script with pip refusing every other source build (df-mvls).
$env:PYYAML_FORCE_LIBYAML = "0"

function Invoke-Native([string]$Label, [scriptblock]$Cmd) {
    # Native stderr under ErrorActionPreference=Stop aborts the script in 5.1, hence Continue.
    Write-Host "==> $Label"
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Cmd 2>&1 | ForEach-Object { Write-Host "    $_" } } finally { $ErrorActionPreference = $prev }
    if ($LASTEXITCODE -ne 0) { throw "$Label failed (exit $LASTEXITCODE)" }
}

function Get-NativeLines([string]$Label, [scriptblock]$Cmd) {
    # stdout as lines; stderr is left on the console. PowerShell unwraps the result (one line
    # comes back as a string, none as $null), so callers wrap the call in @().
    $lines = @(& $Cmd)
    if ($LASTEXITCODE -ne 0) { throw "$Label failed (exit $LASTEXITCODE)" }
    return $lines
}

function Read-Json([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    return [System.IO.File]::ReadAllText($Path, $utf8) | ConvertFrom-Json
}

function Write-Json([string]$Path, $Value) {
    [System.IO.File]::WriteAllText($Path, ($Value | ConvertTo-Json -Depth 5), $utf8)
}

function Get-InstalledSource([string]$Name = "dataforge") {
    # Where the installed distribution <Name> came from, read from its direct_url.json.
    $code = @'
import json, sys
from importlib import metadata
try:
    dist = metadata.distribution(sys.argv[1])
except metadata.PackageNotFoundError:
    print(json.dumps({'kind': 'none'}))
    sys.exit(0)
raw = dist.read_text('direct_url.json')
info = json.loads(raw) if raw else {}
editable = bool(info.get('dir_info', {}).get('editable'))
print(json.dumps({
    'kind': 'editable' if editable else 'wheel',
    'version': dist.version,
    'url': info.get('url'),
    'sha256': info.get('archive_info', {}).get('hashes', {}).get('sha256'),
}))
'@
    $out = @(Get-NativeLines "read installed $Name" { & $py -P -c $code $Name })
    return ($out -join "`n") | ConvertFrom-Json
}

function Get-VenvPython {
    @(Get-NativeLines "read the venv's Python" {
        & $py -P -c "import sys; print('%d.%d' % sys.version_info[:2])"
    })[0].Trim()
}

function Use-Python([string]$Version, [string]$Backup) {
    # site-packages belong to one Python version, so another version means another venv. uv comes
    # first: the release may need a newer uv than prod has, and a failure here changes nothing.
    Invoke-Native "uv self update" { & $Uv self update }
    Invoke-Native "uv python install $Version" { & $Uv python install $Version }
    Write-Host "==> the venv moves to $Backup"
    Move-Item -LiteralPath $venv -Destination $Backup
    # --no-project: uv must not read the pyproject.toml of whatever folder this runs from.
    Invoke-Native "uv venv" { & $Uv venv --no-project --seed --python $Version $venv }
    $oldState = Join-Path $Backup "dataforge-releases"
    if (Test-Path -LiteralPath $oldState) {
        Move-Item -LiteralPath $oldState -Destination (Join-Path $venv "dataforge-releases")
    }
}

function Restore-Venv([string]$Backup) {
    # Undo Use-Python: the release history back into the old venv, minus this run's release, and
    # the old venv back in place of the new one.
    if (-not (Test-Path -LiteralPath $Backup)) { return }
    $newState = Join-Path $venv "dataforge-releases"
    if (Test-Path -LiteralPath $newState) {
        Remove-Item -Recurse -Force (Join-Path $releases $stamp) -ErrorAction SilentlyContinue
        Move-Item -LiteralPath $newState -Destination (Join-Path $Backup "dataforge-releases")
    }
    if (Test-Path -LiteralPath $venv) { Remove-Item -Recurse -Force -LiteralPath $venv }
    Move-Item -LiteralPath $Backup -Destination $venv
}

function Assert-NoVenvProcess {
    # Processes started from the venv: dataforge.exe, dataforge-gui.exe and python.exe in
    # Scripts are launchers that stay alive for the whole run, task scripts included
    # (the python task handler starts them with sys.executable).
    $prefix = $venv.TrimEnd("\") + "\"
    $procs = @(Get-CimInstance Win32_Process | Where-Object {
            $_.ProcessId -ne $PID -and (
                ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) -or
                ($_.Name -like "python*" -and $_.CommandLine -and
                    $_.CommandLine.IndexOf($prefix, [System.StringComparison]::OrdinalIgnoreCase) -ge 0))
        })
    if ($procs.Count -gt 0) {
        $procs | ForEach-Object { Write-Host ("    pid {0}  {1}  {2}" -f $_.ProcessId, $_.Name, $_.CommandLine) }
        throw "DataForge is running from $venv ($($procs.Count) process(es)). Wait for the job, or stop the API/GUI, then retry."
    }
    Write-Host "No process is running from $venv"
}

function Assert-NinhoTaskStopped {
    # The ninho server runs from the venv in the task's own session (S4U), whose processes a
    # non-elevated caller sees without path or command line: the process scan misses it, so the
    # task's state is the signal (df-8x0m.23.66).
    $prefix = $venv.TrimEnd("\") + "\"
    $ninho = Get-ScheduledTask -TaskPath "\ninho\" -TaskName "servidor" -ErrorAction SilentlyContinue
    if ($ninho -and $ninho.State -eq "Running" -and
        $ninho.Actions[0].Arguments.IndexOf($prefix.TrimEnd("\") + '"', [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
        throw "The ninho server runs from $venv (task \ninho\servidor). Stop it (scripts/prod/ninho-task.ps1 -Stop), retry, then start it again (-Start)."
    }
    Write-Host "The task \ninho\servidor is not running from $venv"
}

function Assert-NoRunRows {
    # Run-level rows of the global database (JobRunORM, dataforge/db.py).
    if (-not $DataForgeHome) {
        Write-Warning "DATAFORGE_HOME is not set and -DataForgeHome was not given: job_runs not checked."
        return
    }
    $db = Join-Path $DataForgeHome "dataforge.db"
    if (-not (Test-Path -LiteralPath $db)) {
        Write-Host "No global database at ${db}: no run rows to check"
        return
    }
    $code = @'
import pathlib, sqlite3, sys
conn = sqlite3.connect(pathlib.Path(sys.argv[1]).resolve().as_uri() + '?mode=ro', uri=True)
tables = [r[0] for r in conn.execute('select name from sqlite_master where type = ?', ('table',))]
if 'job_runs' in tables:
    query = 'select id, workspace, job, status, started_at from job_runs where status in (?, ?)'
    for row in conn.execute(query, ('running', 'pending')):
        print(' | '.join(str(v) for v in row))
'@
    $rows = @(Get-NativeLines "read job_runs" { & $py -P -c $code $db })
    if ($rows.Count -eq 0) {
        Write-Host "No 'running'/'pending' row in $db"
        return
    }
    $rows | ForEach-Object { Write-Host "    $_" }
    if ($IgnoreRunRows) {
        Write-Warning "$($rows.Count) unfinished job_runs row(s) ignored (-IgnoreRunRows)."
        return
    }
    throw "$($rows.Count) job_runs row(s) are 'running'/'pending' in $db. If they are leftovers of a killed process, retry with -IgnoreRunRows."
}

function Save-Freeze([string]$Path) {
    $lines = @(Get-NativeLines "pip freeze" { & $py -P -m pip freeze --disable-pip-version-check })
    [System.IO.File]::WriteAllLines($Path, [string[]]$lines, $utf8)
}

function Install-Wheels([string[]]$Paths) {
    $extra = @()
    if ($Constraints) { $extra = @("-c", (Resolve-Path -LiteralPath $Constraints).Path) }
    foreach ($req in $Requirements) { $extra += @("-r", (Resolve-Path -LiteralPath $req).Path) }
    # A version may stay the same, so pip would keep the installed copy without --force-reinstall.
    Invoke-Native "pip install (the release's wheels only)" {
        & $py -P -m pip install --disable-pip-version-check --force-reinstall --no-deps @Paths
    }
    Invoke-Native "pip install (dependencies and -Requirements)" {
        & $py -P -m pip install --disable-pip-version-check @extra @Paths
    }
}

function Remove-LocalDistributions {
    # The distributions installed from a local file or folder (direct_url.json with a file: URL).
    $code = @'
import json
from importlib import metadata
for dist in metadata.distributions():
    raw = dist.read_text('direct_url.json')
    if raw and json.loads(raw).get('url', '').startswith('file:'):
        print(dist.metadata['Name'])
'@
    $names = @(Get-NativeLines "read the distributions installed from a file" { & $py -P -c $code })
    if ($names.Count -eq 0) { return }
    Invoke-Native "pip uninstall ($($names -join ', '))" {
        & $py -P -m pip uninstall --disable-pip-version-check -y @names
    }
}

function Get-ReleaseSha([string[]]$Shas) {
    # One wheel keeps the id it always had; several get one sha256 of their sorted sha256s.
    if ($Shas.Count -eq 1) { return $Shas[0] }
    $text = [System.Text.Encoding]::ASCII.GetBytes((($Shas | Sort-Object) -join "`n"))
    $hash = [System.Security.Cryptography.SHA256]::Create().ComputeHash($text)
    return (($hash | ForEach-Object { $_.ToString("x2") }) -join "")
}

function Get-ReleaseWheels($Release) {
    # A release recorded before df-8x0m.23.14.8.1 names one wheel, in the field `wheel`.
    if ($Release.wheels) { return @($Release.wheels) }
    return @($Release.wheel)
}

function Restore-Freeze([string]$FreezePath) {
    # The release's own distributions (a file URL, or "-e ...") are installed from their wheels or
    # source, never from the freeze.
    $deps = @([System.IO.File]::ReadAllLines($FreezePath, $utf8) |
            Where-Object { $_ -and $_ -notmatch "^(-e |dataforge[ =@]|\S+ @ file:)" })
    $tmp = Join-Path $env:TEMP ("dataforge-freeze-" + [guid]::NewGuid().ToString("N") + ".txt")   # one per run: two runs in one second shared the name (df-jx43q)
    [System.IO.File]::WriteAllLines($tmp, [string[]]$deps, $utf8)
    try { Invoke-Native "pip install (dependencies of the release)" { & $py -P -m pip install --disable-pip-version-check -r $tmp } }
    finally { Remove-Item -Force $tmp -ErrorAction SilentlyContinue }
}

function Assert-Installed([bool]$ExpectEditable) {
    Invoke-Native "pip check" { & $py -P -m pip check --disable-pip-version-check }
    $src = Get-InstalledSource
    $want = if ($ExpectEditable) { "editable" } else { "wheel" }
    if ($src.kind -ne $want) { throw "dataforge is installed as '$($src.kind)', expected '$want'" }
    Invoke-Native "dataforge --help" { & (Join-Path $venv "Scripts\dataforge.exe") --help | Out-Null }
    return $src
}

$ninhoScripts = @("start-ninho.ps1", "register-ninho-task.ps1")

function Copy-NinhoScripts([string]$From, [string]$To) {
    New-Item -ItemType Directory -Force -Path $To | Out-Null
    foreach ($name in $ninhoScripts) {
        Copy-Item -Force -LiteralPath (Join-Path $From $name) -Destination $To
    }
}

function Install-NinhoScripts([string]$From) {
    # The task \ninho\servidor runs start-ninho.ps1 from this folder, so its path never changes.
    if (-not $DataForgeHome) {
        Write-Warning "DATAFORGE_HOME is not set and -DataForgeHome was not given: the ninho server's scripts were not installed."
        return
    }
    $target = Join-Path $DataForgeHome "ninho-servidor"
    Copy-NinhoScripts $From $target
    Write-Host "The ninho server's scripts are in $target"
}

# --- main -----------------------------------------------------------------------------------
$venv = (Resolve-Path -LiteralPath $VenvPath).Path
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $py)) { throw "not a Windows venv: $py is missing" }
if (-not $StateDir) { $StateDir = Join-Path $venv "dataforge-releases" }
$releases = Join-Path $StateDir "releases"
$currentFile = Join-Path $StateDir "current.json"
$previousFile = Join-Path $StateDir "previous.json"
$attemptFile = Join-Path $StateDir "attempt.json"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"

# Refused, nothing changed, so the caller retries later instead of rolling back: exit 5 while a
# job runs, exit 3 while something else runs from the venv. Any other failure exits 1, possibly
# after changing the venv.
try { Assert-NoRunRows } catch { Write-Host "REFUSED: $_"; exit 5 }
try {
    Assert-NoVenvProcess
    if (-not $Check) { Assert-NinhoTaskStopped }
} catch { Write-Host "REFUSED: $_"; exit 3 }
if ($Check) {
    Write-Host "CHECK OK: nothing refuses an update of $venv"
    exit 0
}
New-Item -ItemType Directory -Force -Path $releases | Out-Null

if ($Rollback) {
    # An install that failed left attempt.json: the venv holds a release that was never recorded,
    # and the one to return to is the one that install was replacing.
    $attempt = Read-Json $attemptFile
    $target = if ($attempt) { $attempt } else { Read-Json $previousFile }
    if (-not $target) { throw "nothing to roll back to: $previousFile does not exist" }
    $current = Read-Json $currentFile
    Write-Host "Rolling back to $($target.id) ($($target.kind), installed $($target.installed_at))"
    # @(): a function returns a one-element array unwrapped, and a string splats one character per
    # argument. What the rollback installs must exist before anything is uninstalled.
    $targetWheels = @(if ($target.kind -eq "editable") { $target.source } else { Get-ReleaseWheels $target })
    foreach ($path in $targetWheels) {
        if (-not $path -or -not (Test-Path -LiteralPath $path)) { throw "the release $($target.id) lacks $path; nothing changed" }
    }
    Remove-LocalDistributions
    if ($target.kind -eq "editable") {
        Invoke-Native "pip install -e" { & $py -P -m pip install --disable-pip-version-check --no-deps -e $target.source }
    } else {
        Invoke-Native "pip install (the release's wheels only)" {
            & $py -P -m pip install --disable-pip-version-check --force-reinstall --no-deps @targetWheels
        }
    }
    Restore-Freeze $target.freeze
    Assert-Installed ($target.kind -eq "editable") | Out-Null
    if ($target.ninho_scripts -and (Test-Path -LiteralPath $target.ninho_scripts)) {
        Install-NinhoScripts $target.ninho_scripts
    } else {
        Write-Host "The release $($target.id) kept no copy of the ninho server's scripts: those in place stay."
    }
    Write-Json $currentFile $target
    if ($attempt) {
        # The release that failed was never recorded: previous.json stays as it is.
        Remove-Item -Force $attemptFile
    } elseif ($current) {
        # Swap, so a second -Rollback returns to the release just left.
        Write-Json $previousFile $current
    } else {
        Remove-Item -Force $previousFile
    }
    Write-Host "ROLLBACK OK: $($target.id)"
    exit 0
}

# A Python move is undone on any failure until the release is recorded: the old venv comes back
# whole and the exit code is 4, so deploy.sh does not roll back a prod that did not change.
$backup = $null
if ($Python) {
    $have = Get-VenvPython
    if ($have -ne $Python) {
        Write-Host "==> the venv runs Python $have, the release needs $Python"
        $backup = "$venv.py$have-$stamp"
    }
}
try {
    if ($backup) {
        Use-Python $Python $backup
        New-Item -ItemType Directory -Force -Path $releases | Out-Null
    }

    # What -Rollback returns to: the release recorded as current, or, on the first run, the
    # install found in the venv (an editable one is restored with pip install -e). attempt.json
    # names it until this release is recorded, so a failure from here on rolls back to it.
    $previous = Read-Json $currentFile
    if ($previous) { Write-Json $attemptFile $previous } else { Remove-Item -Force $attemptFile -ErrorAction SilentlyContinue }

    $releaseDir = Join-Path $releases $stamp
    New-Item -ItemType Directory -Path $releaseDir | Out-Null
    $before = Get-InstalledSource
    $freezeBefore = Join-Path $releaseDir "freeze-before.txt"
    Save-Freeze $freezeBefore
    Write-Host "Installed now: $($before.kind) $($before.version) $($before.url)"

    # -File hands "a.whl,b.whl" over as one string: it is split here (a wheel's name holds no comma).
    $wheelPaths = @()
    $shas = @()
    foreach ($given in @($Wheel | ForEach-Object { $_ -split "," } | Where-Object { $_ })) {
        $src = (Resolve-Path -LiteralPath $given).Path
        Copy-Item -LiteralPath $src -Destination $releaseDir
        $wheelPaths += Join-Path $releaseDir (Split-Path $src -Leaf)
        $shas += (Get-FileHash -LiteralPath $wheelPaths[-1] -Algorithm SHA256).Hash.ToLower()
    }
    $sha = Get-ReleaseSha $shas

    if (-not $previous -and $before.kind -eq "editable") {
        $source = ([System.Uri]$before.url).LocalPath
        $previous = [ordered]@{
            id = "editable"; kind = "editable"; source = $source; wheels = @(); commit = $null
            sha256 = $null; ref = $null; freeze = $freezeBefore; installed_at = $null
        }
        Write-Json $attemptFile $previous
    }

    Remove-LocalDistributions
    Install-Wheels $wheelPaths
    Assert-Installed $false | Out-Null
    for ($i = 0; $i -lt $wheelPaths.Count; $i++) {
        # A wheel's file name starts with its distribution's name (PEP 427).
        $name = (Split-Path $wheelPaths[$i] -Leaf).Split("-")[0]
        $got = (Get-InstalledSource $name).sha256
        if ($got -ne $shas[$i]) { throw "installed $name sha256 $got differs from its wheel's $($shas[$i])" }
    }
    $freezeAfter = Join-Path $releaseDir "freeze.txt"
    Save-Freeze $freezeAfter
    $keptScripts = Join-Path $releaseDir "ninho-servidor"
    Copy-NinhoScripts $PSScriptRoot $keptScripts

    $id = "sha256-" + $sha.Substring(0, 12)
    $current = [ordered]@{
        id = $id; kind = "wheel"; source = $null; wheels = $wheelPaths; commit = $null
        sha256 = $sha; ref = $null; freeze = $freezeAfter; installed_at = (Get-Date).ToString("s")
        constraints = $(if ($Constraints) { (Resolve-Path -LiteralPath $Constraints).Path } else { $null })
        requirements = @($Requirements | ForEach-Object { (Resolve-Path -LiteralPath $_).Path })
        ninho_scripts = $keptScripts
    }
} catch {
    if (-not $backup) { throw }
    Write-Host "FAILED: $_"
    Remove-Item -Force $attemptFile -ErrorAction SilentlyContinue
    Restore-Venv $backup
    Write-Host "The venv is back on Python $have, as it was; nothing changed."
    exit 4
}
if ($previous) { Write-Json $previousFile $previous }
Write-Json $currentFile $current
Remove-Item -Force $attemptFile -ErrorAction SilentlyContinue
Install-NinhoScripts $PSScriptRoot
$from = if ($previous) { $previous.id } else { "none" }
Write-Host "UPDATE OK: $id (was: $from). Roll back with -Rollback."
