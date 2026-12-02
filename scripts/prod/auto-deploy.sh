#!/usr/bin/env bash
# Deploy main to prod when origin/main moves, with nobody running `git pull` (df-8x0m.23.58).
#
#   scripts/prod/auto-deploy.sh
#
# The systemd user timer dataforge-auto-deploy.timer runs it every few minutes in the main checkout
# (scripts/prod/systemd/; how to install: docs/commands.md, "The automatic deploy"). Each run:
#
# 1. `git fetch origin main`; when the main checkout is behind, `git pull --ff-only`, whose
#    post-merge hook runs scripts/prod/deploy.sh (the deploy itself: closed windows, a job running,
#    the ninho server's stop and start, the smoke test and the rollback are all its own).
# 2. Reads $PROD_TMP/df-deploy.state, which deploy.sh writes, for the commit now checked out:
#    - `finished <HEAD> 0`: prod is on HEAD, nothing to do.
#    - `finished <HEAD> 3`, `5` or `8` (prod was busy, a closed window, a job running, the check
#      itself broke: nothing changed),
#      a `running` left by a deploy that was killed, or another commit (the hook did not run):
#      runs scripts/prod/deploy.sh, so a refused deploy is tried again on every run until it goes.
#    - `finished <HEAD> <anything else>`: that deploy failed (prod went back to the release
#      before) or could not stop the ninho server (exit 7). It is NOT tried again (each try would take the ninho server down for a minute):
#      exit 1 on every run, so `systemctl --user status dataforge-auto-deploy` shows it failed,
#      until a new commit reaches main or someone runs scripts/prod/deploy.sh by hand.
#
# It never forces anything: a main checkout that is not on main, or that cannot fast-forward (local
# commits, edited files in the way), makes `git pull --ff-only` fail and this script with it.
# Exit codes: 0 prod is on HEAD or nothing to do here; 1 the last deploy of HEAD failed; otherwise
# the code of the pull or of deploy.sh (3, 5 and 8: nothing changed, the next run tries again).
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

# No network yet (WSL or Windows just woke up): this run goes on with the origin/main it has.
git fetch --quiet origin main || echo "auto-deploy: git fetch failed; not pulling in this run" >&2
behind=$(git rev-list --count HEAD..origin/main)
pulled=0
if (( behind > 0 )); then
    echo "auto-deploy: origin/main is $behind commit(s) ahead; pulling (the post-merge hook deploys)"
    git pull --ff-only origin main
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
