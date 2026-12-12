"""Registration of triggers and job schedules in the OS scheduler: Task Scheduler (Windows/WSL),
launchd (macOS), crontab (Linux). Called by the CLI and the API."""
import base64
import html
import os
import platform
import shlex
import subprocess
import sys
import sysconfig
from datetime import datetime
from pathlib import Path
from dataforge.compat import data_dir, valid_name
from dataforge.cron import CRON_FIELDS, shift_cron

_POWERSHELL = "powershell.exe"


_DOW_NAMES = {
    "0": "Sunday", "7": "Sunday",
    "1": "Monday", "2": "Tuesday", "3": "Wednesday",
    "4": "Thursday", "5": "Friday", "6": "Saturday",
}

_DOW_ORDER = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def _expand_dow(field: str) -> list[str]:
    days: set[str] = set()
    for part in field.split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            for i in range(int(a), int(b) + 1):
                name = _DOW_NAMES.get(str(i))
                if name is None:
                    raise ValueError(f"Invalid day-of-week value: {i}")
                days.add(name)
        else:
            name = _DOW_NAMES.get(part.strip())
            if name is None:
                raise ValueError(f"Invalid day-of-week value: {part.strip()!r}")
            days.add(name)
    return [d for d in _DOW_ORDER if d in days]


def _cron_to_ps_trigger(cron: str) -> str:
    """Translate a cron expression to a New-ScheduledTaskTrigger argument string."""
    parts = cron.strip().split()
    if len(parts) != CRON_FIELDS:
        raise ValueError(f"Invalid cron expression (need 5 fields): {cron!r}")
    minute, hour, dom, month, dow = parts
    if not minute.isdigit() or not hour.isdigit():
        raise ValueError(
            f"Unsupported cron expression: {cron!r}. "
            "Minute and hour must be plain integers."
        )
    at_time = f"{int(hour):02d}:{int(minute):02d}"
    if dom == "*" and month == "*" and dow == "*":
        return f'-Daily -At "{at_time}"'
    if dom == "*" and month == "*":
        days = _expand_dow(dow)
        return f'-Weekly -DaysOfWeek {",".join(days)} -At "{at_time}"'
    raise ValueError(
        f"Unsupported cron expression: {cron!r}. "
        "Only daily ('M H * * *') and weekly ('M H * * DOW') patterns are supported."
    )


def _check_scheduler_names(**names: str) -> None:
    """Raise ValueError unless every name is a valid_name. Called by every function that puts a
    workspace, trigger or job name into an OS scheduler command: whatever the caller (API
    reconcile, CLI), an unsafe name never reaches PowerShell, bash, crontab or a plist (df-utq8)."""
    for kind, value in names.items():
        if not valid_name(value):
            raise ValueError(f"invalid {kind} name for the OS scheduler: {value!r} "
                             "(only letters, digits, '-' and '_')")


def _is_wsl() -> bool:
    """True when running inside Windows Subsystem for Linux."""
    return "microsoft" in platform.release().lower()


def _register_crontab(workspace: str, trigger_name: str, cron: str, cmd: str) -> None:
    """Register a trigger in the user crontab (Linux). Delete+recreate contract (D-05)."""
    _check_scheduler_names(workspace=workspace, trigger=trigger_name)
    marker = f"# DataForge:{workspace}:{trigger_name}"
    result = subprocess.run(["crontab", "-l"], capture_output=True, text=True, check=False)
    # crontab -l exits non-zero on empty crontab — treat both as "no existing" (T-01.5-06)
    existing = result.stdout if result.returncode == 0 else ""
    lines = [ln for ln in existing.splitlines() if marker not in ln]
    lines.append(f"{cron} {cmd}  {marker}")
    new_crontab = "\n".join(lines) + "\n"
    subprocess.run(["crontab", "-"], input=new_crontab, text=True, check=True)


def _deregister_crontab(workspace: str, trigger_name: str) -> None:
    """Remove a trigger entry from the user crontab."""
    _check_scheduler_names(workspace=workspace, trigger=trigger_name)
    marker = f"# DataForge:{workspace}:{trigger_name}"
    result = subprocess.run(["crontab", "-l"], capture_output=True, text=True, check=False)
    existing = result.stdout if result.returncode == 0 else ""
    lines = [ln for ln in existing.splitlines() if marker not in ln]
    subprocess.run(["crontab", "-"], input="\n".join(lines) + "\n", text=True, check=True)


# StartCalendarInterval key and accepted range for each cron field, in cron order.
_LAUNCHD_FIELDS = (("Minute", 0, 59), ("Hour", 0, 23), ("Day", 1, 31), ("Month", 1, 12),
                   ("Weekday", 0, 7))


def _cron_to_launchd_interval(cron: str) -> dict[str, int]:
    """Translate a cron expression to a launchd StartCalendarInterval dict.

    A '*' field is left out (launchd treats a missing key as "every"); a plain integer becomes
    its key. Steps, lists, ranges and names have no single-dict form, so they raise ValueError
    instead of being dropped, which would make the job fire more often than asked (df-vo3x.1).
    Day and Weekday may both be set: launchd starts the job when either matches, as cron does.
    """
    parts = cron.strip().split()
    if len(parts) != len(_LAUNCHD_FIELDS):
        raise ValueError(f"Invalid cron expression (need 5 fields): {cron!r}")
    cal: dict[str, int] = {}
    for value, (key, low, high) in zip(parts, _LAUNCHD_FIELDS, strict=True):
        if value == "*":
            continue
        if not value.isdigit() or not low <= int(value) <= high:
            raise ValueError(
                f"Unsupported cron expression for launchd: {cron!r}. "
                f"Each field must be '*' or a plain integer; {key} {value!r} is not "
                f"(allowed {low}-{high})."
            )
        cal[key] = int(value)
    return cal


def _xml_text(text: str) -> str:
    """*text* safe inside a plist element. html.escape, not xml.sax.saxutils: that one loads
    urllib.request, ssl and email, ~40 ms of every Windows `dataforge` start (df-8x0m.23.18)."""
    return html.escape(text, quote=False)


def _register_launchd(
    workspace: str, trigger_name: str, cron: str, dataforge_bin: str | list[str], home: str
) -> None:
    """Register a trigger with macOS launchd. Delete+recreate contract (D-05)."""
    _check_scheduler_names(workspace=workspace, trigger=trigger_name)
    cal = _cron_to_launchd_interval(cron)

    cal_items = "\n".join(
        f"                <key>{k}</key>\n                <integer>{v}</integer>"
        for k, v in cal.items()
    )
    program = "\n".join(f"        <string>{_xml_text(t)}</string>"
                         for t in _command_tokens(dataforge_bin))
    label = f"com.dataforge.{workspace}.{trigger_name}"
    plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{_xml_text(label)}</string>
    <key>ProgramArguments</key>
    <array>
{program}
        <string>scheduled-run</string>
        <string>--</string>
        <string>{_xml_text(workspace)}</string>
        <string>{_xml_text(trigger_name)}</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>DATAFORGE_HOME</key>
        <string>{home}</string>
    </dict>
    <key>StartCalendarInterval</key>
    <dict>
{cal_items}
    </dict>
</dict>
</plist>
"""
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    plist_path.write_text(plist_content, encoding="utf-8")

    # Delete+recreate: unload (ignore failure) then load
    subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True, check=False)
    subprocess.run(["launchctl", "load", str(plist_path)], check=True)


def _deregister_launchd(workspace: str, trigger_name: str) -> None:
    """Unload and remove a launchd plist for the given trigger."""
    _check_scheduler_names(workspace=workspace, trigger=trigger_name)
    label = f"com.dataforge.{workspace}.{trigger_name}"
    plist_path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True, check=False)
    plist_path.unlink(missing_ok=True)


def _dataforge_command() -> list[str]:
    """The command an OS scheduler runs to start THIS DataForge installation.

    The console script installed next to the running interpreter (its venv's Scripts/ or bin/),
    or, without one, the interpreter itself with ``-m dataforge.cli``. Not ``shutil.which``: the
    first ``dataforge`` on PATH can belong to another venv, so re-registering from a shell with
    a different PATH would silently repoint the OS task at that venv (df-18s6). Returned as separate
    tokens so a shell never reads ``python -m dataforge.cli`` as one file name (df-3ul).
    """
    script = Path(sysconfig.get_path("scripts")) / ("dataforge.exe" if os.name == "nt" else "dataforge")
    if script.is_file():
        return [str(script)]
    return [sys.executable, "-m", "dataforge.cli"]


def _command_tokens(dataforge_bin: str | list[str]) -> list[str]:
    """A single executable path, or the token list of :func:`_dataforge_command`."""
    return [dataforge_bin] if isinstance(dataforge_bin, str) else list(dataforge_bin)


def _ps_literal(value: str) -> str:
    """A PowerShell single-quoted string literal: nothing inside it is expanded."""
    return "'" + value.replace("'", "''") + "'"


# Task Scheduler logon for every DataForge task (df-18s6). S4U runs the task as the registering
# user whether or not that user is logged on, without storing or asking for a password, in a
# non-interactive session (no console window a user can close: the 0xC000013A exit of
# 2026-11-11). It has no network credentials (SMB shares, mapped drives, Windows-integrated auth)
# and no DPAPI/EFS: a task that needs those must not run under it. Plain HTTPS and local files work.
_S4U = "S4U"
_INTERACTIVE = "Interactive"
# The HRESULT Register-ScheduledTask reports when the caller may not register the task as asked;
# an administrator under UAC gets it for S4U from a non-elevated process. Not localised.
_ACCESS_DENIED = "0x80070005"
_CURRENT_USER_PS = "([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)"
# Battery flags: df-413. No -RestartCount/-RestartInterval: Task Scheduler does not restart a task
# whose action exits non-zero (checked on Windows 11, df-muzy), so it would not retry a failed run.
_WINDOWS_TASK_SETTINGS = (
    "$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable "
    "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries"
)


def _windows_action_line(dataforge_bin: str | list[str], home: str, args: list[str]) -> str:
    """The New-ScheduledTaskAction line that runs ``dataforge <args>`` with DATAFORGE_HOME=home:
    through wsl.exe + bash when DataForge lives in WSL, else through powershell.exe."""
    tokens = _command_tokens(dataforge_bin)
    if _is_wsl():
        wsl_cmd = " ".join([f"DATAFORGE_HOME={shlex.quote(str(home))}",
                            *(shlex.quote(t) for t in [*tokens, *args])])
        executable, argument = "wsl.exe", f'-e bash -c "{wsl_cmd}"'
    else:
        call = " ".join(["&", *(_ps_literal(t) for t in [*tokens, *args])])
        win_cmd = f"$env:DATAFORGE_HOME={_ps_literal(str(home))}; {call}"
        executable, argument = "powershell.exe", f'-NoProfile -NonInteractive -Command "{win_cmd}"'
    return (f"$action = New-ScheduledTaskAction -Execute '{executable}' "
            f"-Argument {_ps_literal(argument)}")


def _windows_register_script(task_name: str, action_line: str, trigger_args: str, logon: str) -> str:
    return "\n".join([
        action_line,
        f"$trigger = New-ScheduledTaskTrigger {trigger_args}",
        _WINDOWS_TASK_SETTINGS,
        f"$principal = New-ScheduledTaskPrincipal -UserId {_CURRENT_USER_PS} "
        f"-LogonType {logon} -RunLevel Limited",
        f"Register-ScheduledTask -TaskName {_ps_literal(task_name)} -Action $action "
        "-Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null",
    ])


def _run_powershell(script: str) -> subprocess.CompletedProcess:
    return subprocess.run([_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, text=True, check=False)


def _run_powershell_elevated(script: str) -> bool:
    """Run *script* in an elevated PowerShell after the UAC consent prompt (the same prompt
    _ensure_task_scheduler_history uses). False when declined, unavailable or failed."""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    launcher = (
        "$ErrorActionPreference='Stop'; try { "
        "$p = Start-Process -FilePath 'powershell.exe' "
        f"-ArgumentList @('-NoProfile','-NonInteractive','-EncodedCommand','{encoded}') "
        "-Verb RunAs -Wait -PassThru -WindowStyle Hidden; "
        "exit $p.ExitCode } catch { exit 1 }"
    )
    return _run_powershell(launcher).returncode == 0


def _register_windows_scheduled_task(
    task_name: str, action_line: str, trigger_args: str, rerun_hint: str
) -> str | None:
    """Register (or replace) a Task Scheduler task that runs whether or not the user is logged
    on (S4U, df-18s6). Returns a warning, or None when the task got the S4U logon.

    An administrator under UAC may not register S4U from a non-elevated process: then the UAC
    consent prompt is shown once; if it is declined or there is no desktop, the task is still
    registered, as 'only when the user is logged on', and the warning says how to fix it. Never
    a password. From WSL the task runs wsl.exe, which is not known to work in a non-interactive
    S4U session, so it keeps the interactive logon and says so.
    """
    if _is_wsl():
        result = _run_powershell(_windows_register_script(task_name, action_line, trigger_args,
                                                          _INTERACTIVE))
        if result.returncode != 0:
            raise RuntimeError(f"Task Scheduler registration failed:\n{result.stderr}")
        return (f"Task '{task_name}' was registered from WSL, so it runs only while you are "
                "logged on to Windows. Register it from DataForge installed on Windows to run it "
                "when you are logged off.")
    s4u = _windows_register_script(task_name, action_line, trigger_args, _S4U)
    result = _run_powershell(s4u)
    if result.returncode == 0:
        return None
    if _ACCESS_DENIED not in result.stderr:
        raise RuntimeError(f"Task Scheduler registration failed:\n{result.stderr}")
    if _run_powershell_elevated(s4u):
        return None
    fallback = _run_powershell(_windows_register_script(task_name, action_line, trigger_args,
                                                        _INTERACTIVE))
    if fallback.returncode != 0:
        raise RuntimeError(f"Task Scheduler registration failed:\n{fallback.stderr}")
    return (f"Task '{task_name}' runs only while you are logged on: Windows needs administrator "
            "permission to register it to run when you are logged off, and the elevation prompt "
            f"was declined or unavailable. To fix it, run in an elevated terminal:\n    {rerun_hint}")


def _register_windows_trigger(
    workspace: str, trigger_name: str, cron: str, dataforge_bin: str | list[str], home: str
) -> str | None:
    """Register a trigger with Windows Task Scheduler. Delete+recreate (D-05). Returns a warning
    (see _register_windows_scheduled_task) or None."""
    _check_scheduler_names(workspace=workspace, trigger=trigger_name)
    trigger_args = _cron_to_ps_trigger(cron)
    task_name = f"DataForge\\{workspace}\\trigger\\{trigger_name}"
    action_line = _windows_action_line(dataforge_bin, home,
                                       ["scheduled-run", "--", workspace, trigger_name])
    rerun = " ".join([*_command_tokens(dataforge_bin), "register-triggers", workspace,
                      "--trigger", trigger_name])
    return _register_windows_scheduled_task(task_name, action_line, trigger_args, rerun)


def _deregister_windows_trigger(workspace: str, trigger_name: str) -> None:
    """Remove a Windows Task Scheduler task for the given trigger.

    Unregister-ScheduledTask does NOT split a path-qualified -TaskName the way
    Register-ScheduledTask does, so the folder must be passed separately as
    -TaskPath or the lookup silently misses and the task is orphaned (df-413).
    """
    _check_scheduler_names(workspace=workspace, trigger=trigger_name)
    task_path = f"\\DataForge\\{workspace}\\trigger\\"
    ps_script = (
        f"Unregister-ScheduledTask -TaskName '{trigger_name}' -TaskPath '{task_path}' "
        f"-Confirm:$false -ErrorAction SilentlyContinue"
    )
    subprocess.run(
        [_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", ps_script],
        capture_output=True, text=True, check=False,
    )


def _ensure_task_scheduler_history() -> str | None:
    """Enable the Windows TaskScheduler Operational log (df-413).

    Machine-global and admin-only, so best-effort and only ever runs when the
    log is actually disabled:

    1. If already enabled, no-op.
    2. Try a direct enable (succeeds silently when DataForge is already elevated).
    3. Otherwise ask the user for permission via a UAC elevation prompt
       (``Start-Process -Verb RunAs``). The prompt only appears here, never on
       subsequent trigger creates once the log is on.
    4. If the user declines or there is no interactive desktop, fall back to an
       actionable warning.
    """
    log = "Microsoft-Windows-TaskScheduler/Operational"
    enable_cmd = f'wevtutil sl "{log}" /e:true'
    elevate_ps = (
        "$ErrorActionPreference='Stop'; "
        "try { "
        f"$p = Start-Process -FilePath 'wevtutil.exe' "
        f"-ArgumentList @('sl','{log}','/e:true') "
        "-Verb RunAs -Wait -PassThru -WindowStyle Hidden; "
        "exit $p.ExitCode } catch { exit 1 }"
    )
    try:
        query = subprocess.run(
            ["wevtutil.exe", "gl", log], capture_output=True, text=True, check=False
        )
        if query.returncode == 0 and "enabled: true" in query.stdout.lower():
            return None
        enabled = subprocess.run(
            ["wevtutil.exe", "sl", log, "/e:true"], capture_output=True, text=True, check=False
        )
        if enabled.returncode == 0:
            return None
        # Not already admin: ask the user for permission (UAC consent prompt).
        elevated = subprocess.run(
            [_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", elevate_ps],
            capture_output=True, text=True, check=False,
        )
        if elevated.returncode == 0:
            return None
    except Exception:  # noqa: BLE001, S110 -- best effort: any failure ends in the warning below
        pass
    return (
        "Task Scheduler history is disabled and DataForge could not enable it "
        "(administrator permission was declined or unavailable). To record "
        "scheduled-run successes and failures, approve the elevation prompt next "
        f"time, or run this in an elevated terminal:\n    {enable_cmd}"
    )


def _utc_cron_to_local(cron: str) -> str:
    """Shift a cron from UTC to the current OS-local time (dataforge.cron.shift_cron).

    DataForge stores cron in UTC, but OS schedulers (schtasks, launchd, crond)
    interpret cron fields in local time, so we materialize the offset into the
    fields at registration time. Re-register after DST transitions to stay accurate.
    """
    offset = datetime.now().astimezone().utcoffset()
    if offset is None:
        return cron
    return shift_cron(cron, offset)


def _platform_check_cron(cron: str) -> None:
    """Raise ValueError when this machine's OS scheduler cannot run *cron* (stored in UTC) as
    written, so a caller can refuse it before saving or deregistering anything (df-vo3x.3).

    Only a 5-field cron can be shifted from UTC to local time, and only what the platform's
    translator accepts can be registered: Task Scheduler takes daily and weekly, launchd one
    StartCalendarInterval, crontab any 5-field cron.
    """
    if len(cron.strip().split()) != CRON_FIELDS:
        raise ValueError(f"Unsupported cron expression: {cron!r}. "
                         "The OS scheduler needs the 5 fields 'M H DOM MON DOW'.")
    local = _utc_cron_to_local(cron)
    if platform.system() == "Windows" or _is_wsl():
        _cron_to_ps_trigger(local)
    elif platform.system() == "Darwin":
        _cron_to_launchd_interval(local)


def _platform_register_trigger(workspace: str, trigger_name: str, cron: str) -> str | None:
    """Dispatch to platform-specific OS trigger registration.

    Cron is stored in UTC; OS schedulers fire in local time, so shift at the boundary.
    Returns a non-fatal warning string (or None) for the caller to surface.
    """
    _check_scheduler_names(workspace=workspace, trigger=trigger_name)
    command = _dataforge_command()
    home = str(data_dir())
    cron = _utc_cron_to_local(cron)

    if platform.system() == "Windows" or _is_wsl():
        warnings = [_register_windows_trigger(workspace, trigger_name, cron, command, home),
                    _ensure_task_scheduler_history()]
        return "\n\n".join(w for w in warnings if w) or None
    if platform.system() == "Darwin":
        _register_launchd(workspace, trigger_name, cron, command, home)
    else:  # Linux
        cmd = " ".join([f"DATAFORGE_HOME={shlex.quote(str(home))}",
                        *(shlex.quote(t) for t in [*command, "scheduled-run", "--", workspace,
                                                    trigger_name])])
        _register_crontab(workspace, trigger_name, cron, cmd)
    return None


def _platform_deregister_trigger(workspace: str, trigger_name: str) -> None:
    """Dispatch to platform-specific OS trigger deregistration."""
    _check_scheduler_names(workspace=workspace, trigger=trigger_name)
    if platform.system() == "Windows" or _is_wsl():
        _deregister_windows_trigger(workspace, trigger_name)
    elif platform.system() == "Darwin":
        _deregister_launchd(workspace, trigger_name)
    else:  # Linux
        _deregister_crontab(workspace, trigger_name)


def _register_windows_task(workspace: str, job_name: str, cron: str) -> str | None:
    """Register a job schedule (schedule-sync) with the same logon and settings as a trigger."""
    _check_scheduler_names(workspace=workspace, job=job_name)
    command = _dataforge_command()
    trigger_args = _cron_to_ps_trigger(cron)
    task_name = f"DataForge\\{workspace}\\{job_name}"
    action_line = _windows_action_line(command, str(data_dir()), ["run", "--", workspace, job_name])
    rerun = " ".join([*command, "schedule-sync"])
    return _register_windows_scheduled_task(task_name, action_line, trigger_args, rerun)
