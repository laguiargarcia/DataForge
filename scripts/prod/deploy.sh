#!/usr/bin/env bash
# Deploy the main checkout's HEAD to prod (df-n8ac.11). The post-merge hook runs it after
# `git pull --ff-only` in the main checkout (.pre-commit-config.yaml), so prod follows main; run it
# by hand to retry a deploy that prod refused. Main is what its PRs' CI tested (the ruleset requires
# a PR to be up to date), so the deploy does not wait for main's own CI.
#
#   scripts/prod/deploy.sh
#
# Steps: refuse inside the closed windows (below); the ninho screens of HEAD built (git archive, then
# npm ci and npm run build in ninho/telas), then its wheels (uv build),
# uv.lock's runtime versions as pip constraints (uv export); `update-prod.ps1 -Check` of that same
# commit refuses while a job runs; scripts/prod/ninho-task.ps1 -Stop stops the ninho server through
# its task (df-8x0m.23.67); update-prod.ps1 moves the venv to the release's Python when it changed,
# installs, runs `pip check` and `dataforge --help`, and records the release;
# scripts/prod/mirror_workspace.py copies the finance workspace of that same commit over prod's,
# leaving prod's own files (data/, .env, triggers/, local settings) alone (df-bsb2.2.6.2); last,
# ninho-task.ps1 -Start starts the server again and -Smoke checks it answers (/ 200, /api/eu and one
# route of each module 401). Without the task (not registered yet, disabled, or another venv's) the
# server is neither stopped, started nor checked. A deploy killed (HUP, TERM, INT) while the server
# is stopped starts it again on its way out and says so; a SIGKILL cannot be caught. Its output is
# also in $PROD_TMP/df-deploy.log, and a reader that died (a closed session) does not stop it.
# After a deploy that went through, the C4 diagrams of that commit are built (modelo.py html, LikeC4
# by npx) and copied to $PROD_HOME/arquitetura.html, the page to open on Windows (df-oa3j); a failed
# build only warns, since prod is already deployed.
#
# One deploy at a time: a second one, while another holds the lock (the git dir's df-deploy.lock),
# exits 3 and changes nothing. $PROD_TMP/df-deploy.state says "running <sha> <time>" from the start
# and "finished <sha> <exit>" at the end, so a deploy that never reached its end (its shell was
# killed mid-run, or a step before update-prod failed) is reported by the next one (df-4j83).
# update-prod exit 3 means prod was busy and nothing changed: run this again later.
# Exit 8 means update-prod -Check itself failed (any code but 0, 3, 5): nothing changed either, run
# this again later.
# Exit 4 means the move to a new Python failed and update-prod put the old venv back as it was.
# Exit 5 means refused, nothing changed: inside a closed window (05:30 to 06:30 every day, the
# finance_daily trigger at 06:00; Sunday 09:30 to 10:30, the backup trigger at 10:00; Brasilia
# time) or while a job_runs row is 'running' or 'pending'. Run this again when it is over.
# Exit 6 means the smoke test failed and prod went back to the previous release.
# Exit 9 means npm run build of the ninho screens failed (in a copy of ninho/ on the Linux disk, before
# the wheel): nothing changed, and it is not tried again by itself, since the same commit fails the
# same way (a type error). A failed npm ci (network, registry) or a missing node or npm leaves the
# state "running" and exits 1, like a failed uv build: the retry task tries again.
# Exit 7 means the ninho server did not stop in time: nothing was installed and it was started
# again, but the stop was tried, so this is not a "run it again" refusal (df-8x0m.23.58: the retry task
# would take the server down on every run).
# Any other failure, a failed mirror included (it first puts the workspace back), rolls back to the
# previous release. A rollback after the mirror went through (a failed smoke test) also puts the
# workspace back (mirror_workspace.py --undo). After every rollback the server is started and
# checked again, and the output says only what was checked.
# In cases 3, 4 and 5 a server this deploy stopped is started again. A ninho-task -Stop that fails
# for another reason exits with its own code: nothing changed, but retrying will not help.
#
# Paths come from ~/.config/dataforge/prod.env (DATAFORGE_PROD_CONFIG overrides), never from the
# repository: PROD_HOME, the Windows prod folder as WSL sees it, and PROD_TMP, a work folder on C:
# outside it. Without that file the hook does nothing (a clone that is not the prod machine).
set -euo pipefail

# post-merge also fires in a worktree (main merged into a branch): only the main checkout on main deploys.
[[ "$(git rev-parse --absolute-git-dir)" == "$(git rev-parse --path-format=absolute --git-common-dir)" ]] || exit 0
[[ "$(git symbolic-ref --quiet --short HEAD || true)" == main ]] || exit 0

config=${DATAFORGE_PROD_CONFIG:-$HOME/.config/dataforge/prod.env}
if [[ ! -f $config ]]; then
    echo "deploy: no $config, nothing deployed (docs/commands.md, 'Deploying to prod')"
    exit 0
fi
# shellcheck source=/dev/null
source "$config"
: "${PROD_HOME:?set PROD_HOME in $config}" "${PROD_TMP:?set PROD_TMP in $config}"
uv=${UV:-uv}
npm=${NPM:-npm}
top=$(git rev-parse --show-toplevel)
sha=$(git -C "$top" rev-parse HEAD)
work="$PROD_TMP/df-deploy-${sha:0:12}"

state="$PROD_TMP/df-deploy.state"
exec 9>"$(git rev-parse --path-format=absolute --git-common-dir)/df-deploy.lock"
if ! flock -n 9; then
    echo "deploy: another deploy is running; nothing changed, run scripts/prod/deploy.sh again when it ends" >&2
    exit 3
fi
mkdir -p "$PROD_TMP"
# The output goes through two tee processes that outlive whoever reads it (df-8x0m.23.67): when the
# session that ran `git pull` closes, its pipe or terminal dies and a write would kill this script
# (SIGPIPE, or set -e on EIO), maybe with the ninho server stopped. tee ignores HUP, INT and TERM,
# goes on after a failed write, and copies everything to $PROD_TMP/df-deploy.log (this deploy's
# output, kept until the next one starts). It ends when this script and its children close it.
log="$PROD_TMP/df-deploy.log"
: > "$log"
exec > >(trap '' HUP INT TERM; exec 9>&- tee -a --output-error=warn "$log") \
    2> >(trap '' HUP INT TERM; exec 9>&- tee -a --output-error=warn "$log" >&2)
if [[ -f $state ]] && read -r what prev when _ < "$state" && [[ $what == running ]]; then
    echo "deploy: the deploy of ${prev:0:12} started at $when did not reach its end (killed, or a step before update-prod failed); this one starts over" >&2
fi
echo "running $sha $(date -Iseconds)" > "$state"
# Since when prod does not follow main: the time of the first deploy tried after the last one that
# went through. scripts/prod/deploy_status.py tells a session when that is long ago (df-yxaly).
pending="$PROD_TMP/df-deploy.pending"
[[ -f $pending ]] || date +%s > "$pending"
# $PROD_HOME/deploy.json, what the ninho admin panel says of the deploys (df-fghwr): rewritten at the start
# and at the end. Failing to write it only warns: the deploy itself goes on.
record() {
    python3 "$top/scripts/prod/deploy_status.py" record "$PROD_HOME/deploy.json" "$sha" "$1" "$pending" ||
        echo "deploy: $PROD_HOME/deploy.json was not written; the ninho panel shows the deploy before" >&2
}
record running
finished() {
    echo "finished $sha $1" > "$state"
    [[ $1 != 0 ]] || rm -f "$pending"
    record "$1"
}

# DEPLOY_NOW (any `date -d` time) stands for the clock in the tests.
read -r weekday hhmm < <(TZ=America/Sao_Paulo date -d "${DEPLOY_NOW:-now}" '+%u %H%M')
hhmm=$((10#$hhmm))
if (( (hhmm >= 530 && hhmm < 630) || (weekday == 7 && hhmm >= 930 && hhmm < 1030) )); then
    finished 5
    echo "deploy: refused, nothing changed: a closed window (05:30-06:30, Sunday 09:30-10:30, Brasilia time); run scripts/prod/deploy.sh again after it" >&2
    exit 5
fi

rm -rf "$work"
mkdir -p "$work/src"
git -C "$top" archive "$sha" | tar -x -C "$work/src"
# The finance workspace in the commit and in prod, as scripts/finance_workspace.py of the commit says.
ws_src="$work/src/$(python3 "$work/src/scripts/finance_workspace.py")"
ws_prod=$(python3 "$work/src/scripts/finance_workspace.py" --in-home "$PROD_HOME")
# The ninho screens of the commit are built here, so the ninho wheel carries them and not the versioned
# dist (df-n8ac.56.1). The build runs in a folder on the Linux disk, not under $PROD_TMP (a Windows
# drive: a node_modules there is slow and would stay in the work folders); ninho/ goes whole because
# the screens import ../../identidade. Only dist comes back into the exported tree. Nothing has
# changed in prod yet.
buildtmp=$(mktemp -d)
trap 'rm -rf "$buildtmp"' EXIT
cp -a "$work/src/ninho" "$buildtmp/ninho"
echo "deploy: building the ninho screens with node $(command -v node || echo missing) $(node --version 2>&1 || true), npm $(command -v "$npm" || echo missing) $("$npm" --version 2>&1 || true)"
# --ignore-scripts: this runs by itself after every green merge and no install script is needed (the
# only package of the lock with one is fsevents, macOS only).
# A failed install of the dependencies (a registry or the network down) is like a failed wheel build:
# the state stays "running" and the retry task tries again. A failed build of the screens (a type
# error) is final: exit 9.
if ! (cd "$buildtmp/ninho/telas" && "$npm" ci --ignore-scripts); then
    echo "deploy: ${sha:0:12} the install of the ninho screens' dependencies (npm ci in ninho/telas) failed; nothing changed, it will be tried again" >&2
    exit 1
fi
if ! (cd "$buildtmp/ninho/telas" && "$npm" run build); then
    finished 9
    echo "deploy: ${sha:0:12} FAILED building the ninho screens (npm run build in ninho/telas); nothing changed, fix the build and run scripts/prod/deploy.sh again" >&2
    exit 9
fi
rm -rf "$work/src/ninho/telas/dist"
cp -a "$buildtmp/ninho/telas/dist" "$work/src/ninho/telas/dist"
rm -rf "$buildtmp"
# Two wheels, the engine's and the product's (df-8x0m.23.14.8), and the pins of both; --no-emit-workspace:
# the members are the wheels, and pip refuses "-e ./ninho" in a constraint.
"$uv" build --quiet --all-packages --wheel --out-dir "$work" "$work/src"
"$uv" export --quiet --frozen --project "$work/src" --all-packages --no-default-groups --no-emit-workspace --no-hashes \
    --output-file "$work/constraints.txt"
# Every wheel of the build goes in one release (df-8x0m.23.14.8.1): -File hands update-prod.ps1 a
# comma-joined list as one string, which it splits.
wheels=("$work"/*.whl)

win() { wslpath -w "$1"; }
given=()
for wheel in "${wheels[@]}"; do given+=("$(win "$wheel")"); done
update_prod() {
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(win "$work/src/scripts/prod/update-prod.ps1")" \
        -VenvPath "$(win "$PROD_HOME/.venv-prod")" -DataForgeHome "$(win "$PROD_HOME")" "$@"
}
ninho() {
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(win "$work/src/scripts/prod/ninho-task.ps1")" "$@"
}
args=(-Wheel "$(IFS=,; echo "${given[*]}")" -Constraints "$(win "$work/constraints.txt")"
      -Python "$(tr -d '[:space:]' < "$work/src/.python-version")")

# The ninho server: task=1 while its task exists, up=1 while this deploy has not stopped it,
# stopping=1 during ninho-task -Stop (whose answer a signal may cut off).
task=1 up=1 stopping=0
say() { echo "$*" >&2 || true; }   # a write that cannot end the script (set -e)
# A deploy killed while the server is stopped starts it before it goes, and only then writes: the
# output may be dead (df-8x0m.23.67). The state file stays "running", so the next deploy reports it.
on_signal() {
    trap '' PIPE HUP INT TERM
    local started=""
    if [[ $task == 1 && $up == 0 ]]; then
        ninho -Start -VenvPath "$(win "$PROD_HOME/.venv-prod")" >/dev/null 2>&1 && started=1 || started=0
    fi
    case $started in
        1) if [[ $stopping == 1 ]]; then
               say "deploy: killed by SIG$1 during ninho-task -Stop; asked the task to start (nothing happens if it was not this venv's); run scripts/prod/deploy.sh again"
           else
               say "deploy: killed by SIG$1 with the ninho server stopped; started it again (prod may be half deployed: run scripts/prod/deploy.sh again)"
           fi ;;
        0) say "deploy: killed by SIG$1 with the ninho server stopped; it did not start, prod needs a look" ;;
        *) say "deploy: killed by SIG$1" ;;
    esac
    exit "$2"
}
trap 'on_signal HUP 129' HUP
trap 'on_signal INT 130' INT
trap 'on_signal TERM 143' TERM
trap 'on_signal PIPE 141' PIPE
stop_server() {
    [[ $task == 1 && $up == 1 ]] || return 0
    local stop=0
    up=0 stopping=1   # from here a signal starts it again: Stop-ScheduledTask may already have run
    ninho -Stop -VenvPath "$(win "$PROD_HOME/.venv-prod")" || stop=$?
    stopping=0
    case $stop in
        0) ;;
        2) task=0 ;;
        *) return "$stop" ;;
    esac
}
why=""   # what start_server found wrong: "did not start" or "does not answer"
start_server() {   # starts it and runs the smoke test; fails when either fails
    [[ $task == 1 ]] || return 0
    if [[ $up == 0 ]]; then
        local rc=0
        ninho -Start -VenvPath "$(win "$PROD_HOME/.venv-prod")" || rc=$?
        if [[ $rc != 0 ]]; then
            why="did not start (ninho-task -Start exit $rc)"
            return "$rc"
        fi
        up=1
    fi
    why="does not answer"
    ninho -Smoke
}
mirrored=0   # 1 once the mirror went through: a rollback then puts the workspace back too
roll_back() {   # says only what it checked
    local back=1
    stop_server || echo "deploy: the ninho server did not stop for the rollback" >&2
    if [[ $mirrored == 1 ]]; then
        python3 "$work/src/scripts/prod/mirror_workspace.py" --undo "$ws_prod" \
            "$work/workspace-backup" || { back=0; echo "deploy: the workspace did not go back; prod needs a look" >&2; }
    fi
    update_prod -Rollback || { back=0; echo "deploy: the rollback failed too; prod needs a look" >&2; }
    if [[ $task == 0 ]]; then
        [[ $back == 0 ]] || echo "deploy: the release before is back (no ninho task: the server was not checked)" >&2
    elif start_server; then
        if [[ $back == 1 ]]; then
            echo "deploy: the release before is back and the ninho server answers" >&2
        else
            echo "deploy: the ninho server answers, but the rollback did not go through; prod needs a look" >&2
        fi
    else
        echo "deploy: after the rollback the ninho server $why; prod needs a look" >&2
    fi
}

# After a deploy that went through: of the work folders $PROD_TMP/df-deploy-<sha>, one per deploy,
# keep this one and those the release in use and the one -Rollback returns to still cite
# (current.json and previous.json name the constraints.txt of their folder); remove the rest (df-o8hd).
prune_work() {
    local releases="$PROD_HOME/.venv-prod/dataforge-releases" keep dir name
    keep=$(cat "$releases/current.json" "$releases/previous.json" 2>/dev/null | grep -ao 'df-deploy-[0-9a-f]\{12\}' || true)
    for dir in "$PROD_TMP"/df-deploy-*/; do
        [[ -d $dir ]] || continue
        name=$(basename "$dir")
        [[ $name != "df-deploy-${sha:0:12}" ]] || continue
        ! grep -qxF "$name" <<<"$keep" || continue
        rm -rf "$dir"
    done
}

echo "deploy: ${sha:0:12} -> $PROD_HOME"
rc=0
update_prod -Check || rc=$?
case $rc in
    0) stop_server || rc=$?
       if [[ $rc != 0 ]]; then
           # The task may be stopped or not: start it (a no-op on a running one) and check it.
           start_server || echo "deploy: the ninho server $why; prod needs a look" >&2
           if [[ $rc == 3 ]]; then   # ninho-task -Stop: still up after its timeout
               rc=7
               echo "deploy: the ninho server did not stop in time; nothing was installed, prod needs a look" >&2
           else
               echo "deploy: ninho-task -Stop failed with exit $rc (a PowerShell error, such as access denied to the task); nothing changed, prod needs a look" >&2
           fi
           finished "$rc"
           exit "$rc"
       fi ;;
    3|5) ;;   # refused before anything was stopped: said below
    *) # The check itself broke (a PowerShell or interop hiccup): it changes nothing, so the retry task
       # tries again, under a code of its own: nobody has to close anything (df-yxaly).
       echo "deploy: update-prod -Check failed (exit $rc); nothing changed, run scripts/prod/deploy.sh again later" >&2
       finished 8
       exit 8 ;;
esac
if [[ $rc == 0 ]]; then
    update_prod "${args[@]}" || rc=$?
fi
if [[ $rc == 0 ]]; then
    python3 "$work/src/scripts/prod/mirror_workspace.py" "$ws_src" "$ws_prod" "$work/workspace-backup" || rc=$?
    [[ $rc != 0 ]] || mirrored=1
fi
if [[ $rc == 0 ]] && ! start_server; then
    rc=6
fi
case $rc in
    0) finished 0
       echo "deploy: ${sha:0:12} OK"
       prune_work || echo "deploy: the old work folders in $PROD_TMP were not all removed" >&2
       if python3 "$work/src/scripts/arquitetura/modelo.py" html; then
           cp -f "$work/src/arquitetura/dist/index.html" "$PROD_HOME/arquitetura.html"
       else
           echo "deploy: the C4 diagrams did not build; $PROD_HOME/arquitetura.html is the previous one" >&2
       fi ;;
    3|4|5)
       [[ $up == 1 ]] || start_server || echo "deploy: the ninho server $why; prod needs a look" >&2
       finished "$rc"
       case $rc in
           3) echo "deploy: prod is busy, nothing changed; run scripts/prod/deploy.sh again later" >&2 ;;
           4) echo "deploy: ${sha:0:12} FAILED moving prod to the release's Python; prod is as it was" >&2 ;;
           5) echo "deploy: refused, nothing changed: a job runs; run scripts/prod/deploy.sh again when it ends" >&2 ;;
       esac
       exit "$rc" ;;
    6) echo "deploy: ${sha:0:12} FAILED the smoke test; rolling back to the previous release" >&2
       roll_back
       finished 6
       exit 6 ;;
    *) echo "deploy: ${sha:0:12} FAILED (exit $rc); rolling back to the previous release" >&2
       roll_back
       finished "$rc"
       exit "$rc" ;;
esac
