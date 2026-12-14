#!/usr/bin/env bash
# Run one prod job by hand with prod's own DataForge, from WSL (df-vqiis; the rules are in
# docs/commands.md, "Running a prod job by hand").
#
#   scripts/prod/run-job.sh GetFinance finance_daily
#
# Run it from the clone or one of its worktrees. Refuses, running nothing, in a closed window
# (closed-window.sh: prod's triggers run then), while a deploy holds the deploy lock and while
# another run holds the workspace (`--if-busy refuse`). Otherwise runs `dataforge run <workspace>
# <job>` of prod's .venv-prod with DATAFORGE_HOME at prod, waits for the end and passes on what it
# prints: each task's status and, when the run failed, the first failed task and the end of its
# output. The last line is the run's status.
# Exit codes: those of `dataforge run` (0 success, 1 failed, 2 invalid request, 3 workspace busy),
# 4 a deploy is running, 5 a closed window, 2 a usage error, no prod config or no prod dataforge.exe.
# RUN_JOB_NOW (any `date -d` time) stands for the clock in the tests.
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "uso: $0 <workspace> <job>" >&2
    exit 2
fi
config=${DATAFORGE_PROD_CONFIG:-$HOME/.config/dataforge/prod.env}
if [[ ! -f $config ]]; then
    echo "run-job: no $config: this clone is not the prod machine (docs/commands.md, 'Updating prod')" >&2
    exit 2
fi
# shellcheck source=/dev/null
source "$config"
: "${PROD_HOME:?set PROD_HOME in $config}"
# shellcheck source=closed-window.sh
source "$(dirname "${BASH_SOURCE[0]}")/closed-window.sh"

if closed_window "${RUN_JOB_NOW:-now}"; then
    echo "run-job: refused, nothing run: a closed window ($CLOSED_WINDOW_SAYS), when prod's triggers run" >&2
    exit 5
fi
# deploy.sh holds this lock from its start to its end; a deploy that starts after this check is
# refused by deploy.sh itself while the job runs.
exec 9>"$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --path-format=absolute --git-common-dir)/df-deploy.lock"
if ! flock -n 9; then
    echo "run-job: refused, nothing run: a deploy is running; run this again when it ends" >&2
    exit 4
fi
exec 9>&-

echo "run-job: $1 $2 on prod"
# The values go in the environment (WSLENV; /p turns the WSL path into a Windows one), never into
# the command's text. UTF-8 both ways, or the accents of the output come out broken.
export DATAFORGE_HOME=$PROD_HOME RUN_JOB_WORKSPACE=$1 RUN_JOB_JOB=$2 PYTHONIOENCODING=utf-8
export WSLENV="DATAFORGE_HOME/p:RUN_JOB_WORKSPACE:RUN_JOB_JOB:PYTHONIOENCODING${WSLENV:+:$WSLENV}"
rc=0
powershell.exe -NoProfile -NonInteractive -Command '
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$exe = Join-Path $env:DATAFORGE_HOME ".venv-prod\Scripts\dataforge.exe"
if (-not (Test-Path -LiteralPath $exe)) { [Console]::Error.WriteLine("run-job: no $exe, nothing run"); exit 2 }
& $exe run $env:RUN_JOB_WORKSPACE $env:RUN_JOB_JOB --if-busy refuse
exit $LASTEXITCODE
' | tr -d '\r' || rc=${PIPESTATUS[0]}
case $rc in
    0) status=success ;;
    1) status=failed ;;
    3) status="refused (another run holds the workspace)" ;;
    *) status="did not run (exit $rc)" ;;
esac
echo "run-job: $1 $2: $status"
exit "$rc"
