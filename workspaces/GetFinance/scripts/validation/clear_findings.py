# clear_findings.py — task `clear_findings` of finance_daily (DataForge df-k98z). Flat, top-to-bottom.
# Empties the `validation` connection before any check of the run writes there, so data_warnings
# reads only this run's findings: a check that did not run leaves no old file to be reported again.
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

print(f"clear_findings: {clear_findings()} findings file(s) of an earlier run removed")
