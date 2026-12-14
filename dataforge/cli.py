import contextlib
import json
import os
import subprocess
import sys
import time
import typer
from importlib import metadata
from pathlib import Path
from typing import Annotated, Optional
from pydantic import ValidationError
from rich.console import Console
from rich import print as rprint
from rich.markup import escape as rich_escape
from dataforge import instance
from dataforge.run_states import REFUSED
from dataforge.compat import (
    ALLOWED_HOSTS_ENV, DEFAULT_API_PORT, PORT_ENV, api_port, set_api_port, resolve_workspace, resolve_db, data_dir, db_url,
    REGISTRY_FILE, WORKSPACE_FILE, list_workspaces, workspace_db, workspace_name,
)
from dataforge.dag import topological_levels
from dataforge.runlock import WorkspaceBusy
from dataforge.parser import load_connections, load_jobs, load_triggers, load_workspace
from dataforge.scheduling import (
    _cron_to_ps_trigger, _dataforge_command, _platform_check_cron, _platform_deregister_trigger,
    _platform_register_trigger, _register_windows_task,
)

app = typer.Typer(help="DataForge — workspace local de engenharia de dados")
jobs_app = typer.Typer(help="Gerenciar jobs")
execucoes_app = typer.Typer(help="Ver histórico de execuções")
app.add_typer(jobs_app, name="jobs")
app.add_typer(execucoes_app, name="execucoes")

console = Console()


def _print_version(wanted: bool) -> None:
    if wanted:
        print(f"dataforge {metadata.version('dataforge')}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[bool, typer.Option("--version", callback=_print_version, is_eager=True,
                                          help="Mostra a versão instalada do dataforge e sai")] = False,
) -> None:
    # Empty on purpose: it only holds the global options; --version acts in its own callback, and a
    # docstring here would replace the app's help text.
    pass


_WORKSPACE_HELP = "Nome do workspace (registrado em workspaces.yaml, ou a pasta workspaces/<nome>)"
_DB_FILE = "dataforge.db"


def _field_errors(where: str, e: ValidationError) -> list[str]:
    return [f"{where}: campo '{'.'.join(str(x) for x in err['loc'])}' — {err['msg']}" for err in e.errors()]


def _check_workspace_yaml(workspace_path: Path) -> list[str]:
    try:
        ws = load_workspace(workspace_path)
    except ValidationError as e:
        return _field_errors(WORKSPACE_FILE, e)
    except FileNotFoundError:
        return [f"{WORKSPACE_FILE} não encontrado"]
    rprint(f"[green]✓[/green] {WORKSPACE_FILE} — {ws.name}")
    return []


def _check_jobs(workspace_path: Path) -> tuple[list, list[str]]:
    """The jobs that loaded (none if any job failed to load), and the load errors."""
    try:
        jobs = load_jobs(workspace_path)
    except ValidationError as e:
        return [], _field_errors("jobs/", e)
    except Exception as e:
        return [], [f"jobs/: {e}"]
    rprint(f"[green]✓[/green] jobs/ — {len(jobs)} job(s) carregados")
    for job in jobs:
        rprint(f"  [cyan]{job.name}[/cyan] — {len(job.tasks)} task(s)")
    return jobs, []


def _check_connections(workspace_path: Path) -> list[str]:
    try:
        conns = load_connections(workspace_path)
    except Exception as e:
        return [f"connections.yaml: {e}"]
    rprint(f"[green]✓[/green] connections.yaml — {len(conns)} conexão(ões)")
    return []


def _check_job_graphs(jobs: list) -> list[str]:
    """Per job: its task graph has no cycle, and every task.job names a job that exists."""
    errors = []
    job_names = {j.name for j in jobs}
    for job in jobs:
        try:
            topological_levels(job.tasks)
        except ValueError as e:
            errors.append(f"job '{job.name}': {e}")
        errors += [f"job '{job.name}', task '{task.name}': job referenciado '{task.job}' não existe"
                   for task in job.tasks if task.job and task.job not in job_names]
    return errors


@app.command()
def validate(
    workspace: Optional[str] = typer.Option(None, "--workspace", "-w", help=_WORKSPACE_HELP),
):
    """Valida todos os YAMLs do workspace."""
    try:
        workspace_path = resolve_workspace(workspace)
    except ValueError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(1)

    errors = _check_workspace_yaml(workspace_path)
    jobs, job_errors = _check_jobs(workspace_path)
    errors += job_errors
    errors += _check_connections(workspace_path)
    errors += _check_job_graphs(jobs)

    if errors:
        rprint("\n[red]Erros encontrados:[/red]")
        for err in errors:
            rprint(f"  [red]✗[/red] {err}")
        raise typer.Exit(1)

    rprint("\n[green]Workspace válido.[/green]")


@app.command()
def init(
    name: str = typer.Argument(..., help="Nome do novo workspace"),
):
    """Cria estrutura de um novo workspace."""
    ws_dir = data_dir() / "workspaces" / name
    if ws_dir.exists():
        rprint(f"[red]Erro:[/red] diretório '{name}' já existe.")
        raise typer.Exit(1)

    (ws_dir / "connections").mkdir(parents=True)
    (ws_dir / "jobs").mkdir()
    (ws_dir / "scripts").mkdir()
    (ws_dir / "logs").mkdir()

    (ws_dir / WORKSPACE_FILE).write_text(
        f'name: {name}\nversion: "1.0"\n',
        encoding="utf-8",
    )
    (ws_dir / "connections" / "connections.yaml").write_text(
        "connections:\n  raw_data:\n    type: parquet\n    path: ./data/raw\n",
        encoding="utf-8",
    )

    rprint(f"[green]✓[/green] Workspace '{name}' criado em {ws_dir}/")
    rprint("  Próximo passo: adicione jobs em jobs/ e scripts em scripts/")


def _upsert_and_get_enabled(workspace: str, job_name: str, cron: str) -> bool:
    from dataforge.db import init_db, ScheduleORM
    from sqlalchemy.orm import Session

    global_db_url = db_url(data_dir() / _DB_FILE)
    engine = init_db(global_db_url)
    row_id = f"{workspace}:{job_name}"
    with Session(engine) as session:
        row = session.get(ScheduleORM, row_id)
        if row is None:
            row = ScheduleORM(id=row_id, workspace=workspace, job=job_name, cron=cron)
            session.add(row)
        else:
            row.cron = cron
        session.commit()
        session.refresh(row)
        return row.enabled


@app.command()
def gui() -> None:
    """Launch the DataForge desktop application."""
    import sys
    from dataforge.gui import run_app
    sys.exit(run_app())


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host"),
    port: Optional[int] = typer.Option(
        None, "--port", help=f"Bind port (default: ${PORT_ENV} or {DEFAULT_API_PORT})",
    ),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload on code change"),
):
    """Inicia o servidor FastAPI via uvicorn."""
    import uvicorn
    if port is None:   # df-oift: the same port the GUI panels call
        try:
            port = api_port()
        except ValueError as e:   # df-yvgx
            Console().print(f"[red]{rich_escape(str(e))}[/red]", soft_wrap=True)
            raise typer.Exit(1) from e
    # Environment variables, so the values survive the --reload subprocess. The port also reaches
    # every client this process starts.
    set_api_port(port)
    url_host = host
    if host in ("0.0.0.0", "::"):
        os.environ[ALLOWED_HOSTS_ENV] = "*"
        url_host = "127.0.0.1"
        Console().print(
            "[yellow]Aviso: os dados ficam acessíveis na rede sem login.[/yellow]",
            soft_wrap=True,
        )
    else:
        existing = os.environ.get(ALLOWED_HOSTS_ENV)
        os.environ[ALLOWED_HOSTS_ENV] = f"{existing},{host}" if existing else host
    rprint(f"[green]Serving at http://{url_host}:{port}[/green]")
    if not _workspaces_or_exit():   # df-pr6: a wrong DATAFORGE_HOME otherwise looks like a healthy server
        Console().print(
            f"[yellow]Aviso: nenhum workspace registrado em {REGISTRY_FILE} nem encontrado em "
            f"{rich_escape(str(data_dir() / 'workspaces'))}. Confira o DATAFORGE_HOME.[/yellow]",
            soft_wrap=True,
        )
    if reload:   # reload runs the server in a child process: nothing here can stop it, so no handler
        uvicorn.run("dataforge.api:app", host=host, port=port, reload=True)
        return
    server = uvicorn.Server(uvicorn.Config("dataforge.api:app", host=host, port=port))

    def _request_stop() -> None:   # runs on a request thread: only signal
        server.should_exit = True

    instance.set_shutdown_handler(_request_stop)
    try:
        server.run()
    except KeyboardInterrupt:   # as uvicorn.run: Ctrl+C is a normal stop
        pass
    finally:
        instance.set_shutdown_handler(None)
    if not server.started:   # as uvicorn.run: startup failed
        raise typer.Exit(3)


@app.command(hidden=True)
def background() -> None:
    """Processo de segundo plano: servidor, bandeja e desligamento automático."""
    from dataforge.gui.background import run_background  # noqa: PLC0415 -- keeps Qt out of CLI startup
    sys.exit(run_background())


_STOP_WAIT_SECONDS = 10


@app.command()
def stop(
    force: bool = typer.Option(False, "--force", help="Desliga mesmo com job rodando"),
) -> None:
    """Desliga o DataForge que está rodando (servidor ou segundo plano)."""
    import httpx  # noqa: PLC0415 -- lazy: keeps CLI startup fast
    try:
        port = api_port()
    except ValueError as e:
        Console().print(f"[red]{rich_escape(str(e))}[/red]", soft_wrap=True)
        raise typer.Exit(1) from e
    kind, body = instance.probe(port)
    if kind is instance.Probe.NONE:
        rprint("nenhum DataForge rodando")
        return
    # An older DataForge of this same home still has to be stoppable; a stranger must not be POSTed to.
    if kind is not instance.Probe.OTHER_VERSION:
        try:
            instance.refuse(kind, body, port)
        except instance.InstanceError as e:
            Console().print(f"[red]{rich_escape(str(e))}[/red]", soft_wrap=True)
            raise typer.Exit(1) from e
    try:
        response = httpx.post(
            f"http://127.0.0.1:{port}/api/instance/shutdown",
            params={"force": "true" if force else "false"},
            timeout=5.0,
            trust_env=False,
        )
    except httpx.HTTPError as e:
        Console().print(f"[red]falha ao falar com o DataForge: {rich_escape(str(e) or type(e).__name__)}[/red]", soft_wrap=True)
        raise typer.Exit(1) from e
    if response.status_code != httpx.codes.ACCEPTED:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        Console().print(f"[red]{rich_escape(str(detail))}[/red]", soft_wrap=True)
        raise typer.Exit(1)
    deadline = time.monotonic() + _STOP_WAIT_SECONDS
    while instance.probe(port)[0] is not instance.Probe.NONE:
        if time.monotonic() >= deadline:
            Console().print(f"[red]o DataForge ainda responde na porta {port}[/red]", soft_wrap=True)
            raise typer.Exit(1)
        time.sleep(0.25)
    rprint("DataForge desligado")


def _say_waiting() -> None:
    """A CLI run blocked on the workspace run lock tells the user why it does not start."""
    rprint("[yellow]aguardando outro job do workspace terminar…[/yellow]")


def _report_results(results: dict, status: str, run_id: str | None = None) -> None:
    """Print each task's outcome; exit 1 when the run failed, so an OS scheduler sees it (df-h864).
    With the run's id, a failed run also prints the first failed task and the end of its output."""
    for tname, rc in results.items():
        if rc == 0:
            label = "[green]OK[/green]"
        elif rc == "skipped":
            label = "[yellow]PULADO[/yellow]"
        elif rc is None:
            label = "[yellow]ABORTADO[/yellow]"
        else:
            label = "[red]FALHOU[/red]"
        rprint(f"  {tname}: {label}")

    if status == "failed":
        if run_id:
            from dataforge import run_request  # noqa: PLC0415 -- lazy: keeps CLI startup fast
            state = run_request.run_state(run_id) or {}
            if state.get("failed_task"):
                rprint(f"[red]--- {rich_escape(state['failed_task'])}: fim da saída ---[/red]")
                typer.echo(state.get("reason") or "(sem saída gravada)")   # as stored: not rich markup
        raise typer.Exit(1)


def _print_json(payload: dict) -> None:
    """One JSON object on stdout, for a program (no rich markup, no wrapping)."""
    typer.echo(json.dumps(payload, ensure_ascii=False))


def _request_run(workspace: str, job: str, if_busy: str) -> None:
    """`run --detach`: record the run, start it detached, answer its id at once (df-8x0m.23.13.1)."""
    from dataforge import run_request  # noqa: PLC0415 -- lazy: keeps CLI startup fast

    try:
        with contextlib.redirect_stdout(sys.stderr):  # stdout carries the JSON object and nothing else
            answer = run_request.request_run(workspace, job, _dataforge_command(), if_busy=if_busy)
    except run_request.InvalidRequest as e:
        _print_json({"error": str(e)})
        raise typer.Exit(run_request.EXIT_INVALID_REQUEST) from e
    _print_json(answer)
    if answer["state"] == "failed":  # the run process never started
        raise typer.Exit(1)
    if answer["state"] == REFUSED:
        raise typer.Exit(run_request.EXIT_BUSY)


@app.command("run-requested", hidden=True)
def run_requested(
    workspace: str, job: str, run_id: str,
    if_busy: Annotated[str, typer.Option("--if-busy")] = "wait",
) -> None:
    """The detached process of `run --detach`: runs what the request recorded."""
    from dataforge import run_request  # noqa: PLC0415 -- lazy: keeps CLI startup fast

    run_request.execute_requested(workspace, job, run_id, if_busy)


@app.command("run-state")
def run_state_cmd(
    run_id: Annotated[str, typer.Argument(help="Run id answered by `run --detach`")],
    wait: Annotated[bool, typer.Option("--wait", help="Answer only when the run has ended.")] = False,
    timeout: Annotated[Optional[float], typer.Option(
        "--timeout", help="With --wait: give up after this many seconds, answer the state so far and exit 4.")] = None,
) -> None:
    """Print a run's state as one JSON object; exit 2 when the id is unknown."""
    from dataforge import run_request  # noqa: PLC0415 -- lazy: keeps CLI startup fast

    with contextlib.redirect_stdout(sys.stderr):
        state = run_request.wait_for_end(run_id, timeout) if wait else run_request.run_state(run_id)
    if state is None:
        _print_json({"error": f"Run '{run_id}' not found."})
        raise typer.Exit(run_request.EXIT_INVALID_REQUEST)
    _print_json(state)
    if wait and state["finished_at"] is None:
        raise typer.Exit(run_request.EXIT_STILL_RUNNING)


@app.command()
def run(
    workspace: str = typer.Argument(..., help="Workspace name"),
    job: str = typer.Argument(..., help="Job name"),
    # Annotated, so a plain call `run(workspace, job)` gets False and not typer's option object.
    detach: Annotated[bool, typer.Option(
        "--detach",
        help="Answer the run id as JSON at once and let the run go on by itself; follow it with `run-state`.")] = False,
    if_busy: Annotated[str, typer.Option(
        "--if-busy",
        help="When another run holds the workspace: `wait` in the queue (default) or `refuse` at once "
             "(exit 3, naming the run that holds it).")] = "wait",
):
    """Run a job directly without the HTTP server. Used by OS-level schedulers."""
    from dataforge import run_request  # noqa: PLC0415 -- lazy: keeps CLI startup fast

    if if_busy not in (run_request.IF_BUSY_WAIT, run_request.IF_BUSY_REFUSE):
        message = f"--if-busy must be 'wait' or 'refuse', not '{if_busy}'."
        if detach:
            _print_json({"error": message})
        else:
            rprint(f"[red]{message}[/red]")
        raise typer.Exit(run_request.EXIT_INVALID_REQUEST)
    if detach:
        _request_run(workspace, job, if_busy)
        return
    from dataforge.engine import run_job, run_status
    from dataforge.db import init_db, JobRunORM, ScheduleORM, utcnow
    from sqlalchemy.orm import Session
    import uuid

    try:   # before the history: a job that cannot run leaves no pending row behind (df-8x0m.23.16)
        workspace_path, loaded_job = run_request.load_request(workspace, job)
    except run_request.InvalidRequest as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(run_request.EXIT_INVALID_REQUEST) from None

    global_db_url = db_url(data_dir() / _DB_FILE)
    ws_db_url = db_url(workspace_db(workspace_path))
    global_engine = init_db(global_db_url)
    run_id = str(uuid.uuid4())
    refusable = if_busy == run_request.IF_BUSY_REFUSE  # a refused request stamps nothing: nothing ran

    with Session(global_engine) as session:
        session.add(JobRunORM(
            id=run_id, workspace=workspace, job=job,
            status="pending", started_at=utcnow(), owner_id="system",
            trigger="manual",
        ))
        sched = None if refusable else session.get(ScheduleORM, f"{workspace}:{job}")
        if sched:
            sched.last_run_at = utcnow()
        session.commit()

    try:
        results = run_job(
            loaded_job, workspace_path, ws_db_url, run_id, on_wait=_say_waiting,
            on_running=(lambda: run_request.stamp_schedule(workspace, job)) if refusable else None,
            wait=if_busy != run_request.IF_BUSY_REFUSE,
        )
    except WorkspaceBusy:
        run_request.record_refused(workspace, run_id)
        rprint(f"[red]Refused: {(run_request.run_state(run_id) or {}).get('reason')}[/red]")
        raise typer.Exit(run_request.EXIT_BUSY) from None
    _report_results(results, run_status(loaded_job, results), run_id)


@app.command()
def scheduled_run(
    workspace: str = typer.Argument(..., help="Workspace name"),
    trigger_name: str = typer.Argument(..., help="Trigger name"),
):
    """Headless execution of a trigger — called by OS scheduler."""
    import concurrent.futures
    import uuid
    from dataforge.parser import load_trigger, load_job
    from dataforge.engine import run_job, run_status
    from dataforge.db import init_db, JobRunORM, utcnow
    from sqlalchemy.orm import Session

    try:
        workspace_path = resolve_workspace(workspace)
    except ValueError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(1)

    trigger = load_trigger(workspace_path, trigger_name)
    if not trigger.enabled:
        # Exit 0 reads as a run that worked: say why nothing ran (df-3qd). The name is free
        # text, so it is escaped (rich would drop a "[...]" in it) and never wrapped.
        Console().print(f"[dim]scheduled-run: trigger {rich_escape(trigger_name)} disabled, skipping[/dim]",
                        soft_wrap=True)
        return

    global_db_url = db_url(data_dir() / _DB_FILE)
    # Initialize DB schema once before spawning threads (avoids concurrent create_all conflicts)
    global_engine = init_db(global_db_url)

    def _run_one(entry):
        job_ws_path = resolve_workspace(entry.workspace)
        ws_db_url = db_url(workspace_db(job_ws_path))
        run_id = str(uuid.uuid4())
        with Session(global_engine) as session:
            session.add(JobRunORM(
                id=run_id, workspace=entry.workspace, job=entry.job,
                status="pending", started_at=utcnow(), owner_id="system",
                trigger=trigger_name,
            ))
            session.commit()
        job = load_job(job_ws_path, entry.job)
        # Apply trigger static params as defaults; job task params override (Pitfall 6)
        for task in job.tasks:
            task.params = {**entry.params, **task.params}
        return run_status(job, run_job(job, job_ws_path, ws_db_url, run_id))

    any_failed = False
    with concurrent.futures.ThreadPoolExecutor() as ex:
        futures = [ex.submit(_run_one, entry) for entry in trigger.jobs]
        for f in concurrent.futures.as_completed(futures):
            try:
                any_failed |= f.result() == "failed"
            except Exception:
                import logging
                logging.getLogger(__name__).exception("scheduled_run: job entry failed")
                any_failed = True

    # Silent daemon notify — swallow all exceptions (D-09)
    port = api_port()
    try:
        import httpx
        httpx.post(f"http://127.0.0.1:{port}/api/triggers/notify", timeout=1.0)
    except Exception:
        pass

    # The OS scheduler only sees the exit code: a failed run must not read as success (df-h864).
    if any_failed:
        raise typer.Exit(1)


@app.command()
def schedule_sync():
    """Register all job schedules with Windows Task Scheduler."""
    from dataforge.parser import load_jobs

    workspaces = _workspaces_or_exit()
    triggered = _jobs_run_by_triggers(workspaces)
    registered = 0
    for ws_dir in workspaces:
        name = workspace_name(ws_dir)
        for job in load_jobs(ws_dir):
            if job.schedule and _sync_job_schedule(name, job, triggered.get((name, job.name), [])):
                registered += 1

    rprint(f"\n{registered} task(s) registered in Windows Task Scheduler.")


def _workspaces_or_exit() -> list[Path]:
    """list_workspaces, or exit 1 with the one line that names a broken registry (df-ix0o7)."""
    try:
        return list_workspaces()
    except ValueError as e:
        Console().print(f"[red]{rich_escape(str(e))}[/red]", soft_wrap=True)
        raise typer.Exit(1) from e


def _jobs_run_by_triggers(workspaces: list) -> dict[tuple[str, str], list[str]]:
    """(workspace, job) -> the triggers that list it, as 'workspace/trigger', enabled or not: a
    disabled one runs the job again the day it is enabled."""
    triggered: dict[tuple[str, str], list[str]] = {}
    for ws_dir in workspaces:
        for trigger in load_triggers(ws_dir):
            for entry in trigger.jobs:
                triggered.setdefault((entry.workspace, entry.job), []).append(
                    f"{workspace_name(ws_dir)}/{trigger.name}")
    return triggered


def _sync_job_schedule(workspace: str, job, triggers: list[str]) -> bool:
    """schedule-sync for one scheduled job: register its Windows task unless a trigger already
    runs the job (two tasks would run it twice, df-620e), its cron cannot be expressed or its
    schedule is disabled. Prints the outcome; True when registered."""
    label = f"{workspace}/{job.name}"
    if triggers:
        rprint(f"[yellow]skip[/yellow] {rich_escape(label)}: trigger "
               f"{rich_escape(', '.join(triggers))} already runs it; remove the job's schedule: "
               "or take the job out of the trigger")
        return False
    try:
        _cron_to_ps_trigger(job.schedule)
    except ValueError as e:
        rprint(f"[yellow]skip[/yellow] {label}: {e}")
        return False
    if not _upsert_and_get_enabled(workspace, job.name, job.schedule):
        rprint(f"[dim]skip (disabled)[/dim] {label}")
        return False
    try:
        warning = _register_windows_task(workspace, job.name, job.schedule)
    except (RuntimeError, ValueError) as e:   # ValueError: unsafe name (df-utq8)
        rprint(f"[red]✗[/red] {rich_escape(workspace)}/{rich_escape(job.name)}: "
               f"{rich_escape(str(e))}")
        return False
    rprint(f"[green]✓[/green] {label} [{job.schedule}]")
    if warning:
        rprint(f"[yellow]{rich_escape(warning)}[/yellow]")
    return True


@app.command("register-triggers")
def register_triggers(
    workspace: str = typer.Argument(..., help=_WORKSPACE_HELP),
    trigger: Annotated[Optional[list[str]], typer.Option(
        "--trigger", "-t", help="Only this trigger (repeatable); default: all of them")] = None,
):
    """(Re)register the workspace's triggers with the OS scheduler, from their files.

    Enabled triggers are registered with the command of the DataForge running this, disabled ones
    are removed. On Windows, run it from an elevated terminal so the tasks run whether or not you
    are logged on (df-18s6)."""
    try:
        workspace_path = resolve_workspace(workspace)
    except ValueError as e:
        rprint(f"[red]{rich_escape(str(e))}[/red]")
        raise typer.Exit(1) from e
    triggers = load_triggers(workspace_path)
    unknown = sorted(set(trigger or []) - {t.name for t in triggers})
    if unknown:
        rprint(f"[red]Unknown trigger(s): {rich_escape(', '.join(unknown))}[/red]")
        raise typer.Exit(1)
    rprint(f"[dim]command: {rich_escape(' '.join(_dataforge_command()))}[/dim]")
    ok = True
    for t in triggers:
        if not trigger or t.name in trigger:
            ok = _register_one_trigger(workspace, t) and ok
    if not ok:
        raise typer.Exit(1)


def _register_one_trigger(workspace: str, t) -> bool:
    """register-triggers for one trigger: register it if enabled, else remove its task. Prints the
    outcome and any warning; False when the OS scheduler failed."""
    label = rich_escape(f"{workspace}/{t.name}")
    try:
        if not t.enabled:
            _platform_deregister_trigger(workspace, t.name)
            rprint(f"[dim]removed (disabled)[/dim] {label}")
            return True
        _platform_check_cron(t.cron)
        warning = _platform_register_trigger(workspace, t.name, t.cron)
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as e:
        rprint(f"[red]✗[/red] {label}: {rich_escape(str(e))}")
        return False
    rprint(f"[green]✓[/green] {label} [{rich_escape(t.cron)} UTC]")
    if warning:
        rprint(f"[yellow]{rich_escape(warning)}[/yellow]")
    return True


@jobs_app.command("list")
def jobs_list(
    workspace: Optional[str] = typer.Option(None, "--workspace", "-w", help=_WORKSPACE_HELP),
):
    """Lista todos os jobs do workspace."""
    from dataforge.parser import load_jobs
    from rich.table import Table

    try:
        workspace_path = resolve_workspace(workspace)
    except ValueError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(1)
    jobs = load_jobs(workspace_path)

    table = Table(title=f"Jobs — {workspace_name(workspace_path)}")
    table.add_column("Job", style="cyan")
    table.add_column("Tasks")
    table.add_column("Retry")

    for job in jobs:
        task_names = ", ".join(t.name for t in job.tasks) or "—"
        table.add_row(
            job.name,
            task_names,
            f"{job.retry.attempts}x / {job.retry.delay_seconds}s",
        )
    console.print(table)


@jobs_app.command("run")
def jobs_run(
    job_name: str = typer.Argument(..., help="Nome do job a executar"),
    workspace: Optional[str] = typer.Option(None, "--workspace", "-w", help=_WORKSPACE_HELP),
    db: Optional[str] = typer.Option(None, "--db"),
):
    """Roda um job específico."""
    from dataforge.parser import load_job
    from dataforge.engine import run_job, run_status

    try:
        workspace_path = resolve_workspace(workspace)
    except ValueError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(1)
    db_url = resolve_db(db, workspace_path)

    job = load_job(workspace_path, job_name)
    results = run_job(job, workspace_path, db_url, on_wait=_say_waiting)
    _report_results(results, run_status(job, results))


@execucoes_app.command("list")
def execucoes_list(
    workspace: Optional[str] = typer.Option(None, "--workspace", "-w", help=_WORKSPACE_HELP),
    db: Optional[str] = typer.Option(None, "--db"),
    limit: int = typer.Option(20, "--limit", "-n"),
):
    """Lista histórico de execuções."""
    from dataforge.db import init_db, ExecucaoORM
    from dataforge.orphans import reconcile_task_rows  # noqa: PLC0415 -- lazy like the rest: fast start
    from sqlalchemy.orm import Session
    from rich.table import Table

    try:
        workspace_path = resolve_workspace(workspace)
    except ValueError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(1)
    db_url = resolve_db(db, workspace_path)

    reconcile_task_rows(db_url)   # a task whose process died is failed, not running (df-bw7)
    engine = init_db(db_url)
    with Session(engine) as session:
        rows = session.query(ExecucaoORM).order_by(ExecucaoORM.id.desc()).limit(limit).all()

    table = Table(title="Execuções")
    table.add_column("ID", style="dim")
    table.add_column("Job", style="cyan")
    table.add_column("Task", style="cyan")
    table.add_column("Status")
    table.add_column("Início")
    table.add_column("Duração (s)")

    status_color = {"success": "green", "failed": "red", "running": "yellow", "pending": "dim", REFUSED: "magenta"}
    for row in rows:
        color = status_color.get(row.status, "white")
        table.add_row(
            str(row.id),
            row.job,
            row.task,
            f"[{color}]{row.status}[/{color}]",
            str(row.inicio)[:19] if row.inicio else "—",
            f"{row.duracao_segundos:.2f}" if row.duracao_segundos else "—",
        )
    console.print(table)


@execucoes_app.command("logs")
def execucoes_logs(
    execucao_id: int = typer.Argument(..., help="ID da execução"),
    workspace: Optional[str] = typer.Option(None, "--workspace", "-w", help=_WORKSPACE_HELP),
    db: Optional[str] = typer.Option(None, "--db"),
):
    """Exibe os logs de uma execução: a saída (stdout e stderr) que a tarefa gravou ao terminar."""
    from dataforge.db import init_db, ExecucaoORM
    from sqlalchemy.orm import Session

    try:
        workspace_path = resolve_workspace(workspace)
    except ValueError as e:
        rprint(f"[red]{e}[/red]")
        raise typer.Exit(1)
    db_url = resolve_db(db, workspace_path)

    engine = init_db(db_url)
    with Session(engine) as session:
        row = session.get(ExecucaoORM, execucao_id)

    if not row:
        rprint(f"[red]Execução #{execucao_id} não encontrada.[/red]")
        raise typer.Exit(1)
    if not row.output:
        rprint(f"[yellow]Execução #{execucao_id} não tem saída gravada "
               f"(status: {rich_escape(row.status)}).[/yellow]")
        raise typer.Exit(1)

    console.print(f"[dim]--- execução #{row.id} · {rich_escape(row.job)}/{rich_escape(row.task)}"
                  f" · {rich_escape(row.status)} ---[/dim]", soft_wrap=True)
    typer.echo(row.output.rstrip("\n"))   # as stored: not rich markup, not wrapped


if __name__ == "__main__":
    app()
