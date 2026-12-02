# alert_warnings.py — task `alert_warnings` of finance_daily (DataForge df-hsey). Flat, top-to-bottom.
# The file channel of the data warnings: it replaces the pending data notices (the `avisos`
# connection) with the suspicious findings of this run, one line per check and rule, with the count
# and the run day and no value of the data. It runs after `data_warnings` whatever that ended with:
# with findings it is what delivers them, so the run ends `success`; without any it leaves no data
# notice pending. If the file cannot be written this task fails, and so does the run.
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

notices = data_notices(read_findings(), run_day())
path = write_pending_notices(PENDING_DATA, notices)
print(f"alert_warnings: {len(notices)} data notice(s) pending in {path.name}")
