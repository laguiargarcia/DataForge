---
topic: "Tipos de task"
read_when: "When adding a task type, or a python, job, error or message task behaves wrong"
code:
  - dataforge/tasks
status: pronto
---

# Tipos de task

## What it does, and what not

- **Registry.** `register` adds a handler class by its `type_name` and refuses a repeated name;
  `get_handler` answers it or a `KeyError` naming the registered types
  (`dataforge/tasks/__init__.py::register`, `::get_handler`). The engine asks it for each task
  (`dataforge/engine.py::run_task`).
- **Built-ins**, each loaded and registered on its first `get_handler` lookup, so importing
  `dataforge` loads none of them (and none of their SQLAlchemy, twilio or requests; df-8x0m.23.18)
  (`dataforge/tasks/__init__.py::_load_builtin`, `::get_handler`):
  - `python`: records the task row, runs `scripts/<task.script>` as a process with `--key value`
    params and the job's `env_file` over the environment, none when that file is missing, which the output's first
    line says (`dataforge/tasks/python_handler.py::PythonHandler.run`, decision df-5o179).
    It also tells the script, in `DATAFORGE_FAILED_TASKS`, which other tasks of the run failed so far
    (`python_handler.py::_failed_tasks`; [engine-interface.md](../architecture-v2/engine-interface.md), "What a task gets"),
    and has it print in UTF-8, which it reads back in UTF-8 (`python_handler.py::OUTPUT_ENCODING`).
    The row ends `success` on 0, `skipped` on the reserved skip code 77 (the script decided there is
    nothing to do; `dataforge/tasks/__init__.py::SKIP_EXIT_CODE`, `python_handler.py::_status`) and
    `failed` on any other code ([engine.md](../subsystems/engine.md), "A task that skips itself").
  - `job`: runs another job of the workspace and answers 0 only on success
    (`dataforge/tasks/job_handler.py::JobHandler.run`).
  - `error`: writes a `failed` task row, returns 1 and always forces the run to fail
    (`forces_run_failure = True`, `dataforge/tasks/error_handler.py::ErrorHandler`; used by the
    engine in `dataforge/engine.py::run_status`).
  - `message`: e-mail, SMS, WhatsApp; see [tasks-message.md](../subsystems/tasks-message.md). No job
    of today uses it: the notices of `finance_daily` go to a file, by scripts of the workspace
    ([validation](casa.pipeline.validation.md); `ninho/financas/pipeline/tests/test_job_wiring.py::test_no_task_sends_a_message_out_of_the_house`).
- It does not order tasks or decide skips: that is the [engine](../subsystems/engine.md).

## Rules and invariants

- `task.script` is relative to the workspace's `scripts/` ([scripts-conventions.md](../scripts-conventions.md)).
- A handler is a `Protocol`: `type_name`, `required_fields`, `forces_run_failure`, `run(...) -> int`
  (`dataforge/tasks/__init__.py::Handler`).

## How to run and test

`dataforge run GetFinance finance_demo` runs the `python` tasks; its `error` task (`job_failed`)
runs only when something failed, and no job has a `job` task. Tests:
`tests/test_tasks_registry.py`, `tests/test_registry.py`, `tests/test_python_handler.py`,
`tests/test_job_handler.py`, `tests/test_error_handler.py`, `tests/test_message_*.py`,
`tests/test_engine_message_e2e.py`.

## Known traps

- A python task has no time limit: the handler waits on `proc.communicate()` with no timeout
  (`dataforge/tasks/python_handler.py::PythonHandler.run`), so a hung script keeps the run `running` and the
  workspace queue held. In prod the scheduler's 72 h limit and `IgnoreNew` then skip days of runs
  (df-q8j9, open).
- A `job` task runs the nested job with the parent's run id (`dataforge/tasks/job_handler.py::JobHandler.run`).
  The nested run writes `running`, and at its end its own status and `finished_at`, into the
  parent's `job_runs` row (`dataforge/engine.py::_run_job_locked`): the GUI and API show the parent
  finished while it still runs (df-9saq, open).
- A custom type whose name is taken, by another custom type or by a built-in not yet loaded,
  raises `ValueError` (`dataforge/tasks/__init__.py::register`).
- While a task is inactive the engine drops the edges to it, which can change the run's end state
  (`dataforge/engine.py::_prune_inactive`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Tasks → pipeline (each `python` task as a process with the job's `.env`) | [engine-interface.md](../architecture-v2/engine-interface.md), "What a task gets" |
| Tasks → banco do DataForge (task row) | [db](../subsystems/db.md) |
| Motor → Tasks (handler per task); Tasks → Motor (`job` task) | [engine](../subsystems/engine.md) |
| Tasks → definição, histórico, compat | none; Python import |
| Tasks → Tabelas publicadas, launches the check at the end of each job that writes a published table (`arquitetura/componentes-pipeline.c4::tasksHoje->publicadasHoje`, df-8x0m.23.45.2) | [engine-interface.md](../architecture-v2/engine-interface.md) |

A failed run and a data warning go to a file channel that the ninho finance screen shows, written by script tasks of the workspace; no message leaves the house (`docs/architecture-v2/operations.md`; [validation](casa.pipeline.validation.md); df-hsey, df-ahua.3.2).
