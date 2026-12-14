# shellcheck shell=bash
# The hours when nothing else touches prod (df-vqiis): its triggers run then. Sourced by deploy.sh and
# run-job.sh, the one place the hours are written.
#
#   closed_window <time>   true when <time> (any `date -d` time, "now" for the clock) falls in
#                          05:30-06:30 (the daily trigger) or Sunday 09:30-10:30 (the backup), Brasilia time
CLOSED_WINDOW_SAYS="05:30-06:30, Sunday 09:30-10:30, Brasilia time"

closed_window() {
    local weekday hhmm
    read -r weekday hhmm < <(TZ=America/Sao_Paulo date -d "$1" '+%u %H%M')
    hhmm=$((10#$hhmm))
    (( (hhmm >= 530 && hhmm < 630) || (weekday == 7 && hhmm >= 930 && hhmm < 1030) ))
}
