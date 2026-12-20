---
topic: Execution contract (how a product asks DataForge for a run, follows it, and where a project lives)
read_when: Changing `dataforge run`, the run history, the run lock or how a workspace path is resolved; building the part of ninho that asks for a job; adding a command a product may call
related_issues: [df-8x0m.23.2, df-8x0m.23]
code:
  - dataforge/cli.py
status: pronto
---

# Execution contract: the engine's public interface

One of the contracts of the four pieces (`README.md`). It is the target, not
today's code. Today: `dataforge run <workspace> <job>` runs a job with no server up, waits for it to
end, prints text for a person and never prints the run id, exits 1 when the run fails or the
workspace is unknown. `dataforge run --detach <workspace> <job>` records the run, starts it in a
detached process and answers at once one JSON object with its run id (exit 2 on an invalid request;
exit 1, with state `failed`, when the run process never started); `dataforge run-state <run id>
[--wait] [--timeout s]` answers the run's state as JSON (exit 2 for an unknown id, 4 when
`--timeout` runs out). By default a run waits in a per-workspace queue (a file lock) when another
run holds the workspace; with `--if-busy refuse` it is refused at once (exit 3, "As built: refused"), and finds the workspace in the folder the registry names for it, else under
`$DATAFORGE_HOME/workspaces/<name>` (a folder with a `workspace.yaml`; "As built: registry"). A job that does not exist ends in a traceback and leaves a
`pending` row until the next reconcile fails it as interrupted, a misleading reason (the row
records its owner process, `dataforge/db.py::JobRunORM.owner_process`; `dataforge/orphans.py::reconcile`; df-8x0m.23.16). The OS scheduler calls
`dataforge scheduled-run <workspace> <trigger>`, which runs the trigger's jobs the same way.

## What crosses

A product talks to the engine through the command line, and only through it. No DataForge server
has to be up, and the product imports nothing from `dataforge`.

| The product needs to | The engine offers |
| --- | --- |
| Ask for a run | A command that takes a workspace name and a job name, starts the run and **answers at once with a run id**. It does not wait for the job to end, and the run is not tied to the caller's lifetime: it goes on if the caller exits or is killed. |
| Follow a run | A command that takes a run id and answers its state. The state lives in the engine's run history, so it survives a restart of whoever asked. |
| Read what went wrong | The same answer: on failure it names the task that failed and the reason. The run history keeps every run, so it is the error history too. |
| Find a project outside `workspaces/` | A registry in DataForge that maps a workspace name to a folder. Default: `workspaces/<name>`. Everything else keeps using the name only. A name whose folder is missing or has no `workspace.yaml` is an invalid request. |

**Answer format.** With the option for programs, each command prints one JSON object with fixed
fields: run id, workspace, job, state, start, end and, on failure, the failed task and the reason.
Without the option the output stays text for a person, as today.

**States.** A run is, in order: accepted and not started (which includes waiting in the queue),
running, then one end state (success or failed). The state command tells "waiting in the queue"
apart from "not started yet". A refused request never becomes a run in the history as a started
one; it is recorded as refused.

**Exit codes.** One per kind of outcome, so the caller can tell "the job ran and failed" from "it
never started": success; the job failed; refused because the workspace is busy; invalid request
(for example, a job that does not exist).

**Two requests at once.** The answer has two possible outcomes besides "started": **refused** and
**waiting in the queue**. The request waits unless the caller asks, by an option of the command, to
be refused when the workspace is busy (see Decision). A refused answer says which run holds the
workspace, so the caller can follow that one.

The busy check is the engine's file lock, which only sees processes of the same system: a run
started from WSL and one started on Windows do not see each other. Prod runs only on Windows.

**What a task gets.** Unchanged, as `docs/workspace-layout.md` describes it: a task is a script
started as a process; it receives its own `params` as `--key value` arguments; its environment is
the caller's (it carries `DATAFORGE_HOME` only when the caller set it) plus the workspace's
`env_file`, nothing when that file is missing (`dataforge/tasks/python_handler.py::PythonHandler.run`; decision df-5o179). One addition (Lucas, 2026-12-02;
df-ahua.3.2): the engine sets `DATAFORGE_FAILED_TASKS` for every script, over the caller's and the
`env_file`'s value: the names of the job's other tasks whose last attempt in this run so far failed, comma-joined in
the order they last ran; empty when none failed
(`dataforge/tasks/python_handler.py::_failed_tasks`; every run has a run id, df-finae). Left out: the script's own task (an earlier
attempt of it), the `error` tasks (they are the run's verdict, not a cause), a `job` task and the
tasks of the sub-job it runs (a script inside a sub-job sees only that sub-job's tasks). It is how a script at the end of a job says
what failed without reading the engine's database. And the engine sets `PYTHONIOENCODING=utf-8`,
also over the caller's and the `env_file`'s, and reads the script's output in UTF-8 (a byte that is
not UTF-8 reads as `�`): in the locale's code page, cp1252 on Windows, a print of a character outside
it would kill the task (df-bo6p; `tests/test_python_handler.py`). And it sets `DATAFORGE_WORKSPACE_STATE`, over the same,
to the workspace's state folder, where the `env_file` is read from too (df-8x0m.23.14.13.3).
And a script may end with the reserved code 77 to say it decided there is nothing to do this time
(df-7p0bm.1; `dataforge/tasks/__init__.py::SKIP_EXIT_CODE`): the engine records the task `skipped`,
does not try it again, and skips its dependents as after an unmet edge; the run is not failed for it.

## Owners

- DataForge owns the commands, the answer format, the exit codes, the run history, the registry and
  the queue.
- The product owns its project folder (jobs and scripts) and decides when to ask for a run.
- Scheduling stays with the OS scheduler, registered through DataForge as today; a scheduled
  trigger is one more way a run is asked for, and gets the same history and the same states.

## Check

A contract test in the engine's tests, on a synthetic workspace, with no product code:

- asking for a run answers a run id before the job ends, in the JSON shape above;
- the state command answers each state a run goes through, and names the task and the reason on a
  failed run;
- each outcome gives its own exit code;
- a second request for a busy workspace gives one of the two declared outcomes, never a third;
- a workspace registered in another folder runs, and one that is not registered is found under
  `workspaces/<name>`;
- a field that is removed or renamed, or an exit code that changes, fails the test;
- the run reaches its end state after the process that asked for it is gone, and the state command
  still answers it;
- an invalid request (unknown job, registered folder missing) gives its exit code and leaves no
  unfinished run in the history;
- a task of the synthetic job sees its `params` as arguments and the `env_file` values in its
  environment.

**Covered by (walking skeleton, df-8x0m.23.13.6, 2026-11-24).** Tests in
`tests/test_cli_execution_contract.py` unless said otherwise:

- run id before the job ends, JSON shape:
  `test_o_pedido_responde_o_id_antes_de_o_job_terminar_e_a_execucao_segue_sozinha` (the fields are
  pinned in `FIELDS`, checked on the request's answer, the end state and `--wait`'s answer).
- each state, failed task and reason: `test_o_estado_passa_por_running_e_uma_varredura_de_orfaos_nao_derruba_a_execucao_viva`,
  `test_uma_execucao_que_falha_diz_a_tarefa_e_o_motivo`, `test_falha_diz_tarefa_e_motivo`;
  `run-state --wait`: `test_wait_so_responde_depois_do_fim_com_o_estado_final`,
  `test_wait_com_timeout_curto_responde_o_estado_em_andamento_e_sai_com_4`.
- exit codes, and a changed one fails: `test_os_codigos_de_saida_estao_fixados`.
- the run lives on after the requester is gone: the first test above, and
  `test_execucao_cujo_processo_morreu_termina_como_falha_ao_perguntar_o_estado`,
  `test_processo_que_nunca_assume_a_execucao_vira_falha_com_motivo`.
- invalid request leaves no unfinished run: `test_pedido_invalido_sai_com_2_e_nao_deixa_execucao_no_historico`,
  `test_job_com_yaml_invalido_e_pedido_invalido`, `test_estado_de_um_id_desconhecido_sai_com_2`,
  `test_pasta_registrada_ausente_sai_com_2_e_nao_deixa_execucao_inacabada` (df-7cyk).
- a registered workspace runs, an unregistered one is `workspaces/<name>` (df-7cyk):
  `test_workspace_registrado_em_outra_pasta_roda_e_o_scheduled_run_o_acha`,
  `test_workspace_nao_registrado_e_achado_em_workspaces`; the rule for every name:
  `tests/test_compat_properties.py::test_a_registered_name_is_its_registry_folder_and_any_other_name_the_default`.
- busy workspace, the two outcomes: waits (`test_com_o_workspace_ocupado_o_pedido_espera_na_fila_e_o_estado_diz`)
  and refused with `--if-busy refuse` (`test_com_a_opcao_e_o_workspace_ocupado_o_pedido_e_recusado_dizendo_quem_ocupa`,
  `test_run_em_primeiro_plano_com_a_opcao_e_o_workspace_ocupado_sai_com_3_e_nao_roda`,
  `test_com_a_opcao_e_o_workspace_livre_o_pedido_roda_normalmente`,
  `test_valor_desconhecido_de_if_busy_e_pedido_invalido`; df-8x0m.23.56).
- a product asks and follows a run through the command line only, end to end:
  `tests/ninho/test_aplicar.py` (the server's "apply" against the real `dataforge` executable) and
  `tests/ninho/test_esqueleto.py` (the skeleton up as a process, read, correct, apply, read back).
- the wall: the `independence` contract of `dataforge` and `ninho` in `pyproject.toml`
  (import-linter, run by the quality gate) already refuses an import either way; it was built with
  the ninho package (df-8x0m.23.13.2), before df-8x0m.23.14. A `forbidden` contract keeps the engine
  off the product's own dependencies (polars, deltalake, pypdf, requests, dotenv), which the
  `dataforge` wheel does not declare (df-8x0m.23.14.8).

- a product whose workspace is registered outside `workspaces/`: ninho takes the engine's home from
  `NINHO_DATAFORGE_HOME` and asks by the name the workspace's `workspace.yaml` gives; unset, the
  home is two folders above the workspace and the name its folder's
  (`ninho/financas/aplicar.py::_motor`,
  `tests/ninho/test_aplicar.py::test_com_o_home_do_motor_configurado_aplica_um_workspace_registrado_fora_de_workspaces`;
  df-8x0m.23.14.1).

Left for later: a contract test that a task sees
its `params` and `env_file` values (today only the engine's general tests and `finance_demo` touch
them, not this contract's test).

## Left to the implementer

The names of the commands and of the option, the names and types of the JSON fields, the numbers of
the exit codes, the mechanism that keeps the run alive after the command answers, where the registry
is stored, and how often a caller asks for the state. Names and numbers are free to choose once:
after they are chosen they are the contract, and the test pins them.

## As built (df-8x0m.23.13.1, 2026-11-24)

- `dataforge run <workspace> <job> --detach` and `dataforge run-state <run_id>`; tests in
  `tests/test_cli_execution_contract.py`.
- The request answers after the detached process has taken the run over (about one interpreter
  start), not literally at once: until then the requester owns the row, so a sweep of orphaned runs
  cannot end a run that is about to start. A process that never takes over ends the run as failed.
- `run-state` ends a run whose process died before answering, so a caller never polls forever.
- Exit codes: 0 answered, 1 the job failed (the run that waits, or a detached run that already
  failed or never started when it answered), 2 invalid request or unknown id, 3 refused because the
  workspace is busy (see "As built: refused").
  A failed job seen through `run-state` is `state: failed` with exit 0.
- "Waiting in the queue" is stored as a marker in `job_runs.reason` of a `pending` row, cleared when
  the run starts; other readers of the history see that marker as the reason of a pending run.
- `run-state --wait [--timeout N]` answers once, when the run has ended (exit 4 when the time runs
  out first). Lucas chose it on 2026-11-24: starting the CLI costs about 1 s on Windows prod, so a
  caller follows a run with one process instead of one per question (df-8x0m.23.17).
- The registry of workspace folders came later: "As built: registry".

## As built: refused (df-8x0m.23.56, 2026-12-01)

- The option is `--if-busy wait|refuse` on `dataforge run`, with or without `--detach`. Default
  `wait`: the request queues exactly as before (the scheduler passes nothing). Any other value is an
  invalid request (exit 2).
- With `refuse`, the run lock is tried without waiting (`runlock.workspace_run_lock(wait=False)`
  raises `WorkspaceBusy`). The row recorded for the request ends `refused` (`job_runs.status`), with
  no start: it is never `running`. Its `reason` holds the holding run's id and job.
- Refused answer: exit **3** (`run_request.EXIT_BUSY`) and, with `--detach`, the usual JSON object
  with `state: "refused"`, `finished_at` set, a human `reason`, and one more field,
  `held_by: {"run_id", "job"}` (null when no live run is found for it: it ended before it could be read, or it has no `job_runs`
  row). `held_by` exists only
  on a refused answer; `run-state <id>` answers the same object later. Without `--detach`: text on
  stdout, exit 3.
- The holder is the `running` row of the same workspace in `job_runs`, not the lock file, so the busy
  check is the lock and the identity is the history. Rows left by dead processes are swept first and
  the newest live `running` row is taken.
- The request waits for the detached process to decide (start or refuse) before answering: on a free
  workspace the answer is `running` (or already ended), on a busy one `refused`. If the 60 s wait runs
  out after the detached process took the row, the answer is the state then (`pending`, exit 0).
- A refused request does not count as a run: it does not stamp the schedule's `last_run_at` (that is
  done when a run with the option starts) and it is not the job's last status.
- Who asks with `refuse` today, both in `ninho/financas/aplicar.py`: the apply (`::pedir`, job `refazer`), which on a
  refusal follows the holder when that gives the same or else queues with a second request; and a fetch (`::coletar(workspace, job)`, `::coletar_pela_tela`; job `coleta`, for a bank just connected, df-qrc49.8, and for the screens, df-7p0bm.3), which on a
  refusal asks nothing more: what was to be fetched enters the next fetch.
- `refused` is one of `run_states.RUN_END_STATES`, the one list of the states after which a run is over (the
  run stream, the GUI and the API read it).

## As built: registry (df-7cyk, 2026-12-03)

- The registry is the file `$DATAFORGE_HOME/workspaces.yaml`, a YAML mapping of workspace name to
  folder (relative to the home, or absolute). No file means nothing registered. There is no command:
  registering is editing the file; how, and what a broken file does: `docs/subsystems/compat.md`,
  "Registering a workspace outside `workspaces/`".
- `dataforge.compat.resolve_workspace` reads it before the default, so every command that takes a
  workspace name (`run`, `run --detach`, `scheduled-run`, the triggers' `workspace:`, the API) finds a
  registered workspace with no change of its own. A registered name wins over `workspaces/<name>`,
  with a warning.
- A registered folder that is missing or has no `workspace.yaml` is an invalid request: exit 2, no
  row in the run history.
- An entry may also be `{folder: <folder>, state: <folder>}`: the code in one folder, the workspace's
  own files (triggers, run history, env file, the data its connections name) in the other, which no
  deploy writes (df-8x0m.23.14.13). `dataforge.compat.workspace_state` gives it; without `state` it
  is the workspace folder. The engine reads the triggers, the run history and the env file from it
  and gives a python task its path in `DATAFORGE_WORKSPACE_STATE` (df-8x0m.23.14.13.3).
- The run lock of a registered workspace is `<home>/locks/<registered name>.lock`; its task rows
  stay in `<its state folder>/dataforge.db`. A workspace's name is its registered name everywhere the
  engine used the folder's name (the workspace list, `schedule-sync`, a message task's variables).

## Decision

Lucas, 2026-11-24:

- Command line only.
- The caller must be able to ask for the state and never waits blind: the request answers a run id
  at once and a second command answers the state. How often to ask is the implementer's.
- A stable answer for programs and exit codes with a fixed meaning; he also wants the error history
  to be precise, for quality control. The shape (one JSON object with fixed fields, one exit code
  per kind of outcome) was proposed by Claude and he agreed ("ok").
- A project's folder comes from a registry in DataForge, defaulting to `workspaces/`.
- What a task gets does not change.
- Which request is refused and which waits was left open on purpose that day (his first position:
  refuse the second; whoever was refused fetches what the first run changed and only then tries
  again).
- ninho follows a run with one command that waits for its end and answers once
  (`run-state --wait`), not with one command per question and not by reading the run history
  itself (df-8x0m.23.17). Why: each command is a new Python process, and on Windows prod
  (`.venv-prod`, measured 2026-11-24) `dataforge --help` takes about 1.0 s warm (2.1 s the first
  time) against 0.04 s for an empty interpreter. Asking every 1.5 s through the daily job (15 to
  60 s) would be dozens of processes; reading `job_runs` directly would make its schema a second
  contract. Measured with the code built (df-8x0m.23.13.9): the "apply" request (`run --detach`)
  answered in 1.8 s, `run-state --wait` in 4.1 s, for a run of 4.6 s: about 6 s and two processes
  for whoever waits. Lowering the start cost of the command is its own work (df-8x0m.23.18).

Lucas, 2026-12-01 ("ok" to Claude's proposal):

- A request waits in the queue unless the caller asks to be refused, by an option of the command.
  The engine does not need to know who is a person and who is a schedule.
- ninho passes the option on "apply": a second "apply" (a lost answer, two tabs) does not start a
  second run. The Task Scheduler passes nothing, so the daily job always waits and the day's load
  is never lost to an "apply" running at that moment.
- When the run that holds the workspace is also an "apply", the server answers the id of that run
  and the screen follows it; when it is another job (the daily one), the server answers an error
  that says so ("ok" to Claude's proposal; df-8x0m.23.57).

Lucas, 2026-12-19 (df-6p3iu), on what the 2026-12-01 rule meant: never run what the run going already
gives, not "never queue". An apply and a statement upload share one job since df-5exw.13, and a run
already going may have read the edits and the folder before the new one was saved. So ninho still asks
with `--if-busy refuse` first, and follows the run that holds the workspace only when it gives the same
(an apply asked after the last edit and statement); else it asks again without the option, and the run
waits in the queue (behind the daily job too). While the run it asked last has not started, the server
answers that one, so a lost answer or a second tab still makes no second run.
