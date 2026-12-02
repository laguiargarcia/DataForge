# alert_failure.py — task `alert_failure` of finance_daily (DataForge df-ahua.3.2). Flat, top-to-bottom.
# The file channel of the failed run: it replaces the pending run notice (the `avisos` connection)
# with one line naming the tasks of this run that failed and the run day, or with nothing when none
# failed, so the next run that ends well clears it. The engine tells it which tasks failed
# (DATAFORGE_FAILED_TASKS). It runs at the end of every run, after the trip-wire `job_failed`,
# which is what makes the run `failed`: this task only leaves the notice. When nothing failed it
# also records when this good run ended (df-8x0m.23.69), which is how the finance screen knows the
# age of the data when a run never even starts.
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

notices = run_notices(failed_tasks(), run_day())
path = write_pending_notices(PENDING_RUN, notices)
print(f"alert_failure: {len(notices)} run notice(s) pending in {path.name}")
if not notices:
    print(f"alert_failure: good run recorded in {write_last_good_run(datetime.now(timezone.utc)).name}")
