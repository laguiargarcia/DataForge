#!/usr/bin/env bash
# Call Windows from WSL without the traps (df-9d1gl.6).
#
#   scripts/prod/win.sh ps '<PowerShell command>'   # e.g. 'Get-ScheduledTask -TaskPath \ninho\'
#   scripts/prod/win.sh http <port> <route>          # e.g. 8100 /icone-180.png -> 200
#
# ps: runs the command in powershell.exe from C:\ (from a WSL folder the current directory is a
# \\wsl.localhost path, and python of .venv-prod then imports the WSL checkout instead of its own
# install), with stdin closed and a timeout (WIN_TIMEOUT seconds, 60 by default: a Start-Process with
# -RedirectStandardOutput keeps powershell.exe from returning until its child ends). The output goes
# to a file first and is printed after, so a killed command still shows what it printed. With
# ~/.config/dataforge/prod.env, $env:DATAFORGE_HOME is prod's folder as a Windows path. Exit: the
# command's, 124 on the timeout.
# http: prints the HTTP status of http://127.0.0.1:<port><route> as Windows sees it (the curl of WSL
# does not reach Windows' 127.0.0.1 and answers 000). Exit 0 with a status, 1 when nothing answered.
# A route that needs ninho's login: scripts/prod/ninho-com-login.sh.
set -euo pipefail

uso() {
    echo "uso: $0 ps '<comando>' | $0 http <porta> <rota>" >&2
    exit 2
}
[[ $# -ge 1 ]] || uso
cd "${WIN_CWD:-/mnt/c}"   # the tests point it elsewhere: CI has no /mnt/c

case $1 in
    ps)
        [[ $# -eq 2 ]] || uso
        config=${DATAFORGE_PROD_CONFIG:-$HOME/.config/dataforge/prod.env}
        if [[ -f $config ]]; then
            # shellcheck source=/dev/null
            source "$config"
            : "${PROD_HOME:?set PROD_HOME in $config}"
            export DATAFORGE_HOME=$PROD_HOME
            export WSLENV="DATAFORGE_HOME/p${WSLENV:+:$WSLENV}"
        fi
        saida=$(mktemp)
        trap 'rm -f "$saida"' EXIT
        rc=0
        timeout --kill-after=5 "${WIN_TIMEOUT:-60}" powershell.exe -NoProfile -NonInteractive -Command "$2" \
            < /dev/null > "$saida" 2>&1 || rc=$?
        tr -d '\r' < "$saida"
        if [[ $rc -eq 124 || $rc -eq 137 ]]; then
            echo "win.sh: timed out after ${WIN_TIMEOUT:-60}s; what it started may still run: check it with another command" >&2
            rc=124
        fi
        exit "$rc"
        ;;
    http)
        [[ $# -eq 3 && $2 =~ ^[0-9]+$ && $3 == /* ]] || uso
        codigo=$(curl.exe -s -o NUL -w '%{http_code}' "http://127.0.0.1:$2$3" < /dev/null || true)
        echo "$codigo"
        [[ $codigo =~ ^[1-5][0-9][0-9]$ ]]
        ;;
    *) uso ;;
esac
