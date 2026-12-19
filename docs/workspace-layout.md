---
topic: Workspace Layout & YAML Reference
read_when: "When dealing with workspace paths, per-workspace data, or YAML reference for workspace/job/task definitions"
last_synced_at: "2026-05-23T01:13:02Z"
related_issues: [df-762, df-b95, df-oe8, df-t7v]
code:
  - dataforge/cron.py
  - dataforge/models.py
  - dataforge/parser.py
  - dataforge/yamlio.py
status: pronto
---

# Workspace Layout & YAML Reference

## Disk layout

```
workspaces/<name>/
  workspace.yaml
  connections/connections.yaml
  jobs/<job_name>/
    job.yaml          # name + env_file + tasks list (inline), each task with its own retry
  triggers/<name>.yaml   # when jobs run (below); in GetFinance only in prod, outside git
  scripts/<layer>/<name>.py   # task.script is relative to scripts/ (scripts-conventions.md)
  data/               # the pipeline's data: raw (Parquet), cleansed and curated (Delta Lake)
```

A task's output goes to the run history, not to a per-task log file (`docs/testing.md`, df-ahua.16.2).

How `--workspace <name>`, or no name, finds the workspace: `resolve_workspace` in
[compat](subsystems/compat.md).

## Task YAML — inline in `job.yaml`

```yaml
name: finance_daily
env_file: .env          # optional: loaded into subprocess env; relative to the state folder
schedule: "0 6 * * *"  # optional; only `dataforge schedule-sync` reads it, as local time, and skips a job a trigger lists
parameters:             # optional: declared job parameters, listed by the API (JobParameter)
  - name: mes
    type: date            # string | int | float | bool | date | json
    default: null
    description: Month to rebuild
# A job-level `retry:` is read but ignored by the engine (df-a16k): put it on each task.

tasks:
  - name: landing2raw
    script: landing/landing2raw.py   # relative to scripts/
    params:             # passed as --key value CLI args to the script
      target: raw
    depends_on: []
    active: true        # optional, default true; false = left out of the run, its edges stripped
    retry:              # optional; without it the task gets 3 attempts, 30 s apart; exit 77 (skip) is never retried
      attempts: 2       # (dataforge/models.py::RetryConfig, dataforge/engine.py::run_task_with_retry)
      delay_seconds: 5

  - name: raw2cleansed_accounts
    script: raw2cleansed/raw2cleansed.py
    params:
      table: accounts
      source: raw
      target: cleansed
    depends_on: [landing2raw]

  # Job-reference task
  - name: run_other_job
    job: other_job_name   # calls another job as a subtask
    depends_on: []
```

## Trigger YAML — `triggers/<name>.yaml`

`triggers/`, the workspace's `dataforge.db` and the job's `env_file` live in the workspace's state
folder: the workspace folder itself, unless the registry gives the workspace a `state` folder
(`docs/subsystems/compat.md`, "The state folder"). A python task gets that folder's path in
`DATAFORGE_WORKSPACE_STATE`.

A trigger says when jobs run (`dataforge/models.py::TriggerModel`, read by `dataforge/parser.py::load_trigger`):

```yaml
name: daily              # the file name without .yaml
cron: "0 9 * * *"        # UTC; registered as local time (docs/caixas/casa.dataforge.agendamento.md)
enabled: true            # false: register-triggers removes its OS task
jobs:
  - workspace: GetFinance  # may name another workspace's job
    job: finance_daily
    params: {}             # defaults under each task's own params
```

`dataforge register-triggers <ws>` registers each one, and the OS task runs `dataforge scheduled-run
-- <ws> <name>`, which starts every job of the list (`dataforge/cli.py::scheduled_run`): `params` are merged
under each task's `params`, so a task's own value wins (`::scheduled_run`).
