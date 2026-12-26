---
topic: Commands
read_when: "When invoking project CLI / scripts, running tests, or the API server; running the GetFinance workspace's demo (`finance_demo`) or its tests; `dataforge stop`, the background process and its auto-shutdown"
last_synced_at: "2026-05-23T01:13:02Z"
related_issues: [df-3qd, df-3ul]
transversal: true
---

# Commands

## Setup (dev home on the Linux disk)

Every session starts in `~/src/DataForge` (a clone on ext4) and works in a worktree of it with its
own venv; the Windows folder is prod only: `workspaces/`, `dataforge.db` and `.venv-prod`, changed
only by `scripts/prod/deploy.sh` ("Updating prod"). Nobody runs `git pull`, tests or code edits
there. Why (decided in ADR 0005, df-7aut): WSL reaches `/mnt/c` over 9p, about twice as slow for
tests and 100 times for `git worktree add`; and dev and prod shared one working tree, so a pull
there was a deploy and test leftovers landed in prod. The bd
database lives in the clone's `.beads`, backed up to C: by the `dataforge-beads-backup.timer`.

```bash
# Once: the clone and its venv (uv; Python from .python-version, versions from uv.lock; ~2 s warm)
git clone git@github.com:<owner>/DataForge.git ~/src/DataForge && cd ~/src/DataForge
uv sync --frozen                                      # runtime + groups dev, quality and produto (ninho), both packages editable
.venv/bin/pre-commit install                          # gitleaks, leakguard (files and commit message), quality gate, target marks, the C4 checks (`scripts/arquitetura/conferir.py`); post-merge: the prod deploy ("Updating prod")
printf '%s\n' <win>/ninho-dados/financas > .leakguard-workspaces  # the state folder: commits checked against its real values

# Per task: a worktree with its own venv (uv sync --frozen of its own uv.lock; ~1 s + fetch)
scripts/dev/new-worktree.sh <issue> <branch> [<base>]  # base defaults to origin/main
# Done (after the PR merged or the work was dropped):
git worktree remove .worktrees/<issue> && git branch -D <branch>
```

A uv venv has no `pip`. Dependencies live in `pyproject.toml` (the engine's runtime, and the `dev`,
`quality` and `produto` groups; `produto` installs ninho editable) and `ninho/pyproject.toml` (the
product's runtime), two packages of one uv workspace (df-8x0m.23.14.8), and are pinned in `uv.lock`, the one list of versions dev, CI and prod install (df-n8ac.12).
Change one with `uv add` / `uv lock --upgrade-package <name>`, then `uv sync`; `uv sync` also removes
what the lock does not list. Renovate opens the upgrade PRs, weekly, with automerge (`.github/renovate.json5`, df-n8ac.27),
except for the quality gate's tools (moved by hand) and for a new Python (`.python-version`): that PR
opens only after Lucas ticks it in the Dependency Dashboard issue, and a person merges it (df-n8ac.31).
`DATAFORGE_HOME` for dev is the worktree you work in: a workspace resolves through the registry
`$DATAFORGE_HOME/workspaces.yaml` (`GetFinance` is `ninho/financas/pipeline`) or under
`$DATAFORGE_HOME/workspaces/<name>`, so with the clone as home `dataforge run` runs the main
checkout's scripts, not your change. The clone (`~/src/DataForge`) is right only for work outside a
worktree. Never point it at the Windows folder.

### GetFinance workspace (df-bsb2.2)

`ninho/financas/pipeline` is versioned in this repo and changes like any other file: in a DataForge
worktree, a branch and a PR. Its `README.md` says what its data is, how the demo and the real job
differ and how its tests work.

```bash
# From a worktree, with its venv and DATAFORGE_HOME set to the worktree:
dataforge run GetFinance finance_demo                 # the whole pipeline on synthetic data, no .env (~6 s)
dataforge run GetFinance finance_daily                # the real job: Pluggy fetch, needs a .env (prod)
pytest ninho/financas/pipeline -m 'not integration'     # the workspace's pipeline tests, fake data (CI job tests-getfinance)
pytest ninho/financas/pipeline -m integration         # real data (GETFINANCE_DATA), read-only
git commit -m '... (<issue>)'                          # the guard checks the real values of GETFINANCE_DATA
```

A Claude session has `GETFINANCE_DATA` (`<win>/ninho-dados/financas/data`) in every Bash command,
its subagents' included: the SessionStart hook `scripts/sessions/lifecycle.py` derives it from
`~/.config/dataforge/prod.env` and writes it to `CLAUDE_ENV_FILE` (df-77r53). A session that set it
already keeps its own; without prod.env nothing is exported. So a plain `pytest
ninho/financas/pipeline` also runs the `integration` tests on the real data: keep `-m 'not
integration'` for the everyday run.

The demo writes the workspace's state folder of the checkout it runs in, `ninho-dados/financas/`
(`workspaces.yaml`; its `data/`, `dataforge.db` and the demo's `ninho-dados/ninho.db`, all gitignored;
df-8x0m.23.14.13.6); delete `ninho-dados/financas/data/` and `ninho-dados/ninho.db` to start over. Its fetch refuses a `data/raw/` it did not write, and the real fetch refuses one the demo
wrote (`data/raw/SYNTHETIC`). The workspace's tests run in their own pytest process (its
`pytest.ini`; its `tests` package cannot share one with the engine's), so `pytest tests` does not
reach them.

One leak guard covers the whole repo, the workspace included: `scripts/leakguard.py` (pre-commit and
CI job `leak-scan`). It is the command; its parts are `scripts/leakguard_checkout.py`,
`leakguard_patterns.py`, `leakguard_values.py` and `leakguard_files.py`, each a mutation target in
`testloop.toml` with its tests in `tests/test_leakguard_<part>.py` (df-n8ac.36). It reads the real values from `GETFINANCE_DATA`, `.leakguard-workspaces` (state folders, each with
`data/raw`; a listed folder without it fails) or the
main checkout's `ninho-dados/financas/data/` (the finance workspace's state folder), and fails outside CI when it finds none: a
session has `GETFINANCE_DATA` already (above); a shell outside one sets it on the command, never
`LEAKGUARD_NO_REAL_DATA` on this machine (that waiver is for someone with no real data at all). The workspace's own README, section "Leak guard", has the detail.

## Updating prod (Windows)

Prod is `.venv-prod` in the Windows folder, a non-editable install that the Task Scheduler runs,
plus the workspaces under `<win>/workspaces/`. `scripts/prod/deploy.sh` updates both, and the
post-merge hook runs it after a fast-forward of main in the main checkout (paths from
`~/.config/dataforge/prod.env`; read its header); the deploy workflow and a Windows task make that
fast-forward to a commit whose CI is green ("The automatic deploy" below). It builds the ninho screens of HEAD
(`npm ci` and `npm run build` in `ninho/telas` of the exported tree; `node` and `npm` must be on the PATH of
`bash -l` in WSL, `NPM` overrides the command), then the two wheels, `dataforge` (the engine) and `ninho` (the product, which carries that build), with `uv build --all-packages --wheel` (df-n8ac.56.1, df-8x0m.23.14.8; without `--wheel` uv goes through an sdist, which cannot hold the ninho package, whose project is its own folder). The build runs in a copy of `ninho/` in a temp folder on
the Linux disk (`npm ci --ignore-scripts`, then `npm run build`), and only its `dist` replaces the exported one. A failed
`npm ci` (network, registry) or a missing node or npm ends the deploy like a failed `uv build`: nothing changed, the
state stays `running` and the retry task tries again. A failed `npm run build` (a type error) exits 9, also
before anything changes in prod, and is not tried again (the same commit fails the same way): read
`$PROD_TMP/df-deploy.log`, fix, merge or run `scripts/prod/deploy.sh` by hand. It stops the ninho
server, runs `scripts/prod/update-prod.ps1` (keeps every release for `-Rollback`), then
`scripts/prod/mirror_workspace.py` copies `ninho/financas/pipeline` of the same commit over prod's
`workspaces/GetFinance` (df-bsb2.2.6.2, df-8x0m.23.14.3), and last starts the server again and runs its smoke test ("The deploy stops and
starts the ninho server" below). The mirror:

- it writes every file of the commit and deletes the files it wrote before that the commit dropped
  (`.mirrored-files` in the prod workspace lists them; without that file nothing is deleted);
- prod's own files are never written or deleted: `data/`, `.env`, `dataforge.db`,
  `triggers/` and caches; since df-8x0m.23.14.13.7 (2026-12-10) `data/`,
  `triggers/`, `dataforge.db` and `.env` live in `<win>/ninho-dados/financas`, the state folder of
  prod's own `<win>/workspaces.yaml` (`GetFinance: {folder: workspaces/GetFinance, state:
  ninho-dados/financas}`), which no deploy writes; the list stays as a guard
  (`scripts/prod/mirror_workspace.py::LOCAL_DIRS`, `::LOCAL_FILES`, `::CACHE_DIRS`);
- if the prod workspace has a `.git` (an old checkout of the private repo) it mirrors nothing and
  says so; prod switched to the mirror in df-bsb2.2.6.3 (closed);
- a failed mirror puts the workspace back and the deploy rolls the engine back too.

After a deploy that went through, it builds the C4 drawings of the same commit
(`scripts/arquitetura/modelo.py html`, LikeC4 by `npx`) and copies the page to
`<win>\arquitetura.html`: open that file on Windows to see the drawings of what is deployed
(df-oa3j). A failed build only warns and leaves the previous page.

**The ninho server stays on** (df-8x0m.23.66; the contract: `docs/architecture-v2/operations.md`).
Each deploy copies `scripts/prod/start-ninho.ps1` and `register-ninho-task.ps1` of its commit to
`<win>\ninho-servidor\`; it registers no task and writes no configuration. The Task Scheduler task
`\ninho\servidor` starts with the machine, as Lucas whether he is logged on or not (S4U, no
password), with no time limit, and runs `start-ninho.ps1`. That script reads
`<win>\ninho-servidor.env`, runs `python.exe -m uvicorn ninho.servidor.app:app --host 127.0.0.1
--port 8100` from `.venv-prod` with those values, appends the server's output to
`<win>\logs\ninho-servidor.log` and, when the server ends, starts it again after 10 seconds. The
loop is the script's because the Task Scheduler does not restart a task whose action exits non-zero
(df-muzy).

- **Lucas registers the task, once**: it needs administrator permission, which a session does not
  have, and asks for no password. With no server started by hand left running, in a PowerShell
  opened with "Run as administrator":
  `powershell -ExecutionPolicy Bypass -File '<WIN>\ninho-servidor\register-ninho-task.ps1'`.
  It registers the task, lets Lucas's own non-elevated processes (a session, a deploy) start and
  stop it, and starts it. Again only when a change to `register-ninho-task.ps1` changes the task;
  a new `start-ninho.ps1` is used from the server's next start.
- **The configuration** is `<win>\ninho-servidor.env`: `NAME=value` lines, `#` for a comment, only
  `NINHO_` names; `NINHO_WORKSPACE` and `NINHO_BANCO` are required, `NINHO_DATAFORGE` is optional
  (without it the server uses the `dataforge.exe` of `.venv-prod`), and on prod
  `NINHO_FINANCAS_ESTADO=<WIN>\ninho-dados\financas` (df-8x0m.23.14.13.7: without it the server looks
  for the lake, the notices and the edits in the workspace folder, which no longer has them). The register script writes it
  with that folder's values when it does not exist; from then on it is Lucas's, and no deploy and no
  session writes it. A missing or wrong file ends the start script with exit 2, said in the log.
- **Stop and start by hand** (outside a deploy, which does it itself):
  `Stop-ScheduledTask -TaskPath '\ninho\' -TaskName 'servidor'` ends the script and, with it, the
  server and whatever the server started (the script holds them in a Windows job object, since the
  scheduler ends only the script's own process),
  `Start-ScheduledTask -TaskPath '\ninho\' -TaskName 'servidor'` starts them. `Stop-Process` of the
  server alone only makes the script start it again. The state:
  `(Get-ScheduledTask -TaskPath '\ninho\' -TaskName 'servidor').State` (`Running` while it is up).

**The deploy stops and starts the ninho server** (df-8x0m.23.67; the contract:
`docs/architecture-v2/operations.md`, "A deploy with the server up"). Nobody stops or starts
anything by hand for a deploy; the server is down for about a minute. In order:

0. **Build.** The ninho screens of the commit are built (`npm ci`, `npm run build`) before anything else
   touches prod; see "Updating prod" above for the failures (exit 9, or `running` and tried again).
1. **Closed windows.** Between 05:30 and 06:30 every day (the `finance_daily` trigger at 06:00) and
   on Sunday from 09:30 to 10:30 (the `backup` trigger at 10:00), Brasilia time, the deploy refuses
   before it builds anything: exit 5, nothing changed. (`DEPLOY_NOW`, any `date -d` time, stands for
   the clock in `tests/test_prod_deploy.py`.)
2. **A job running.** `update-prod.ps1 -Check` refuses while a `job_runs` row of `<win>/dataforge.db`
   is `running` or `pending` (exit 5) or a process runs from `.venv-prod` (exit 3, "Prod is busy"
   below), before the server is stopped: stopping the task ends a job the server started (an
   `aplicar`).
3. **Stop.** `scripts/prod/ninho-task.ps1 -Stop` stops the task `\ninho\servidor` when it runs the
   server from `.venv-prod`, and waits (up to 60 s) until the task is not `Running` and nothing
   listens on port 8100. A server that does not stop in time: it is started again and checked,
   exit 7 (not a "run it again" refusal: the stop was tried, and the retry task does not repeat it). A `-Stop` that fails otherwise (a PowerShell error, such as access denied to the task)
   exits with its own code: nothing changed, but a retry will not help. No such task (Lucas has not
   registered it, it is disabled, or it runs another venv): the deploy goes on with no stop, start
   or smoke test; a server started by hand from `.venv-prod` then makes update-prod refuse (exit 3).
   A deploy killed (HUP, TERM, INT; a closed session) while the server is stopped starts the task on
   its way out, before it writes anything, and then says so; the state file stays `running`, so the
   next deploy reports it. The deploy's output goes through `tee` processes that outlive a closed
   session's pipe or terminal, so a dead reader never ends a deploy halfway; the whole output of
   the last deploy is in `$PROD_TMP/df-deploy.log` (`PROD_TMP` of `prod.env`).
4. **Install** (update-prod) and **mirror**, as above.
5. **Start and smoke test.** `ninho-task.ps1 -Start` starts the task; `ninho-task.ps1 -Smoke`, from
   Windows with no session, waits up to 90 s for `/` to answer 200, then `/calendario/`
   must answer 200, and `/api/eu`, `/api/financas/meses`, `/api/lista/itens`, `/api/desejos` and
   `/api/calendario/dias` 401 (`/api/pessoas` is open, df-szrn9). It prints one `<route> <status>` line each.
6. **A failed smoke test** stops the server, puts prod's `workspaces/GetFinance` back as it was before
   the mirror (`mirror_workspace.py --undo`, from the journal the mirror left in its backup folder),
   rolls back to the release before (`update-prod.ps1 -Rollback`), starts it and runs the smoke test
   again: exit 6. The output says only what was checked: `the release before is back and the ninho
   server answers`, `no ninho task: the server was not checked`, or `prod needs a look` when the
   undo, the rollback or the server failed. Any other failure after the stop (install, mirror) rolls back and starts
   the server the same way; a refusal or a failed Python move (3, 4, 5) starts it on the release
   that was there.

A release is every wheel of one build (df-8x0m.23.14.8.1): deploy.sh passes them all as one
comma-joined `-Wheel` (`-File` hands it over as one string, which update-prod.ps1 splits), and each
installed distribution must carry its wheel's sha256. `current.json` names them in `wheels` (a
release recorded before names one, in `wheel`, and `-Rollback` reads either). The release id is
`sha256-` and the first 12 digits of the wheel's sha256; with several wheels, the first 12 digits
of the sha256 of their sorted sha256s. Before installing, an update or a `-Rollback` uninstalls
every distribution installed from a local file (the deploy's own wheels; dependencies come from
the index): pip installs in its own order, and the old dataforge wheel, which held `ninho/`, would
take the ninho wheel's files with it when uninstalled after it. So a rollback to a release without
a package also removes that package.

Each release keeps a copy of `start-ninho.ps1` and `register-ninho-task.ps1`
(`.venv-prod\dataforge-releases\releases\<stamp>\ninho-servidor`, named `ninho_scripts` in
`current.json`), and `-Rollback` puts that copy back in `<win>\ninho-servidor\`. A release recorded
before df-8x0m.23.67 has no copy: rolling back to it leaves the scripts as they are.

While an install runs, `attempt.json` beside `current.json` names the release it replaces. An
install that fails leaves that file, and `-Rollback` then returns to that release and removes the
file; `previous.json`, one release older, stays as it is (df-p8fn3).

**Exit codes of `scripts/prod/deploy.sh`:** 0 deployed; 3 prod is busy (another deploy holds the
lock, or a process runs from `.venv-prod`), nothing changed, run it again
later; 4 the move to the release's Python failed and the old venv is back; 5 refused inside a
closed window or while a job runs, nothing changed, run it again after; 6 the smoke test failed and
prod went back to the release before; 7 the ninho server did not stop in time, nothing was
installed and it was started again; 8 `update-prod -Check` itself failed, nothing changed, run it
again later; 129, 130, 143 killed by HUP, INT, TERM (the server started
again); anything else, a failed step (rolled back) or a failed `ninho-task -Stop` (nothing changed).

Each deploy works in its own folder, `$PROD_TMP/df-deploy-<sha>` (the wheels, the constraints, the
workspace's backup). A deploy that went through removes the old ones and keeps its own and those
`current.json` and `previous.json` of `.venv-prod\dataforge-releases` still name, which a
`-Rollback` reads (df-o8hd); a deploy that did not go through removes none.

One deploy runs at a time: a second one while another holds the lock exits 3 and changes nothing.
`$PROD_TMP/df-deploy.state` (`PROD_TMP` of `prod.env`) says `running <sha> <time>` from the start and `finished <sha> <exit>` at
the end; when the shell that ran the pull dies mid-deploy (a session closed during `git pull`), the
next deploy says `did not reach its end` and starts over (df-4j83). Prod itself then is the release
before, as `.venv-prod\dataforge-releases\current.json` shows.

**The automatic deploy** (df-8x0m.23.58, df-8glmv). Nobody runs `git pull` for a deploy, and only a
commit of main that a green `ci` run of a push contains reaches prod. The pushes queue (one run,
one waiting; df-n8ac.77), so a merge in the middle of a burst has its run cancelled and reaches prod
with the first green run at or after it. A red main, runs still running, queued or cancelled and a
GitHub that does not answer deploy nothing; prod waits for the next green run. The deploy is Linux (the clone inside WSL) on a Windows machine where nothing
keeps WSL on, so what starts it lives in Windows and goes through `wsl.exe`, which turns WSL on
when it is off. Two things run `scripts/prod/auto-deploy.sh` in the main checkout:

- **The workflow `deploy`** (`.github/workflows/deploy.yml`), as soon as the `ci` run of a push to
  main ends green, on the self-hosted runner of this machine (label `dataforge-prod`). It gives the
  script the green commit, so a merge is on prod about a minute after the green run that contains it (its own, or a later one when its run was cancelled). The run shows on
  GitHub (`gh run list --workflow deploy`): red when the deploy failed, a warning when it was
  refused.
- **The Windows task `\dataforge\deploy-retry`**, at the logon and every 5 minutes. It asks GitHub
  which commit ahead is green (`gh api`, the newest first) and is what tries a refused deploy again
  and deploys what the runner missed (the machine was off, GitHub Actions was down).

Both tasks (the runner is `\dataforge\deploy-runner`) run as the owner and only while the owner is
logged on to Windows: after a restart with nobody logged on, the ninho server is up but nothing
deploys until the logon.

Each run:

1. `git fetch origin main`, then `git merge --ff-only <the green commit>`, and the post-merge hook
   deploys as above. Under a tip that is not green, the newest green commit below it is deployed.
2. It reads `$PROD_TMP/df-deploy.state` for the commit checked out. `finished <HEAD> 0`: nothing to
   do. Refused (`3`, `5`, `8`: prod busy, a closed window, a job running, a check that broke), a `running` left by a killed
   deploy, or another commit: it runs `scripts/prod/deploy.sh`, so a refused deploy is tried again
   on every run until it goes. Any other code: that deploy failed and prod went back to the release
   before; it is **not** tried again (each try takes the ninho server down for a minute), and every
   run exits 1 until a new green commit reaches main or someone runs `scripts/prod/deploy.sh` by hand.

It forces nothing: a main checkout off main, or one that cannot fast-forward, fails the run and
deploys nothing. A `git fetch` that fails (no network yet, after WSL or Windows wakes up) only skips
the pull of that run. A refusal has no limit of tries (a check that broke, exit 8, is tried again too): a job row stuck in
`running`, or the DataForge app left open, holds every deploy back until it is gone. A failed
`npm run build` (exit 9) is not tried again; a failed `npm ci` leaves `running` and is. A deploy that
dies before the server is stopped (a failed `uv build`) leaves `running` and is tried again on
every run too.

**Who is told when it is stuck** (df-yxaly; the owner's choice: a notice to the session, no
message to a phone). `scripts/prod/deploy_status.py` runs at the start of every Claude session (a
SessionStart hook in `.claude/settings.json`) and prints one notice, which the session sees, for
the first of these:

- the last deploy of the commit checked out failed (any code but 0, 3, 5, 8; it is not tried again);
- the task `\dataforge\deploy-retry` is disabled (someone turned it off); when Windows does not
  answer, nothing is said;
- prod has not followed main for two hours. The clock is `$PROD_TMP/df-deploy.pending`: `deploy.sh`
  writes the time there at the first deploy tried after the last one that went through, and removes
  the file when a deploy goes through, so later merges and later tries do not restart it. Time with WSL off
  counts only after a first try: a refusal late at night is "9 h" to the first session of the morning;
- the main checkout is behind origin/main by a commit older than an hour: no commit ahead has a
  green CI (main is red, the runs ahead wait or were cancelled, or GitHub does not answer), or the merge fails (the checkout is off main or
  cannot fast-forward).

It prints nothing while prod follows main. Each notice comes with its bead (df-686ra): each cause
has a key (`falhou-<exit>`, `retry-desligado`, `prod-atrasada`, `checkout-atras`) and the bead the
label `aviso:deploy-<key>`; with none of that label open the script creates one (a P1 bug), and the
sessions after it name the same id. The session that sees it works on that bead. When bd fails or
takes more than 20 s, the notice says so and names the label to open one by hand. By hand:
`python3 scripts/prod/deploy_status.py`.

**The ninho admin panel shows it too** (df-fghwr). `deploy.sh` rewrites `$PROD_HOME/deploy.json` at its
start and at its end (`deploy_status.py record`): the last deploy that went through (kept until another
does), the last try and its exit, the last try that failed (the first notice above) and since when prod has
not followed main (`df-deploy.pending`). The server reads it through `NINHO_DEPLOY`, which `start-ninho.ps1`
sets to that file. The panel highlights a failed deploy, or prod more than two hours behind, until a deploy
goes through: a later try that starts, is refused or dies keeps the failure. A deploy killed midway leaves
the file of its start (no exit code).

To see the state of the deploys:

```bash
cat ~/.cache/dataforge-auto-deploy.last                    # what the last run of the task said
cat "$PROD_TMP/df-deploy.state"                            # finished <sha> <exit> (PROD_TMP of prod.env)
cat "$PROD_HOME/deploy.json"                               # what the ninho admin panel reads
gh run list --workflow deploy --limit 5                    # the runner's deploys
gh api repos/{owner}/{repo}/actions/runners -q '.runners[]|"\(.name) \(.status)"'   # online, as GitHub sees it
scripts/prod/win.sh ps "Get-ScheduledTask -TaskPath '\dataforge\' | Get-ScheduledTaskInfo"   # last and next run
scripts/prod/auto-deploy.sh                                # run it now, in the main checkout (it waits for the deploy)
```

A session that needs its merged PR on prod waits for the CI of main (`gh run list --branch main
--event push --limit 6`, and look for the first green run at or after the merge commit: the list may show one running, one pending and one cancelled run that are not the session's merge; the pushes to main queue, one run and one waiting, so it may first wait for the
run before its merge, and a merge in the middle of a burst has its run cancelled and is deployed by the
next green one: df-n8ac.77) and the `deploy` run after it; it never runs `git pull` in the main
checkout, which would deploy a commit whose CI has not passed.

To stop it (a risky change is about to merge, prod must stay as it is): both ways in, or the other
one deploys: `gh workflow disable deploy` and `scripts/prod/win.sh ps
"Disable-ScheduledTask -TaskPath '\dataforge\' -TaskName 'deploy-retry'"`; `gh workflow enable
deploy` and `Enable-ScheduledTask` turn them on. The runner itself stays up: `Stop-ScheduledTask`
on `deploy-runner` would end only the task's own process and leave the runner listening.

**The runner** (df-8glmv) is GitHub's Actions runner for Windows, in `%USERPROFILE%\actions-runner`,
outside the repository and the prod folder, registered to this repository as `dataforge-prod` with
the label `dataforge-prod`. Only the workflow `deploy` asks for that label; the CI runs on GitHub's
own machines. The repository is public and this machine holds the real data, so workflow runs from
a fork's pull request need approval from every outside contributor (`gh api
repos/{owner}/{repo}/actions/permissions/fork-pr-contributor-approval` says
`all_external_contributors`): never approve a run of a pull request that changes a workflow. A
`workflow_run` workflow runs the file of main, so a pull request cannot change what `deploy` does.
Installing it, once per machine, in the owner's PowerShell (no administrator), then the two tasks:

```powershell
$ver = (gh api repos/actions/runner/releases/latest -q .tag_name).TrimStart("v")
mkdir $env:USERPROFILE\actions-runner; cd $env:USERPROFILE\actions-runner
Invoke-WebRequest "https://github.com/actions/runner/releases/download/v$ver/actions-runner-win-x64-$ver.zip" -OutFile runner.zip
(Get-FileHash runner.zip -Algorithm SHA256).Hash    # compare with the release notes' win-x64 checksum, then:
Expand-Archive runner.zip .; del runner.zip
.\config.cmd --unattended --url https://github.com/<owner>/DataForge --name dataforge-prod --labels dataforge-prod `
    --work _work --replace --token (gh api -X POST repos/<owner>/DataForge/actions/runners/registration-token -q .token)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File \\wsl.localhost\Ubuntu\home\<user>\src\DataForge\scripts\prod\register-deploy-tasks.ps1
```

`register-deploy-tasks.ps1` registers and starts both tasks (read its header); run it again only
when it changes a task. The runner updates itself, and its task is started again within 30 minutes
when it has ended. Two runs of `auto-deploy.sh` at once (the workflow and the task) do not collide:
the second finds `$PROD_TMP/df-auto-deploy.lock` held and does nothing.

By hand, the deploy is `scripts/prod/deploy.sh` in the main checkout, never `update-prod.ps1` on its
own (df-cj2f): deploy.sh builds the ninho screens and the wheels of one commit, exports that same
commit's `uv.lock` as the pip constraints (`uv export --all-packages --no-emit-workspace`: the pins of
both packages, and no `-e ./ninho` line, which pip refuses in a constraints file), passes its `.python-version` as `-Python`,
and mirrors its workspace. Run by hand with any other constraints, update-prod installs what they
say: an old constraints file left in the releases folder downgraded ten packages of prod on
2026-11-18. A new dependency of a workspace reaches prod the same way: merge it, and the deploy of
that commit installs it.

**Prod is busy (exit 3).** update-prod refuses while any process runs from `.venv-prod` (a job
running is exit 5, above: wait for it). Usually
it is "DataForge em segundo plano" (`pythonw.exe -m dataforge background`, the API server and the
tray icon), which stays up after the admin window closes until its grace period runs out. When the
deploy of a change the session needs on prod keeps stopping here, the session closes it itself,
without asking Lucas (Lucas, 2026-11-21; df-u6st), never while a job runs: (1) no `job_runs` row of the Windows `dataforge.db` is `running` or `pending`; (2)
`scripts/prod/win.sh ps '& "$env:DATAFORGE_HOME\.venv-prod\Scripts\dataforge.exe" stop'`
(no `--force`: it answers `há job rodando` and stops nothing while a job runs); (3) an admin
window still open (`dataforge gui`)
is closed with `Stop-Process -Id <pid>`; (4) the listing below shows nothing, and
`scripts/prod/auto-deploy.sh` runs again in the main checkout. Outside a deploy a session does not stop it.
**The ninho server holds prod too** (df-8x0m.23.20.4, df-5dy3). While it runs from `.venv-prod`
(`python.exe -m uvicorn ninho.servidor.app:app --host 127.0.0.1 --port 8100`), update-prod refuses (it
reads the state of the task `\ninho\servidor`: the task's processes run in another Windows session,
and a non-elevated process sees them without path or command line and cannot stop them; who listens
on the port is `(Get-NetTCPConnection -LocalPort 8100 -State Listen).OwningProcess`), and
`dataforge stop` does not know it. `scripts/prod/deploy.sh` stops it through its task and starts it
again by itself ("The deploy stops and starts the ninho server" above); update-prod run by hand
still refuses while it runs. When `Get-ScheduledTask` finds no such task, Lucas has not registered
it yet and the server was started by hand: `Stop-Process -Id <pid>` (no `-Force`), deploy, and ask
Lucas to register the task, which starts the server. After a deploy, the smoke test has already
checked the routes with no session; by hand, check from Windows, with no session: `/` and `/icone-180.png` answer 200, `/api/eu` and one route of each module answer 401 with no `WWW-Authenticate` header, and `POST /api/entrar` with an invented name answers 401. The 200 of a data route needs a session (df-8x0m.23.31). A session checks it itself as Lucas (Lucas, 2026-12-01; df-0ch6x): `scripts/prod/ninho-com-login.sh /api/eu /api/financas/transacoes "/api/financas/resumo?mes=2026-11" ...` (quote a route with a query; another method is `METODO[=STATUS]:/api/rota`, with a JSON body of string fields after a `#`: `'POST=202:/api/financas/coleta#origem=tela'`, df-qa063) opens a session with his name (there is no password, df-szrn9), prints one `<route> <status>` line per route, and ends the session; it never prints the name, the token or a body. It reads `~/.config/dataforge/ninho-login.env` (outside the repository, mode 600). Only Lucas writes that file, in a WSL terminal of his own, and writes it again when he changes his name in the Ajustes (the script's 401 says so: the name is all that says who he is):

```bash
install -m 600 /dev/null ~/.config/dataforge/ninho-login.env && read -rp 'seu nome no ninho: ' u && printf 'NINHO_LOGIN_NOME=%q\n' "$u" > ~/.config/dataforge/ninho-login.env; unset u
```

Without the file the script exits 2 and says so; a session never reads the file aloud and never puts its value on a command line (the name is a real one: it stays out of commits, beads and PRs).
To see who holds prod:
`scripts/prod/win.sh ps "Get-CimInstance Win32_Process | ? ExecutablePath -like '*DataForge\.venv-prod*' | Select ProcessId,ParentProcessId,CreationDate,CommandLine | Format-List"`.
A crash of the server shows in the Windows Application log (event 1000, `pythonw.exe`) and in
`<win>/logs/background.log` as a `Started server process` with no `Shutting down` before it.

(`<win>`/`<c-tmp>`: the Windows folder and a temp folder on C: as WSL sees them; `<WIN>`/`<C-TMP>`: the same as Windows paths.) The script installs wheels and builds none:
they are deploy.sh's, with the ninho screens built into the ninho one (df-n8ac.56.6).

## Running a prod job by hand (df-9m6m)

Any session may run any prod job to test something, without asking (Lucas, 2026-11-18). Today:
GetFinance `finance_daily`, `refazer`, `coleta` (the daily only when the Pluggy has something new), `backup`. A job's writes (raw partition, cleansed,
curated, `job_runs`, backup zips) are the pipeline's own, not an experiment's. Run it from the clone
or a worktree, with nothing to build by hand (df-vqiis):

```bash
scripts/prod/run-job.sh GetFinance finance_daily
```

It runs `dataforge run <workspace> <job>` of prod's `.venv-prod` with `DATAFORGE_HOME` at prod
(from `~/.config/dataforge/prod.env`), waits for the end and prints each task's status, the first
failed task with the end of its output, and the run's status as the last line. It refuses, running
nothing, in the closed windows (05:30-06:30, the daily trigger; Sunday 09:30-10:30, the backup;
Brasilia time, `scripts/prod/closed-window.sh`, which the deploy shares; exit 5), while a deploy
runs (exit 4) and while another run holds the workspace (exit 3, `--if-busy refuse`). Its other exit
codes are `dataforge run`'s: 0 success, 1 failed, 2 invalid request (or no prod `dataforge.exe`). A run's history is in the run's own output: no need to read `dataforge.db` by hand.

- A second `finance_daily` fetch in a UTC day is a new file of that day's raw partition
  (df-8x0m.23.78): nothing is lost or overwritten.
- `backup` by hand pushes out no zip of another week: which ones stay is in `docs/caixas/casa.backup.md` (df-x6b87).
- Any other write to the Windows path still asks Lucas first.

**Checking what prod serves** (df-p0pu; the rule is in `CLAUDE.md`, the hook in
`docs/bead-check.md`). A ninho data route needs a session: `scripts/prod/ninho-com-login.sh
<route>...` ("The ninho server holds prod too" above); a route is `/api/rota` (a GET that must
answer 200) or `METHOD[=STATUS]:/api/rota`, as in `POST=202:/api/financas/aplicar` (no body is sent,
and a POST does on prod what the route does: this one runs the job). A route with no login (the DataForge admin API, port 8000, with
`dataforge serve` of `.venv-prod` up): `scripts/prod/win.sh http <port> <route>`
prints the status Windows sees.

**Calling Windows from WSL** (df-9d1gl.6): `scripts/prod/win.sh ps '<command>'` runs a PowerShell
command from `C:\` (from a WSL folder the current directory is a `\\wsl.localhost` path, and the
python of `.venv-prod` then imports the WSL checkout), with stdin closed, `$env:DATAFORGE_HOME` at
prod and a timeout (`WIN_TIMEOUT`, 60 s; exit 124): a `Start-Process` with
`-RedirectStandardOutput` keeps `powershell.exe` from returning until its child ends, so check what
it started with a second call. `scripts/prod/win.sh http <port> <route>` asks with Windows' curl:
the curl of WSL does not reach Windows' `127.0.0.1` and answers `000`. To see a screen without a
browser in WSL: `scripts/prod/win.sh ps "& 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
--headless=new --window-size=1280,500 --virtual-time-budget=8000 --screenshot=<C-TMP>\tela.png <url>"`;
crop it and delete it, since it shows real data. A bead that deletes a served part shows the opposite: after the
deploy the deleted route answers 404 and the screens that stay still answer 200.

**The job's notices become beads** (df-mdug). `finance_daily` keeps its pending notices in
`<prod>/ninho-dados/financas/data/avisos/pendentes.jsonl` (df-hsey). At each session start the
SessionStart hook runs `scripts/beads/avisos_financas.py` in the background (`async`: it took 20 s of each
start; df-tvipw), which only reads that file: a notice whose
key has no open bead gets one (labels `getfinance`, `aviso:<hash of the key>`), an open one gets a
`visto de novo em <date>` note once per date, and a notice the last closed bead of its key already
handled creates nothing. The session sees one line per bead created or noted, with its next message.

## Registering triggers with the OS scheduler

```powershell
# Windows, in an ELEVATED PowerShell (Run as administrator), with prod's own dataforge.exe:
$env:DATAFORGE_HOME='<WIN>'
& '<WIN>\.venv-prod\Scripts\dataforge.exe' register-triggers <ws>                 # all triggers of <ws>
& '<WIN>\.venv-prod\Scripts\dataforge.exe' register-triggers <ws> --trigger daily # only one
```

Re-registers each enabled trigger from its file (disabled ones are removed), with the command of
the `dataforge` that runs it and the S4U logon (runs whether or not you are logged on; no password).
Elevated, there is no prompt; non-elevated, Windows shows a UAC consent prompt per trigger, and a
declined prompt leaves the task "only when logged on" with a warning. Check afterwards:
`schtasks /Query /TN '\DataForge\<ws>\trigger\<name>' /XML` shows `<LogonType>S4U</LogonType>`
and the prod `dataforge.exe`. Rules and costs: `docs/architecture.md` "OS scheduler registration".

## Testing

```bash
# Run all tests with coverage. tests/conftest.py sets QT_QPA_PLATFORM=offscreen unless you set it (df-m4tz)
pytest tests/ -v --cov=dataforge --cov-report=term-missing

# Run a single file
pytest tests/test_cli.py -v

# Test order is random (pytest-randomly prints the seed); reproduce or switch it off:
pytest tests --randomly-seed=1234
pytest tests -p no:randomly

# Changed lines and branches no test runs (engine and workspace suites), against origin/main (exit 1 if any); before a PR
python scripts/testloop/cli.py diff-cover [--compare-branch REF]
# The same on the test files that name a changed file only (up to 40 files and 90 s; pr_open.py runs it before the push)
python scripts/testloop/cli.py diff-cover --changed
```

See `docs/testing.md`.

## Lint, dead code, import contracts, dependencies

```bash
python scripts/quality/gate.py check     # ruff, vulture, import contracts, deptry; fails only on findings above the baseline
```

See `docs/quality-gate.md`.

## CLI — from project root

```bash
source .venv/bin/activate
export DATAFORGE_HOME="$(pwd)"   # required: otherwise workspaces don't resolve

# Canonical pipeline run (top-level form):
dataforge run <workspace> <job>          # e.g. dataforge run GetFinance finance_demo
dataforge run <workspace> <job> --detach # for a program: prints one JSON object with the run id at once; the run goes on by itself
dataforge run-state <run_id>             # one JSON object: run_id, workspace, job, state, started_at, finished_at, failed_task, reason
dataforge run-state <run_id> --wait      # same object, answered only when the run has ended (one process follows the whole run)
dataforge run-state <run_id> --wait --timeout 30   # gives up after 30 s: answers the state so far, exit 4
#   state: pending | waiting (queued behind another job of the workspace) | running | success | failed
#   exit codes: 0 answered, 1 the job failed (run without --detach) or a detached run that never started, 2 invalid request or unknown id, 3 reserved for "busy", 4 `--wait --timeout` ran out (docs/architecture-v2/engine-interface.md)

dataforge --version                      # 'dataforge <version>' from the installed package's metadata (the release prod runs)
dataforge init <workspace_name>
dataforge validate --workspace <name>
dataforge jobs list --workspace <name>
dataforge execucoes list --workspace <name>
dataforge execucoes logs <id> --workspace <name>
```

`execucoes logs <id>` prints the output (stdout and stderr) task row `<id>` stored when it ended,
under a `--- execução #<id> · <job>/<task> · <status> ---` header, as stored (not as rich markup).
Exit 1, with a message, when the id does not exist or the row has no output yet (a task still
running, or one that printed nothing). Like `execucoes list`, it reads the workspace's run history,
`dataforge.db` in its state folder, where `dataforge run`, `scheduled-run` and the API write the task
rows (their run rows are in `$DATAFORGE_HOME/dataforge.db`); a workspace that never ran has none, and
reading creates none (df-ahua.16.14). Before df-ahua.16.2 it looked for a
`logs/execucao_<id>_*.log` file that nothing writes, and always failed.

## CLI — from inside workspace dir (auto-detect)

```bash
cd workspaces/<name>
dataforge validate
dataforge jobs list
dataforge execucoes list
dataforge execucoes logs <id>
```

## API Server (Phase 1.2+)

```bash
# Start FastAPI dev server
uvicorn dataforge.api:app --reload --port 8000
```

```bash
# Start the server via the CLI (default 127.0.0.1:8000)
dataforge serve [--host H] [--port P] [--reload]
```

`--host H` adds H to `DATAFORGE_ALLOWED_HOSTS` (the Host names the API accepts beyond
loopback; see `docs/subsystems/api.md`). `--host 0.0.0.0` or `::` sets it to `*`, warns that
the data is reachable on the network without login, and prints URLs with `127.0.0.1`.
`--port P` also sets `DATAFORGE_PORT=P` for the process (and the `--reload` child), so every client it
starts finds it.

### One local server, started on demand

`dataforge gui` is a client of a single local server on `127.0.0.1:<port>`
(`$DATAFORGE_PORT`, default 8000). Each calls `instance.ensure_server()`: it asks `/health` who owns the
port (service name, a fingerprint of the code, and the home), reuses the server when it is this
DataForge (same home, same code), and otherwise starts the background process detached (below) and
waits up to 20 s for it. Concurrent starts are serialized by a lock file (`<home>/locks/instance-start.lock`).
It refuses, with a message, when the port belongs to another program (set `DATAFORGE_PORT`), to a
DataForge of another home, or to a DataForge of another version (quit it from the tray, or
`dataforge stop`, and open again). A start that does not answer in time points at `<home>/logs/background.log`.

```bash
dataforge background    # hidden command (not in --help); you normally never run it by hand
```

`background` is the "DataForge em segundo plano" process: the API server, plus a tray icon when the
desktop has one (menu "Abrir DataForge", which launches `dataforge gui`, and "Sair", which asks first
if a job is running). It has no window of its own and its output goes to `<home>/logs/background.log`.
"Sair" confirmed with a job running: the server stops answering at once, but the process exits only when the task running at that moment finishes (its child process
is not killed); the job's later tasks do not start and its run is left unfinished.

**Auto-shutdown.** Every admin window sends a presence heartbeat every
30 s (`HEARTBEAT_SECONDS`) and a goodbye when it closes; a window silent for 120 s (`EXPIRY_SECONDS`)
counts as closed, so a crash does not keep the server up. The background process checks every 10 s and
quits once no window is present and no job runs inside the server for 60 s (`GRACE_SECONDS`;
override with `DATAFORGE_GRACE_SECONDS`, in seconds; an invalid or negative value falls back to 60).
So it ends about 1 min after the last window closes. A server that no window ever connected to counts
from its start.

```bash
dataforge stop [--force]
```

Asks the running DataForge to shut down (`POST /api/instance/shutdown`) and waits up to 10 s for the
port to go quiet. Output and exit codes:

| Case | Output | Exit |
|------|--------|------|
| Stopped | `DataForge desligado` | 0 |
| Nothing on the port | `nenhum DataForge rodando` | 0 |
| Invalid `DATAFORGE_PORT`, port owned by another program or another home | the reason | 1 |
| Job running and no `--force` | `há job rodando` | 1 |
| Server started by `dataforge serve --reload`, or any server without a stop handler | `este servidor não pode ser parado por aqui; use Ctrl+C` | 1 |
| Could not reach it, or non-202 answer | `falha ao falar com o DataForge: ...` or the server's detail | 1 |
| Still answering after 10 s | `o DataForge ainda responde na porta <port>` | 1 |

A DataForge of another version but the same home is still stopped. `--force` stops it even with a job
running: the server stops answering at once, but the process does not exit at once. The background
process exits when the task running at that moment finishes (the job's later tasks do not start, as
with "Sair"); a plain `dataforge serve` waits for the whole job before it exits. `dataforge serve` (without `--reload`) registers the same stop handler, so `stop` also ends a
plain `serve`; it is still normally stopped with Ctrl+C, and with `--reload` Ctrl+C is the only way. `serve`
never shuts itself down: only the background process has the auto-shutdown.

## ninho house server (walking skeleton df-8x0m.23.13; the four pieces: `docs/architecture-v2/README.md`)

The product's own server, in the `ninho/` package (it never imports `dataforge`; an import contract
in `pyproject.toml` guards both ways). It reads the published tables of a workspace straight from
the Delta files, read-only. Synthetic data only in dev: run the demo first.

**The whole skeleton with one command** (df-8x0m.23.13.6): copies the GetFinance workspace to a
scratch folder, runs `finance_demo` there and serves the routes and the screen over that copy; the
copy is removed when the server stops (Ctrl+C, SIGTERM, Ctrl+Break on Windows). Never the
checkout's own workspace. It sets `NINHO_BANCO` to `<the copy's folder>/ninho.db` (df-8x0m.23.20.3),
so the list starts empty and goes away with the copy, and creates there one person with every
module, whose name comes from `NINHO_ESQUELETO_NOME` (read only by the skeleton, never by the
server): who the screen offers at "Quem é você?". That person also gets the admin mark (the control
panel). Run again on the same `--home`, she gets every module and the admin mark. Other people, each
with the calendar and one module of the bar, are created when their variable is set: `NINHO_ESQUELETO_NOME_LISTA`
(the list) and `NINHO_ESQUELETO_NOME_DESEJOS` (the wishlist; df-8x0m.23.23.2).
Once the people exist, the demo becomes the one person with the finance module's: the skeleton opens
the edits database with her (the adoption moves the placeholder owner's dictionary and accounts to her)
and runs `refazer`, so every published table says she owns it and nothing shows pending
(df-8x0m.23.6.8.14, df-5exw.13).

```bash
NINHO_ESQUELETO_NOME=<a name> python scripts/dev/esqueleto.py   # http://127.0.0.1:8100/
NINHO_ESQUELETO_NOME=<a name> python scripts/dev/esqueleto.py \
  --endereco <address> --porta <port> --home <folder>                  # the copy goes to <folder> and stays
```

The same command is what the end-to-end test (`pytest tests/ninho/test_esqueleto.py`: the server as
a process, read, correct, apply, read back, and a list item there and back, over HTTP, ~15 s) and
the screen's browser test start.

By hand, on a workspace of your own:

```bash
# From a worktree, with its venv and DATAFORGE_HOME set
dataforge run GetFinance finance_demo
export NINHO_BANCO=<a folder that exists>/ninho.db
python -m ninho pessoas criar <name> --modulos financas,lista
# the workspace is not <home>/workspaces/<folder> in a checkout, so the apply needs the engine's home
NINHO_WORKSPACE=$DATAFORGE_HOME/ninho/financas/pipeline NINHO_DATAFORGE_HOME=$DATAFORGE_HOME \
  uvicorn ninho.servidor.app:app --host 127.0.0.1 --port 8100
curl -c ninho.cookies -H 'Content-Type: application/json' -d '{"nome": "<name>"}' \
  http://127.0.0.1:8100/api/entrar                                    # 204 and the session cookie, kept in the file; 401 for a name nobody has
curl -b ninho.cookies http://127.0.0.1:8100/api/eu                     # {"id", "nome", "modulos"}: whose the session is
curl -b ninho.cookies http://127.0.0.1:8100/api/financas/transacoes   # every month, newest first, each with its bank
curl -b ninho.cookies 'http://127.0.0.1:8100/api/financas/resumo?mes=2026-03'  # totals and the outgoings by category, ready to show
curl -b ninho.cookies http://127.0.0.1:8100/api/financas/edicoes     # corrections, categories, version, pendente
curl -b ninho.cookies http://127.0.0.1:8100/api/financas/avisos      # what the pipeline left pending (data warnings); empty after a good run
curl -b ninho.cookies -X PUT -H 'Content-Type: application/json' -d '{"transacao_id": "<transaction id>", "subcategoria": "<one of the categories>"}' \
  http://127.0.0.1:8100/api/financas/correcoes   # saved in the edits tables of the app database (the workspace's banco_app connection); the id goes in the body, never in the path
curl -b ninho.cookies -X POST http://127.0.0.1:8100/api/financas/aplicar                # "apply": the server asks the engine (`dataforge run ... --detach`); answers the run id: the refazer going when it was asked after the last edit, else one queued behind the run that holds the workspace (the one asked last while it has not started)
curl -b ninho.cookies 'http://127.0.0.1:8100/api/financas/aplicar/<run id>?esperar=60'   # the run's state (an apply's, a statement's or a fetch's); esperar holds the answer until it ends (up to 60 s)
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' -d '{"origem": "tela"}' http://127.0.0.1:8100/api/financas/coleta   # the fetch, never queued: run_id to follow and motivo (null, recente within 10 minutes of the last one, ocupado); origem banco has no floor
curl -b ninho.cookies -H 'Content-Type: application/pdf' --data-binary @extrato.pdf \
  'http://127.0.0.1:8100/api/financas/extratos?nome=extrato-2026-01.pdf'   # keeps the PDF in `extratos` beside NINHO_BANCO and asks the job `refazer`; 201 with `execucao`; 413 over 20 MB, 415, 422, 409 (same bytes or name)
curl -b ninho.cookies http://127.0.0.1:8100/api/financas/extratos            # the PDFs the person logged in sent
curl -b ninho.cookies -X POST http://127.0.0.1:8100/api/financas/extratos/job   # asks the `refazer` job again, like the apply
curl -b ninho.cookies 'http://127.0.0.1:8100/api/financas/extratos/<run id>?esperar=60'   # the state of that run
```

- `NINHO_DATAFORGE`: the DataForge executable the server calls; default, the `dataforge` installed
  next to the server's interpreter. The server never imports `dataforge` and needs no DataForge
  server up. The engine's home is taken as two folders above `NINHO_WORKSPACE`.

- `NINHO_WORKSPACE`: the workspace folder, whose `connections.yaml` the server reads.
- `NINHO_FINANCAS_ESTADO` (optional): the workspace's state folder; the server reads
  `<it>/data/curated/<table>`, the notices and the edits there. Unset, the workspace folder. In a
  checkout it is `ninho-dados/financas` (`workspaces.yaml`), and on prod `<WIN>\ninho-dados\financas`.
- `NINHO_BANCO`: the app database of ninho (`docs/architecture-v2/server-modules.md`), a SQLite file
  the server creates with each module's tables on first use; its folder must exist. It holds the
  people of the house, so unset, or its folder missing, every route answers 503, finances included
  (its edits are in the file of the workspace's `banco_app` connection, on prod this same file). Only the server and `python -m ninho
  pessoas` write to it. Read on every request, like the others here.
- **Who is using it, per person, by session, with no password** (df-8x0m.23.31, df-szrn9;
  `docs/architecture-v2/people-and-visibility.md`, "The session"): `POST /api/entrar` with the JSON
  `{"nome"}` of a person of `pessoas` (below), in any case, answers 204 and the cookie `ninho_sessao`
  (`HttpOnly`, `Secure`, `SameSite=Strict`, 90 days); an unknown or empty name answers 401. The
  screen asks "Quem é você?" with the people of `GET /api/pessoas`; there is no HTTP Basic, and no
  answer carries `WWW-Authenticate`. Every other `/api/` route but `/api/pessoas` and `/api/sair` (204 even without one) answers 401 without a live session.
  The cookie's token is random; the table `sessoes` of `NINHO_BANCO` keeps only its SHA-256, so a
  session survives a restart of the server. A session lives 90 days from its last use: a use more
  than a day after the last one pushes the expiry and sends the cookie again. `POST /api/sair` ends
  the session of the request (204, also without one). `python -m ninho pessoas sair <name>` ends
  every session of the person. Each module answers only to a person who has it, 403 to anyone else: `/api/financas/*`
  needs `financas`, `/api/lista/*` needs `lista`, `/api/desejos*` needs `desejos`, `/api/calendario/*` needs
  `calendario`; `/api/eu` needs only a session. The files of the screen (`/`, its scripts and icons) are open
  to anyone: they hold no data (`ninho/servidor/app.py::tela`).
  Modules changed by the command count from the next request. With curl, the cookie file (`-c` at
  `/api/entrar`, `-b` after) carries the session, on `127.0.0.1` too.
- `GET /api/eu`: `{"id", "nome", "modulos", "admin"}` of the person of the session.
- `PUT /api/eu/nome` with `{"nome"}`: the person of the session changes their own name (df-szrn9.4; the
  field "Seu nome" of the screen's Ajustes) and gets the body of `GET /api/eu` with the new one. 422
  with the reason for a name that cannot be kept, 409 when someone else has it in any case; changing
  only the case of one's own is allowed. The sessions stay: they are of the id. The name is what the
  person touches at "Quem é você?", so `~/.config/dataforge/ninho-login.env` is written again after
  Lucas changes his ("Prod is busy").
- `GET /api/pessoas`: `{"pessoas": [{"id", "nome"}]}`, the people of the house, in the order they
  were created, to anyone (no session needed); never the modules. What a wish's `de_quem` points to.
- Finance routes per person: `transacoes`, `meses`, `resumo`, `conferencia`, `investimentos` and `edicoes` answer
  the rows of the person logged in; the admin adds `?pessoa=<id>` for another person's, or `?pessoa=sem-dono` for the
  rows nobody owns; anyone else asking is 403, and so is a write with `?pessoa=` of another person, the admin's too
  (`docs/architecture-v2/published-tables.md`, "Routes of the house server").
- `GET /api/financas/investimentos`: `{"holdings": [{holding_uuid, nome, apelido, instituicao, subtipo, vencimento, valor}],
  "investido"}`, every active holding of the person (counts in the Investido, worth more than zero) with the alias she saved. `PUT
  /api/financas/investimentos/apelido` with `{"holding_uuid": ..., "apelido": ...}` saves it and `DELETE` with
  `{"holding_uuid": ...}` removes it (204); 404, 422 and 503 as in [finanças](caixas/casa.ninho.financasNinho.md). An
  alias shows as the holding's name after the next apply.
- `GET /api/admin/contas` and `PUT /api/admin/contas` (`{"account_uuid": ..., "pessoa_id": <id> | null}`): whose each
  published account is, for a person with the admin mark only, 403 to anyone else
  (`docs/architecture-v2/edits.md`, "The owner of each account").
- `GET /api/financas/transacoes`: `{"transacoes": [...]}`, the person's rows of
  `fact_transaction_classified` over all months, newest first, with the columns in `ninho/financas/leitura.py`
  (`COLUNAS`), plus `banco` (the `institution` of the account in `dim_account`, `null` for an account it does not
  have) and `revisado` (df-65be2: ~300 bytes a row, so the screen reads them all at once). 401 without a valid login,
  403 to a person without `financas`, 503 naming the table when `fact_transaction_classified` or `dim_account` does
  not exist yet (the pipeline has not run there).
- `GET /api/financas/meses`: `{"meses": ["AAAA-MM", ...]}`, the months that have rows in
  `fact_transaction_classified`, newest first. Same 401, 403 and 503 as the route above.
- `GET /api/financas/resumo?mes=AAAA-MM`: the month's summary, the arithmetic done by the server (with
  `&ate=AAAA-MM`, the summary of the months from `mes` to `ate`: the sums add up, the balances are the ones of `ate`):
  `{"mes", "entrou", "saiu", "sobrou", "fatura", "na_conta", "na_conta_corrigido", "na_conta_nao_fecha", "investido", "categorias": [{"grupo",
  "categoria", "valor", "parcela", "largura", "transacoes": [{"id", "date", "nome", "valor", "conta"}]}]}`.
  Money is a number as in the transactions route; a figure the month has no row for is `null` (a month
  with no data is 200 with every figure `null` and `categorias: []`). `parcela` is the category's
  fraction of `saiu` (`null` if nothing went out), `largura` its fraction of the biggest category (never below 0: a category with a negative `valor`, a refund larger than the spend, is 0);
  categories come biggest first. `na_conta_corrigido` (never null) is true when `na_conta` counts an account by
  its calculated balance, because the bank's balance contradicted itself (`report_liquidity.caixa_corrigido`,
  df-27rx1); `na_conta_nao_fecha` (never null) when an account's balance there does not close with its transactions
  and was not corrected (`caixa_nao_fecha`, df-19vnu). Reads `report_saude`, `report_saude_categoria`, `report_liquidity`,
  `report_investimentos`, `report_cartao` and `fact_transaction_classified`. Same 401, 403, 422 as
  the routes above; 503 names the first table that does not exist.
- `GET /api/financas/conferencia`: `{"intervalos", "suspeitos", "explicacoes"}`: the rows of `conferencia_saldo` and
  `lancamentos_suspeitos` (dates and instants as ISO text; each `null` when the pipeline has not published it, still
  200) and the logged person's explanations. `PUT` and `DELETE /api/financas/explicacoes` (body
  `{"conta", "ate", "motivo"}` on PUT, `{"conta", "ate"}` on DELETE: the account never goes in the path) mark and unmark a difference as explained: 422 for an interval that does not
  exist or already closes, an end that is not an instant or an empty reason; 404 for undoing what is not marked.
- `GET /api/financas/decisoes`: `{"decisoes": [...]}`, the logged person's answers to the cases of her queue. `PUT`
  (body `{"transacao_id", "motivo", "decisao", "mesmo_que"}`, `decisao` one of `nao_e_real`, `e_real`, `sao_o_mesmo`)
  answers the case (the entry under that `motivo` in `lancamentos_suspeitos`) and `DELETE` (body `{"transacao_id",
  "motivo"}`) undoes that answer: 404 for a case not in her queue, 422 for a decision outside the list or a `mesmo_que`
  not of hers, 503 naming the table not published (df-5exw.9).
- `PUT /api/financas/divisoes` (body `{"transacao_id", "modo", "outra_pessoa"}`, `modo` one of `metade`, `tudo_do_outro`)
  splits an expense of the logged person with another person who has finances, at once (no apply); `DELETE` (body
  `{"transacao_id"}`) undoes it: 404 for a transaction not hers or not split, 422 for an income or a wrong
  `outra_pessoa` (df-rzldh.2).
- Tests: `pytest tests/ninho/test_leitura.py` (runs `finance_demo` on a scratch copy, ~10 s).

**The shopping lists** (`ninho/lista`, df-8x0m.23.20.1, lists df-jck71): lists shared by everyone, in
the tables `lista_listas` and `lista_itens` of `NINHO_BANCO`. A list is `{id, nome, icone, cor, fixada,
arquivada, ordem, criada_em}`; the first use makes Mercado and Diversos and puts the items from before in
Mercado. Items are `{id, texto, comprado, adicionado_por, criado_em, comprado_em, lista_id}` (times in
UTC ISO); `adicionado_por` is the name of the person logged in, as it is stored. Clearing the bought
items moves them to the history (column `limpo_em`, df-ah1t0): they leave `/itens`, show in
`/historico` and come back with `/desfazer-limpeza`. `/carimbo` changes with any change to the lists
or their items (df-7xeyb). Every route needs a person with the module
`lista`; 503 without `NINHO_BANCO`. For the phone that sends a change later, or again (df-4x4ht.9): the two
creations take an `id` made on the phone (a UUID in 32 hex digits; taken: 409; an `op_id` beside it has to
be the same value) and every other write an
`op_id`, in the body or, in a `DELETE`, as `?op_id=`; sent again, a change is applied once and answers 2xx
(204 with nothing when what it changed was deleted since); the same `op_id` with another request is 409, a bad
one 422. The applied ones stay 30 days in the table `lista_operacoes`.

```bash
NINHO_BANCO=<a folder that exists>/ninho.db uvicorn ninho.servidor.app:app --port 8100
curl -b ninho.cookies http://127.0.0.1:8100/api/lista/listas         # {"listas": [...]}: in their order
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' -d '{"nome": "Farmácia", "icone": "💊", "cor": "#f2c6c2"}' \
  http://127.0.0.1:8100/api/lista/listas                                   # 201 at the end of the order (fixada, arquivada optional); bad field: 422
curl -b ninho.cookies -X PATCH -H 'Content-Type: application/json' -d '{"arquivada": true}' \
  http://127.0.0.1:8100/api/lista/listas/<id>                              # nome, icone, cor, fixada, arquivada, ordem; unknown id: 404
curl -b ninho.cookies -X DELETE http://127.0.0.1:8100/api/lista/listas/<id>        # 204; with items: 422; unknown id: 404
curl -b ninho.cookies http://127.0.0.1:8100/api/lista/itens          # {"itens": [...]} of every list: to buy first (newest on top), then the bought ones
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' -d '{"texto": "pão", "lista_id": "<id>"}' \
  http://127.0.0.1:8100/api/lista/itens                                    # 201 with the item; no lista_id: the first list not archived; unknown list: 404; empty or over 200 characters: 422
curl -b ninho.cookies -X PATCH -H 'Content-Type: application/json' -d '{"comprado": true}' \
  http://127.0.0.1:8100/api/lista/itens/<id>                               # the item; unknown id: 404
curl -b ninho.cookies -X DELETE http://127.0.0.1:8100/api/lista/itens/<id>         # 204; unknown id: 404
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' -d '{"lista_id": "<id>"}' \
  http://127.0.0.1:8100/api/lista/limpar-comprados                         # {"limpos": [ids]} moved to the history, of that list (unknown: 404); no body: of every list; with "ids": only those among the bought ones
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' -d '{"ids": ["<id>"]}' \
  http://127.0.0.1:8100/api/lista/desfazer-limpeza                         # {"devolvidos": n}: back on their lists, bought; an id not in the history is skipped
curl -b ninho.cookies http://127.0.0.1:8100/api/lista/carimbo        # {"carimbo": "<16 hex>"}: another one after any change
curl -b ninho.cookies http://127.0.0.1:8100/api/lista/historico      # {"itens": [{lista_id, texto, comprado_em, vezes}]}: each item once per list (no accents nor case), last bought first
```

- Tests: `pytest tests/ninho/test_lista.py` (~2 s). Who gets in to each route of finances, the list,
  the wishlist and the calendar (two invented people, the finance calls stubbed) and `/api/eu`:
  `pytest tests/ninho/test_login.py` (~2 s). How a session opens, lives and ends:
  `pytest tests/ninho/test_sessao.py` (~2 s). In the tests `auth=<name>` on a request
  means "asked by this person": the client (`Cliente`, `tests/ninho/conftest.py`) enters and sends
  the session's cookie. The tests share an app database with `ana`
  (every module) and `beto` (every one but finances) (`tests/ninho/conftest.py`).

**The wishlist** (`ninho/desejos`, df-8x0m.23.22.1, lists df-q0f5n): wishes, each on one list, all
seen and edited by everyone, in the tables `desejos_desejos` and `desejos_anotacoes` of
`NINHO_BANCO`. A wish is `{id, titulo, lista_id, de_quem, adicionado_por, realizado, realizado_em,
criado_em, anotacoes: [{id, texto, link}], presente}`: `de_quem` is the owner of its list, the id of a
person (`/api/pessoas`) or `null` for both. A wish is added and moved by `lista_id` only: `de_quem` in
a body is 422; `link` is true when the whole note is an
http or https address with a host (never `javascript:`, `ftp:` or text around it). Title up to 200
characters, note up to 2000, at most 50 notes per wish, no tab, line break or other control
character (422). Marking fulfilled keeps the first time; unmarking clears it. Deleting a wish deletes
its notes. Every route needs a person with the module `desejos`; 503 without `NINHO_BANCO`.
For the phone that sends a change later, or again (df-4x4ht.10): the creations of a wish, a note and a list
take an `id` made on the phone (a UUID in 32 hex digits; taken: 409; an `op_id` beside it has to be the same
value) and every other write an `op_id`, in the body of a `PATCH` or of a `PUT` of the gift, or as `?op_id=`
in a `DELETE`; sent again, a change is applied once and answers 2xx (204 with nothing when the person no
longer sees what it changed, deleted or hidden from them); the same `op_id` with another request is 409, a bad
one 422. The applied ones stay 30 days in the table `desejos_operacoes`.

The surprise gift (df-8x0m.23.23.1): a person who is not the owner marks "vou dar" on a wish of one
person's list (table `desejos_presentes`, at most one mark per wish). Every wish answered
carries `presente`: always `null` for its owner and for a wish of both;
for the others `null` or `{de: <name of who will give it>, meu: <is it me>, dado: <already given>}`. The
mark has two steps (df-yataq): "vou dar", then "dei" (`PUT .../presente/dado`), which goes back to
"vou dar" with `DELETE .../presente/dado`; the owner's "recebi" is still `realizado`. The owner's own wish and a
wish of both are 422 on every gift route, checked before the mark is
read, so the owner gets the same answer marked or not. Moving the wish to a list of another owner
deletes the mark; deleting the wish deletes it; fulfilling does not.
Only who marked unmarks or moves the step (anyone else not the owner: 409, as is marking a wish someone else marked).

```bash
curl -b ninho.cookies http://127.0.0.1:8100/api/desejos             # {"desejos": [...]}: not fulfilled first (highest priority first, none as 2; newest on top within one), then fulfilled (most recent on top); notes in the order written; ?lista=<id> only that list's (unknown list: 404)
curl -b ninho.cookies -X POST -H 'Content-Type: application/json'   -d '{"titulo": "bicicleta", "lista_id": "<lista>", "anotacoes": ["https://exemplo.invalid/bici"]}'   http://127.0.0.1:8100/api/desejos                                       # 201 with the wish; anotacoes is optional; no list, or an unknown one: 422
curl -b ninho.cookies -X PATCH -H 'Content-Type: application/json' -d '{"realizado": true}'   http://127.0.0.1:8100/api/desejos/<id>                                  # titulo?, lista_id? (moves it), realizado?, prioridade? (1 baixa, 2 média, 3 alta, null: none): the wish; unknown id: 404; unknown list: 422
curl -b ninho.cookies -X DELETE http://127.0.0.1:8100/api/desejos/<id>                       # 204, with its notes
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' -d '{"texto": "a cor azul"}'   http://127.0.0.1:8100/api/desejos/<id>/anotacoes                        # 201 with the wish, the note at the end
curl -b ninho.cookies -X DELETE http://127.0.0.1:8100/api/desejos/<id>/anotacoes/<anotacao_id>  # 204; a note of another wish: 404
curl -b ninho.cookies -X PUT http://127.0.0.1:8100/api/desejos/<id>/presente                 # 200 with the wish, presente {de, meu: true}; again: no change; own wish or both's: 422
curl -b ninho.cookies -X DELETE http://127.0.0.1:8100/api/desejos/<id>/presente              # 204, also with no mark (and from "dei"); own wish or both's: 422; someone else's mark: 409
curl -b ninho.cookies -X PUT http://127.0.0.1:8100/api/desejos/<id>/presente/dado            # 200 with the wish, presente {de, meu: true, dado: true}; with no mark it marks it given; again: keeps the first time; the same 422 and 409
curl -b ninho.cookies -X DELETE http://127.0.0.1:8100/api/desejos/<id>/presente/dado         # 200 with the wish, back to "vou dar"; with no mark: no change; the same 422 and 409
```

The lists (df-q0f5n.1): a list is `{id, nome, icone, cor,
dono, escondida_de, fixada, arquivada, ordem, criada_em}`, all of one kind (df-rlba6). `nome` up to 60 characters, `icone`
up to 16 (an emoji), `cor` `#rrggbb` (kept in lower case), `dono` and
`escondida_de` the id of a person or `null` (`escondida_de` only on a list of a person, never its owner nor the person sending it), `ordem` an integer from
-1000000 to 1000000; `dono` does not change after creation. The first use of a database from before the lists turns the three parts
into three lists named "Desejos", one per person and one of both, holding every wish. A list
hidden from a person (df-q0f5n.3) never reaches that person: not in `GET /listas` nor `GET /api/desejos`, and
every route by the id of that list or of a wish on it answers what it answers for an id that does not exist.

```bash
curl -b ninho.cookies http://127.0.0.1:8100/api/desejos/listas      # {"listas": [...]}: by ordem, then oldest first
curl -b ninho.cookies -X POST -H 'Content-Type: application/json'   -d '{"nome": "livros", "icone": "📚", "cor": "#addcaa", "dono": null}'   http://127.0.0.1:8100/api/desejos/listas   # 201 with the list, at the end; escondida_de?, fixada?, arquivada?
curl -b ninho.cookies -X PATCH -H 'Content-Type: application/json' -d '{"fixada": true}'   http://127.0.0.1:8100/api/desejos/listas/<id>   # nome?, icone?, cor?, escondida_de?, fixada?, arquivada?, ordem?: the list; dono: 422; unknown id: 404
curl -b ninho.cookies -X DELETE http://127.0.0.1:8100/api/desejos/listas/<id>                # 204 when empty; with items (fulfilled too): 422
```

- Tests: `pytest tests/ninho/test_desejos.py` (~7 s).

**The calendar** (`ninho/calendario`, df-8j22x.16, df-8j22x.20, df-8j22x.21, df-8j22x.23, df-8j22x.24, df-8j22x.25; contract in `docs/architecture-v2/calendar.md`): the items
of each person or of both, in the table `calendario_itens` of `NINHO_BANCO`; what was done is in `calendario_feitos`, the days that left a series in `calendario_excecoes`, and what each
change replaced, for 30 days, in `calendario_operacoes`. An item is `{id, tipo, titulo, de, ate, inicio, fim, dono, etiqueta_id, escondido, repete, depois_de_feito}`:
`tipo` is `compromisso`, `afazer` or `lembrete`; `de` and `ate` are its first and last days (`2026-12-25`), both
`null` only on an afazer without a date; `inicio` and `fim` (`09:30`) are the hours of a compromisso,
which starts on `de` at `inicio` and ends, later, on `ate` at `fim`: both or neither (neither: whole days); `dono` is the id of a person who has the module, or `null` for both; `etiqueta_id` is one of the tags of the house (table `calendario_etiquetas`), or `null`; `repete` is the rule of a series, an RRULE like `FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TH;UNTIL=20271231` (`FREQ` also `DAILY`, `MONTHLY` or `YEARLY`), and `depois_de_feito`, only of an afazer, how many days after it is done it comes back: one, the other or neither (`null`). Title up to 200 characters, in
one line. An item with `escondido` true, only on one's own, never reaches the other person, in no route, and does
not move their stamp. Every route needs a person with the module `calendario`; 422 with the reason for a value
that does not hold; 404 for an id that is not there or is hidden from who asks; 409 when what is saved does not allow the
change; 503 without `NINHO_BANCO`. Every change answers its `op_id` (a UUID in 32 hex digits, made by who asks or by the
server): sent again with the same one it counts once, and `POST /desfazer` undoes it.

```bash
curl -b ninho.cookies 'http://127.0.0.1:8100/api/calendario/dias?de=2026-12-01&ate=2026-12-31'   # {"hoje": "<today in the house>", "dias": [{dia, itens}]}: every day asked for (at most 42), its items in order (reminders, to-dos, whole days, then by when each starts), each with ocorrencia, its first day, and feito; a series is there once for each occurrence, with the same id and its own de and ate; an item is on every day it touches, and one that ends at 00:00 not on that last day; an afazer that is done, on the day it was done and, of a single day, on its own. With today among the days, also "atrasados": the afazeres not done whose last day has passed
curl -b ninho.cookies http://127.0.0.1:8100/api/calendario/sem-data  # {"hoje", "itens"}: the afazeres without a date, the oldest first, to do and done today; ocorrencia null
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' \
  -d '{"tipo": "compromisso", "titulo": "dentista", "de": "2026-12-25", "inicio": "09:00", "fim": "10:00"}' \
  http://127.0.0.1:8100/api/calendario/itens                       # 201 with the item and op_id, which is its id; ate? (without it, one day), dono? (without it, who creates), etiqueta_id? (one that is not there: 422), escondido?, repete? or depois_de_feito?, id? (made on the phone, a UUID in 32 hex digits: sent again with the same item, the one saved as it is now; another item's id: 409)
curl -b ninho.cookies -X PATCH -H 'Content-Type: application/json' -d '{"de": "2026-12-28"}' \
  http://127.0.0.1:8100/api/calendario/itens/<id>                  # the item with only the fields sent changed, with op_id: any of the creation's but id; de without ate: that one day; de null: no date, only an afazer; op_id?; another type or day of an afazer already done: 409. A series also needs ocorrencia, the one touched, and alcance: so (it alone, which stops repeating), proximos (it and the next ones) or todos; the first two answer a new item, whose id is the op_id; de and ate are of that occurrence; a day the series does not have: 409
curl -b ninho.cookies -X DELETE 'http://127.0.0.1:8100/api/calendario/itens/<id>'   # {"op_id"}: deleted, with its done marks; op_id?; of a series, ?alcance=so&ocorrencia=2026-12-25, as in the PATCH
curl -b ninho.cookies -X PUT -H 'Content-Type: application/json' -d '{"ocorrencia": "2026-12-25"}' \
  http://127.0.0.1:8100/api/calendario/itens/<id>/feito            # {"op_id", "mudou"}: the afazer is done, and mudou is false when it already was; op_id?; ocorrencia is its first day, null without a date; not one it has now: 409; one with depois_de_feito goes to today plus those days, and its mark is on today; not an afazer: 422
curl -b ninho.cookies -X DELETE 'http://127.0.0.1:8100/api/calendario/itens/<id>/feito?ocorrencia=2026-12-25'   # {"op_id", "mudou"}: not done; no ocorrencia for one without a date; op_id?
curl -b ninho.cookies http://127.0.0.1:8100/api/calendario/etiquetas   # {"etiquetas": [{id, nome, cor}]}: the same for everyone, the oldest first
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' -d '{"nome": "casa", "cor": "#addcaa"}' \
  http://127.0.0.1:8100/api/calendario/etiquetas                   # 201 with the tag and op_id, which is its id; nome up to 24 characters, cor one of the six of ninho/telas/src/listas.tsx::CORES; id?, as in an item
curl -b ninho.cookies -X PATCH -H 'Content-Type: application/json' -d '{"nome": "lar"}' \
  http://127.0.0.1:8100/api/calendario/etiquetas/<id>              # the tag with nome, cor or both changed, with op_id; op_id?
curl -b ninho.cookies -X DELETE 'http://127.0.0.1:8100/api/calendario/etiquetas/<id>'   # {"op_id"}: deleted, and its items have none; op_id?
curl -b ninho.cookies -X POST -H 'Content-Type: application/json' -d '{"op_id": "<op_id>"}' \
  http://127.0.0.1:8100/api/calendario/desfazer                    # {"op_id"}: as it was before that change, also when asked twice; changed since by anyone: 409; not a change of who asks, or older than 30 days: 404
curl -b ninho.cookies http://127.0.0.1:8100/api/calendario/carimbo  # {"carimbo": "<16 hex>"}: another one after any change to what the person sees
```

- Tests: `pytest tests/ninho/test_calendario.py tests/ninho/test_calendario_repeticao.py` (~20 s).

**People** (`ninho/servidor/pessoas.py`, df-8x0m.23.6.1, df-szrn9; contract in
`docs/architecture-v2/people-and-visibility.md`): the people of the house, in the table `pessoas` of
`NINHO_BANCO` (`id, nome, modulos, criada_em, admin`), created on first use. There is no password: a
database from when there was one loses its `senha_hash` column the first time it is opened. A name is kept in
Unicode NFC without spaces at its ends; it is unique without telling upper from lower case (accents
included, and the same name typed in NFC or NFD is one person), has no tab, line break or
other control character, and at most 50 characters. Modules today: `financas`, `lista`, `desejos`, `calendario`. People are created only
by this command (a person changes their own name in the screen, `PUT /api/eu/nome` above), run on the server machine with the server's venv:

```bash
python -m ninho pessoas criar <nome> --modulos financas,lista   # name taken (any case): error
python -m ninho pessoas sair <nome>                              # ends every session of the person: every device asks "Quem é você?" again
python -m ninho pessoas modulos <nome> lista                     # replaces the modules; 'nenhum' leaves none; unknown module: error
python -m ninho pessoas admin <nome> [--tirar]                   # gives (or takes) the admin mark: sees everyone's finances, says which account is whose
python -m ninho pessoas listar                                   # name, modules, 'admin' when marked, created at (UTC)
python -m ninho financas contas-sem-dono <nome>                  # one-time: every published account nobody owns becomes <nome>'s; prints how many, never which (--workspace or NINHO_WORKSPACE)
python -m ninho financas triagem <nome> --relatorio <arquivo>   # first load: marks as reviewed (origin triagem) what passes the criteria of docs/caixas/casa.ninho.financasNinho.md, prints counts only; the report has real values, so a path inside a git repository is refused (--workspace or NINHO_WORKSPACE)
```

- The database is `--banco <file>` (after the action; it wins over `NINHO_BANCO`) or `NINHO_BANCO`;
  its folder must exist.
- Errors in Portuguese on stderr, exit code 1 (2 for a wrong use of the command), never a
  traceback: a name taken or not valid, an unknown module and a database that cannot be opened all
  change nothing.
- The server's sessions read this table (above).
- Tests: `pytest tests/ninho/test_pessoas.py` (~3 s).

### The ninho screen (`ninho/telas`, df-8x0m.23.13.5)

An iPhone-sized front (React + TypeScript + Vite + Tailwind). `src/App.tsx`
is the shell: a bottom bar switches between the modules, each with its screen in `src/<modulo>/`
(a new module is one entry in `MODULOS`; the calendar is not in it); `?tela=<modulo>` opens one, else the first
(df-8x0m.23.20.2). The shell first asks `GET /api/eu` whose the session is (without one it asks "Quem é você?", one touch on a name): the bar shows, and the page
mounts, only the modules that person has (df-8x0m.23.6.3; the browser test enters as a second person,
list only, created by the skeleton from `NINHO_ESQUELETO_NOME_LISTA`). The Finanças screen: the month's summary and its transactions by day, correct one category or several at once, "Há edições
não aplicadas", apply while following the run, reload. The server above hands out its built `dist/` at `/` to anyone, the pages (the calendar's, a second one with its own shell, at
`/calendario/`: `docs/architecture-v2/calendar.md`), their scripts and the icons alike: "Quem é você?" is in them, and Safari fetches the home-screen icon without
cookies (`ninho/servidor/app.py::tela`; df-8x0m.23.29). Finanças opens on the Resumo of today's month (df-ys7ut).
Money comes as the route gives it (`amount_signed`, reais as a JSON number) and is rounded to
centavos only on screen.

The Compras module (the module `lista`, the part "Compras" of "Listas" in the bar since df-75a62; `src/lista/`) opens on its
index of shopping lists (`src/lista/Indice.tsx`, df-jck71.2), like the Desejos index without owners: pinned lists on top,
then the others, the archived ones in a collapsed "Arquivadas (n)", each with how many items are still to buy; "+ Nova
lista" asks name, icon and colour, and the pencil edits them, pins, archives and deletes an empty list. A tap on a list
opens its screen (df-8x0m.23.20.3), with "Voltar para as listas", its icon and name on top: a field with "Adicionar" at the bottom, just above the bar and the keyboard (df-8p78f; Enter also adds;
the field clears and keeps the focus), the items to buy, then the bought ones struck through, a tap
marks or unmarks one, ✕ deletes one, "Limpar comprados" (of this list only) shows only when something is bought; who
added an item shows on its line, smaller, when it is someone else. The shell keeps every screen mounted and passes each
`aberta`: the list reads `/api/lista` only when its screen is open, and again when it is reopened or
the page becomes visible again (the other person may have changed it). Each change to the items shows on the tap
and waits in the queue, which sends it when the network is there; while one waits the screen shows its local copy,
and it reads the server again when the queue is empty; a tap discards any read still in flight. Once the list is on
screen, a re-read with no answer keeps it, from the copy, with "Sem rede" in the corner of the header, and one the
server refuses keeps it and shows a notice, which goes away at the next good re-read; only a first load that fails
with no copy shows the error with "Tentar de novo" (df-8x0m.23.20.7). The index and a list open without a network,
and creating, editing, pinning, archiving and deleting a list wait in the queue as the changes to the items do
(df-4x4ht.11, df-4x4ht.12, `docs/caixas/casa.telasNinho.listaTelas.md`).

The Desejos module opens on its index, the part "Desejos" of "Listas" in the bar (`src/desejos/Listas.tsx`, df-q0f5n.5, df-75a62; `?tela=listas&tipo=desejos`): it
reads `/api/desejos/listas`, `/api/pessoas` and `/api/desejos` (to count each list's open items) and
shows "Meus presentes" on top (df-pgm5t: the gifts I marked, by person, and how many are still to give; a tap
opens them with "Dei" and "Ainda não dei"), then the pinned lists, a group per person ("De <name>") and "Dos dois", the archived
ones in a collapsed "Arquivadas (n)" at the end. "+ Nova lista" (at the bottom, above the bar, in both indexes) asks name, icon, colour,
owner and, on a person's list, whom it is hidden from. Without a network the index shows the local copy, and
creating, editing, pinning, archiving and deleting a list wait in the queue, as in Compras (df-4x4ht.14,
`docs/caixas/casa.telasNinho.desejosTelas.md`). Holding the finger on a row
opens its edit: name, icon and colour, "Fixar no alto"/"Desafixar", "Arquivar"/"Desarquivar" and, on an empty
list, "Apagar lista". A tap on a list opens it:
The Desejos screen of one list (`src/desejos/Desejos.tsx`, df-8x0m.23.22.3, df-q0f5n.4), in the
Lista's mould (same loading, empty, error and re-read states): it reads what the index reads
(`GET /api/desejos`, `/api/desejos/listas` and `/api/pessoas`) and shows the wishes of its list. Without a
network it shows the local copy of that, and a change to a wish, or to the list by the edit on top, shows at the
touch and waits in the queue (df-4x4ht.13, df-4x4ht.14, `docs/caixas/casa.telasNinho.desejosTelas.md`); the gift
waits in the queue too, without showing done (df-4x4ht.18, below). On top, a back button to the
index, the list's icon on its colour, its name and its owner (a person's name or "Nós dois"). At the
bottom, above the bar, a field adds to this list ("Novo item"); each
item shows its title and its notes, and a note the server marks `link: true` is an
`<a target="_blank" rel="noopener noreferrer">` with the text as its href (never HTML built from the
text). A tap on the title opens the item: add a note (one field, text or address), ✕ deletes a note,
change the title, "Mover para" another list not archived (each named "<list> · <owner>", since the
three migrated lists are all called "Desejos"), "Realizado" and "Apagar" (does not ask: the item hides and the notice offers "Desfazer" for 8 s; the
delete is made only when the notice ends, so undoing keeps the other person's notes and gift mark).
Fulfilled items sit in a collapsed "Realizados (n)" at the end, where they can be unmarked or deleted.
An open item's "Editar" has a "Prioridade" select (★★★ Alta, ★★ Média, ★ Baixa, or "Sem prioridade");
the item shows the stars and "Prioridade alta" (média, baixa) under its title, and the open items come
highest priority first (none counts as "Média"), newest on top within one (df-j8t5v, df-gbrq9).
A person without the module `desejos` does not see it in the bar and the page never calls
`/api/desejos` (browser test: `beto`).
The surprise gift (df-8x0m.23.23.2): an open item on a list of another person (not one's
own, not of "Nós dois") shows "Vou dar este" (`PUT /api/desejos/{id}/presente`); once marked, the wish shows "Você vai dar"
under its title and the open wish "Dei" (`PUT .../presente/dado`) and "Não vou mais dar" (`DELETE`); once
given, "Você deu" and "Ainda não dei" (`DELETE .../presente/dado`, back to "vou dar", df-yataq); a mark
of someone else shows "<name> vai dar" or "<name> deu" with no button. The screen only shows the `presente` the server sends (always null
for the owner) and has no optimistic mark: a tap puts the request in the queue, and until the server answers
the card (and the row of "Meus presentes") shows what was asked in the place of the gift buttons, "Vou dar este: a
enviar", with the mark the server last sent (df-4x4ht.18); without a network it stays so, a reloaded page included.
A refused mark (409, 422) shows in the refused list with the server's message; in a browser that keeps nothing it
shows like any failed change. Browser test: `caio` (wishlist only) marks a wish of `ana` and then gives it in a context of his
own, and every `/api/desejos` answer `ana`'s page gets has `presente` null on her wishes.

```bash
cd ninho/telas     # scripts/dev/new-worktree.sh already ran npm ci and npm run build here
npm test           # unit tests (vitest); a *.test.tsx marked `@vitest-environment jsdom` renders components
npm run build      # type-check (src/ for the browser, tsconfig.node.json for e2e/ and the configs) + build dist/
                   # (served by the ninho server; not versioned)
npm run test:e2e   # builds, then Playwright at iPhone size against a ninho server on a scratch copy
                   # of the workspace after finance_demo (scripts/dev/esqueleto.py), on a free port it
                   # picks itself, so two sessions can run it at once (`NINHO_E2E_PORTA=<port>` fixes one)
npm run dev        # Vite dev server; /api goes to a ninho server on 127.0.0.1:8100
```

- The browser test enters as the skeleton's person (`ana`, set in `playwright.config.ts`) through
  `POST /api/entrar`, uses the
  worktree's `.venv/bin/python` (`NINHO_PYTHON` to change it) and Chromium
  with the iPhone 15 size, touch and user agent. `NAVEGADOR=webkit` runs it on WebKit, Safari's
  engine, which needs system libraries (`sudo npx playwright install-deps`) this machine lacks.
- `dist/` is not in git: a fresh worktree has none, and the ninho server answers 404 at `/` until you run
  `npm ci && npm run build` here (`new-worktree.sh` does not build it). The deploy and `telas-ninho` build it with the
  node of `ninho/telas/.node-version` (22, as installed in WSL; Renovate does not move it).
- CI job `telas-ninho` runs `npm test`, builds, and runs `scripts/ci_telas_build.py` (the page's
  files exist, its icons are the two expected) and uploads the build as artifact `telas-dist`; `windows-smoke`
  downloads it before `uv build` and checks the ninho wheel's copy with `--installed`. Prod's screens are built on
  Linux too (`deploy.sh`, in WSL). CI job `e2e-telas` runs every browser test (`npm run test:e2e`, Chromium)
  and `scripts/ci_e2e_telas.py`, which fails it on a failed, skipped or retried test, or none (df-t9lt);
  only a docs-only PR and a push of a tested tree skip it. On a PR it then runs again, with
  `--repeat-each`, the tests the PR changed (`e2e/mudados.mjs`, df-dht4f): each test whose lines changed
  and each test that uses a changed top-level helper (a `function`, or a `const`/`let` whose value is a
  function or a literal), directly or through another helper (df-31kds). A change elsewhere outside
  every test, on either side of the diff (an import, a `beforeEach`, a helper a `beforeEach` uses),
  sends the whole file; a comment or blank line between statements counts for nothing, nor does a test
  deleted whole (the old side shows it was a test, df-chygb). From 3 to 50
  times, within about 150 runs. A test that fails now and then shows up there, not on main later (df-h3lyp).
  `npm test` runs the tests of `src/` and of `e2e/mudados.mjs`.

### The Android shell (`ninho/celular`, df-8x0m.23.8.3)

A Capacitor project that opens the ninho screens of the server on her Android phone (what it does:
`docs/caixas/casa.telasNinho.md`). Node 24 (`.node-version`; `fnm install 24` once, then prefix the
commands with `fnm exec --using=24`):

```bash
cd ninho/celular
npm ci
npm test            # the start page's logic (node --test, testes/)
npm run preparar    # copies the logo and the font into www/, then `cap sync android`
```

The APK is built only in CI (job `apk-ninho`, when a PR touches `ninho/celular`, `ninho/identidade` or
`.github/`): this machine has no Android SDK, and heavy runs go to CI. Each run leaves the artifact
`ninho-apk` for 30 days: `gh run download <run id> -n ninho-apk -D <folder>`; send the `.apk` to the
phone and open it there (Android asks once to allow installs from that app).

**The signing key.** Android installs a new APK over the old one only when both carry the same
signature, so CI signs with one fixed key, kept outside the repository in
`~/.config/dataforge/ninho-android.jks` with its password in `~/.config/dataforge/ninho-android.env`
(both mode 600; made with `keytool -genkeypair -storetype PKCS12 -alias ninho -keyalg RSA -keysize
4096 -validity 36500`). Lose them and the next APK only installs after uninstalling the app (which
forgets the saved address). Lucas puts them into the repository's secrets once, from his own terminal,
without the values passing through a command line:

```bash
base64 -w0 ~/.config/dataforge/ninho-android.jks | gh secret set NINHO_CHAVE_BASE64
(. ~/.config/dataforge/ninho-android.env && printf %s "$NINHO_CHAVE_SENHA" | gh secret set NINHO_CHAVE_SENHA)
```

Without the secrets the job builds a debug APK (a warning says so), which checks the build but does
not install over a signed one.

**On the phone, the first time:** install Tailscale and log in to the tailnet; install the APK; open
ninho and paste the address (`https://<machine>.<tailnet>.ts.net`); then "Deixar a VPN sempre ativa"
opens Android's VPN screen, where the gear of Tailscale has "VPN sempre ativa".

## Architecture drawings (C4, LikeC4; df-8x0m.23.33)

The model is versioned in `arquitetura/` (`hoje.c4` = what prod runs today, `alvo.c4` = the v2
target, `spec.c4` = element kinds and tags). Node runs it through `npx` with a fixed version; nothing
is installed in the repo. Every command, and every step of the CI job `arquitetura` in order, is in
`arquitetura/README.md` ("Comandos"); its rules and checks are in the sections above that. One place
only: read them there. The page of the deployed commit is `<win>\arquitetura.html`, written by each
deploy ("Updating prod").

When prod changes shape, change `hoje.c4` and its twin in the target in the same change; the check
refuses one without the other ("Marcas do alvo").
