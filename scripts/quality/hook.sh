#!/usr/bin/env bash
# Claude Code hooks for the quality gate (docs/quality-gate.md).
#   post: after Edit/Write of a .py file, run the fast gate on it, without the rules an unfinished edit
#         breaks (F401, F821, F841: the stop judges them), and remember it for this session;
#         when the gate passes with a warning, hand the warning back as context, once per turn.
#   stop: when Claude ends a turn, run the full gate judging only the files this session edited,
#         so another session's work in progress never blocks this one; when it passes, hand back
#         once the doc lines that cite the code those files changed (not those post already handed back).
#   pr:   after a Bash call that ran `gh pr create` or scripts/dev/pr_open.py, hand Claude the docs whose code: covers a file the
#         branch changed and that the branch left as they were, to judge and say in the PR (df-quc8b).
# Exit 2 feeds the gate's output back to Claude, which then fixes the findings.
#
# Each file is judged by the gate of the checkout it lives in (the clone or one of its worktrees):
# a gate only sees the files of its own checkout, so the clone's gate answers "ok" for anything
# under .worktrees/ without looking at it (df-5wsy).
set -u
# Claude Code hands the hook its JSON on stdin; from a terminal, `cat` would wait for it forever.
if [[ -t 0 ]]; then
  echo "hook.sh is a Claude Code hook and reads its JSON on stdin. To run the gate by hand:" \
    ".venv/bin/python scripts/quality/gate.py check [--full] <files>" >&2
  exit 1
fi
root="${CLAUDE_PROJECT_DIR:-$(pwd)}"
input=$(cat)
session=$(printf '%s' "$input" | jq -r '.session_id // "default"')
edited="$root/.claude/.quality-edited-$session"
# The warnings of a passing gate already handed back this turn, so an edit does not repeat them.
shown="$edited.shown"

# The checkout that holds a file, when it carries a gate; otherwise the project dir (a file outside
# git, or inside a private workspace that is its own repository, belongs to the clone's gate).
checkout_of() {
  local top
  top=$(git -C "$(dirname "$1")" rev-parse --show-toplevel 2>/dev/null) || top=""
  if [[ -n "$top" && -f "$top/scripts/quality/gate.py" ]]; then
    printf '%s\n' "$top"
  else
    printf '%s\n' "$root"
  fi
}

# run_gate <checkout> <gate args...>: that checkout's gate, with its venv (the clone's when it has none),
# its output on stdout.
run_gate() {
  local top=$1 py
  shift
  py="$top/.venv/bin/python"
  [[ -x "$py" ]] || py="$root/.venv/bin/python"
  "$py" "$top/scripts/quality/gate.py" check "$@" 2>&1
}

# warnings: the lines of a passing gate's output (stdin) that say something: not blank, not the final
# `quality gate: ok` line, not the sketch count, not the docs to review (`hook.sh pr` hands those), and
# not a lowered baseline (`baseline lowered:` and its `  <file>  <code>: a -> b` rows: nothing to fix).
warnings() {
  grep -vE '^[[:space:]]*$|^quality gate: ok|^docs: [0-9]+ of [0-9]+ in sketch|^review: |^baseline lowered:|^  [^ ].*: [0-9]+ -> [0-9]+$' || true
}

# citations <checkout> <files...>: the doc sentences that cite a symbol these files changed, from that
# checkout's own check (nothing when it has none, or an older one); it never fails (df-k0gc3).
citations() {
  local top=$1 py
  shift
  [[ -f "$top/scripts/quality/docs_parados.py" ]] || return 0
  py="$top/.venv/bin/python"
  [[ -x "$py" ]] || py="$root/.venv/bin/python"
  "$py" "$top/scripts/quality/docs_parados.py" "$@" 2>/dev/null || true
}

# pr_checkout: the checkout the `gh pr create` ran in: the folder of a leading `cd DIR &&` (quotes
# dropped), else, or when that folder is no checkout, the call's cwd.
pr_checkout() {
  local cwd dir
  cwd=$(printf '%s' "$input" | jq -r '.cwd // empty')
  cwd=${cwd:-$root}
  dir=$(printf '%s' "$input" | jq -r '.tool_input.command // ""' | sed -nE 's/^[[:space:]]*cd[[:space:]]+([^;&|]+[^[:space:];&|])[[:space:]]*&&.*/\1/p' | head -1)
  dir=${dir#[\"\']}
  dir=${dir%[\"\']}
  dir="${dir/#\~/$HOME}"
  [[ -n "$dir" && "$dir" != /* ]] && dir="$cwd/$dir"
  [[ -n "$dir" ]] && git -C "$dir" rev-parse --show-toplevel 2>/dev/null && return
  git -C "$cwd" rev-parse --show-toplevel 2>/dev/null
}

case "${1:-}" in
  pr)
    printf '%s' "$input" | jq -r '.tool_input.command // ""' | grep -qE '(^|[;&|][[:space:]]*)([[:alnum:]_]+=[^[:space:]]*[[:space:]]+)*(gh[[:space:]]+pr[[:space:]]+create\b|((uv[[:space:]]+run[[:space:]]+)?python3?([[:space:]]+-[[:alnum:]]+)*[[:space:]]+)?[^[:space:];&|"'\'']*pr_open\.py([[:space:]]|$))' || exit 0
    top=$(pr_checkout) || exit 0
    [[ -f "$top/scripts/quality/docs_parados.py" ]] || exit 0
    py="$top/.venv/bin/python"
    [[ -x "$py" ]] || py="$root/.venv/bin/python"
    found=$("$py" "$top/scripts/quality/docs_parados.py" --pr 2>/dev/null) || exit 0
    [[ -n "$found" ]] || exit 0
    jq -n --arg c "$found"$'\n'"These docs describe code this PR changed and the PR left them as they were. Judge each one: fix the doc in this PR where the change made it false, else leave it; then say in the PR what you decided for each (gh pr comment)." \
      '{hookSpecificOutput: {hookEventName: "PostToolUse", additionalContext: $c}}'
    ;;
  post)
    file=$(printf '%s' "$input" | jq -r '.tool_input.file_path // .tool_response.filePath // empty')
    case "$file" in *.py) ;; *) exit 0 ;; esac
    grep -qxF "$file" "$edited" 2>/dev/null || printf '%s\n' "$file" >> "$edited"
    # Rules a two-step edit breaks half way wait for the stop (gate.py, MID_EDIT_RULES). By environment, not a
    # flag: the gate is the one of the file's checkout, and an older one would refuse an unknown flag.
    out=$(QUALITY_GATE_MID_EDIT=1 run_gate "$(checkout_of "$file")" "$file") || { printf '%s\n' "$out" >&2; exit 2; }
    # A passing gate's warning reaches the session only as context (exit 0 shows no stderr).
    new=$(printf '%s\n' "$out" | warnings | grep -vxFf <(cat "$shown" 2>/dev/null) || true)
    [[ -n "$new" ]] || exit 0
    printf '%s\n' "$new" >> "$shown"
    jq -n --arg c "Quality gate ok on $file, with warnings (read each; fix what they name, else go on):"$'\n'"$new" \
      '{hookSpecificOutput: {hookEventName: "PostToolUse", additionalContext: $c}}'
    ;;
  stop)
    [[ -s "$edited" ]] || exit 0
    # $noted: the last stop handed back doc citations, not a failure, so this stop still runs the gate
    # (an edit made after reading them must not skip it).
    noted="$edited.noted"
    # Second stop in a row after a failure: Claude already had one chance to fix; let the turn end.
    if [[ ! -e "$noted" && "$(printf '%s' "$input" | jq -r '.stop_hook_active // false')" == "true" ]]; then
      rm -f "$edited" "$shown"
      exit 0
    fi
    mapfile -t files < "$edited"
    declare -A by_checkout=()
    for f in "${files[@]}"; do
      [[ -f "$f" ]] && by_checkout["$(checkout_of "$f")"]+="$f"$'\n'
    done
    failed=0
    for top in "${!by_checkout[@]}"; do
      mapfile -t group < <(printf '%s' "${by_checkout[$top]}")
      run_gate "$top" --full "${group[@]}" >&2 || failed=1
    done
    if [[ "$failed" -ne 0 ]]; then
      rm -f "$noted"
      exit 2
    fi
    # The gate passed. Hand back, once, the doc sentences that cite what this session changed: a
    # warning the gate prints is otherwise never seen (df-k0gc3). The next stop runs the gate again
    # and, if it passes, ends the turn without showing them a second time.
    if [[ -e "$noted" ]]; then
      rm -f "$noted" "$edited" "$shown"
      exit 0
    fi
    notes=""
    for top in "${!by_checkout[@]}"; do
      mapfile -t group < <(printf '%s' "${by_checkout[$top]}")
      found=$(citations "$top" "${group[@]}")
      [[ -n "$found" ]] && notes+="$found"$'\n'
    done
    # A citation the edit already handed back this turn ($shown) is not shown a second time.
    notes=$(printf '%s' "$notes" | grep -vxFf <(cat "$shown" 2>/dev/null) || true)
    if [[ -n "$notes" ]]; then
      : > "$noted"
      printf '%s\n%s\n' "$notes" "Quality gate ok. These doc lines cite code you changed: read each sentence; fix the doc where the change made it false (and file a bead labeled doc-velho), else go on." >&2
      exit 2
    fi
    rm -f "$edited" "$shown"
    ;;
esac
