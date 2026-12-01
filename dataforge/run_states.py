"""The states of a run in `job_runs.status`, shared by every reader of it (API, GUI, CLI)."""

# After these a run is over. "refused" is a request that never ran because the workspace was busy
# and the caller asked to be refused (df-8x0m.23.56).
REFUSED = "refused"
RUN_END_STATES = ("success", "failed", REFUSED)
