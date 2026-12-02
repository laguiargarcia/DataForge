#!/usr/bin/env bash
# Deploy main to prod when a commit of origin/main has a green CI, with nobody running `git pull`
# (df-8x0m.23.58, df-8glmv).
#
#   scripts/prod/auto-deploy.sh            the retry task: asks GitHub which commit is green
#   scripts/prod/auto-deploy.sh <commit>   the deploy workflow: this commit's CI just passed
#
# Two things run it in the main checkout, both from Windows through wsl.exe, which turns WSL on
# when it is off (docs/commands.md, "The automatic deploy"): the workflow
# .github/workflows/deploy.yml, on the self-hosted runner of this machine, as soon as the `ci` run
# of a push to main ends green; and the task \dataforge\deploy-retry every 5 minutes
# (scripts/prod/register-deploy-tasks.ps1), which tries a refused deploy again and deploys what the
# runner missed. Each run:
#
# 1. `git fetch origin main`, then picks the commit to bring the checkout to: the one given, or the
#    newest commit of origin/main (first parents) ahead of HEAD whose `ci` run of the push ended in
#    success (`gh api`). A commit whose CI is red, still running or unknown (GitHub does not answer)
#    is never deployed: main waits for a green one. Then `git merge --ff-only <commit>`, whose
#    post-merge hook runs scripts/prod/deploy.sh (the deploy itself: closed windows, a job running,
#    the ninho server's stop and start, the smoke test and the rollback are all its own).
# 2. Reads $PROD_TMP/df-deploy.state, which deploy.sh writes, for the commit now checked out:
#    - `finished <HEAD> 0`: prod is on HEAD, nothing to do.
#    - `finished <HEAD> 3`, `5` or `8` (prod was busy, a closed window, a job running, the check
#      itself broke: nothing changed), a `running` left by a deploy that was killed, or another
#      commit (the hook did not run): runs scripts/prod/deploy.sh, so a refused deploy is tried
#      again on every run until it goes. HEAD's CI was green when it was merged here.
#    - `finished <HEAD> <anything else>`: that deploy failed (prod went back to the release
#      before), could not stop the ninho server (exit 7) or did not build the ninho screens (exit 9).
#      It is NOT tried again (each try would take the ninho server down for a minute, or, for 9,
#      fail the same way again): exit 1 on every run, until a new green commit
#      reaches main or someone runs scripts/prod/deploy.sh by hand.
#
# It never forces anything: a main checkout that is not on main, or that cannot fast-forward (local
# commits, edited files in the way), makes the merge fail and this script with it.
# Exit codes: 0 prod is on HEAD or nothing to do here; 1 the last deploy of HEAD failed; otherwise
# the code of the merge or of deploy.sh (3, 5 and 8: nothing changed, the next run tries again).
# Without ~/.config/dataforge/prod.env (a clone that is not the prod machine) it does nothing.
set -euo pipefail

top=$(git rev-parse --show-toplevel)
cd "$top"
if [[ "$(git rev-parse --absolute-git-dir)" != "$(git rev-parse --path-format=absolute --git-common-dir)" ]]; then
    echo "auto-deploy: $top is a worktree, not the main checkout; nothing done"
    exit 0
fi
config=${DATAFORGE_PROD_CONFIG:-$HOME/.config/dataforge/prod.env}
if [[ ! -f $config ]]; then
    echo "auto-deploy: no $config, nothing done (docs/commands.md, 'Updating prod')"
    exit 0
fi
# shellcheck source=/dev/null
source "$config"
: "${PROD_HOME:?set PROD_HOME in $config}" "${PROD_TMP:?set PROD_TMP in $config}"
state="$PROD_TMP/df-deploy.state"

branch=$(git symbolic-ref --quiet --short HEAD || true)
if [[ $branch != main ]]; then
    echo "auto-deploy: the main checkout is on '${branch:-a detached HEAD}', not on main; nothing deployed" >&2
    exit 1
fi

# One run at a time, from here to the end of its deploy: the workflow and the retry task may start
# together (at the logon), and two merges in one checkout fail each other. The one that waits is
# not needed: the next run of the task deploys whatever this one leaves.
mkdir -p "$PROD_TMP"
exec 8>"$PROD_TMP/df-auto-deploy.lock"
if ! flock --nonblock 8; then
    echo "auto-deploy: another run is at work in this checkout; nothing done"
    exit 0
fi

# No network yet (WSL or Windows just woke up): this run goes on with the origin/main it has.
git fetch --quiet origin main || echo "auto-deploy: git fetch failed; this run goes on with the origin/main it has" >&2

ci_green() {   # the `ci` run of the push of commit $1 ended in success (asks GitHub; no answer = no)
    # Only gh's own output counts: a warning it writes beside an empty answer is not a green run.
    local runs said
    said=$(mktemp)
    if ! runs=$(gh api "repos/{owner}/{repo}/actions/runs?head_sha=$1&event=push" \
            -q '.workflow_runs[] | select(.name == "ci" and .conclusion == "success") | .id' 2>"$said"); then
        echo "auto-deploy: GitHub did not say whether the CI of ${1:0:12} is green ($(head -n 1 "$said")); taken as not green" >&2
        rm -f "$said"
        return 1
    fi
    rm -f "$said"
    [[ -n $runs ]]
}

target=""
if [[ -n ${1:-} ]]; then
    given=$(git rev-parse --verify --quiet "$1^{commit}" || true)
    # Main's own commits only (first parents): a pull request's commit is an ancestor too, and no
    # push CI tested its tree.
    if [[ -z $given || $(git rev-list --first-parent origin/main | grep -cxF "$given") != 1 ]]; then
        echo "auto-deploy: $1 is not a commit of origin/main; nothing deployed" >&2
        exit 1
    fi
    git merge-base --is-ancestor "$given" HEAD || target=$given   # already here: nothing to bring
else
    for candidate in $(git rev-list --first-parent HEAD..origin/main); do   # newest first
        if ci_green "$candidate"; then
            target=$candidate
            break
        fi
    done
    behind=$(git rev-list --count HEAD..origin/main)
    if [[ -z $target ]] && (( behind > 0 )); then
        echo "auto-deploy: origin/main is $behind commit(s) ahead and none has a green CI yet; waiting"
    fi
fi
pulled=0
if [[ -n $target ]]; then
    echo "auto-deploy: the CI of ${target:0:12} is green; bringing the main checkout to it (the hook deploys)"
    git merge --ff-only "$target"
    pulled=1
fi

sha=$(git rev-parse HEAD)
what="" which="" code=""
[[ ! -f $state ]] || read -r what which code _ < "$state" || true
if [[ $what == finished && $which == "$sha" ]]; then
    case $code in
        0) echo "auto-deploy: prod is on ${sha:0:12}"
           exit 0 ;;
        3|5|8) if [[ $pulled == 1 ]]; then   # the hook's deploy, a moment ago: the next run tries again
                 echo "auto-deploy: the deploy of ${sha:0:12} was refused (exit $code); the next run tries again"
                 exit "$code"
             fi
             echo "auto-deploy: the deploy of ${sha:0:12} was refused (exit $code); trying again" ;;
        *) echo "auto-deploy: the deploy of ${sha:0:12} FAILED (exit $code) and is not tried again; see $PROD_TMP/df-deploy.log, then run scripts/prod/deploy.sh by hand or merge a fix" >&2
           exit 1 ;;
    esac
else
    echo "auto-deploy: prod is not on ${sha:0:12} (state: ${what:-none} ${which:0:12}); deploying"
fi
exec scripts/prod/deploy.sh
