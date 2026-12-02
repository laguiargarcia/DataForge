# DataForge

A local, Databricks-inspired DAG orchestrator. Includes **GetFinance**: a personal-finance
pipeline whose demo job runs end-to-end on synthetic data, with no bank account and no
credentials — just clone, install, and run.

```
synthetic data ──▶ raw ──▶ cleansed ──▶ curated (Delta tables) ──▶ report tables
                   └────────── dataforge run GetFinance finance_demo ──────────┘
```

---

## Quickstart (zero credentials)

```bash
python -m venv .venv
.venv/bin/pip install -e .           # Windows: .venv\Scripts\pip install -e .
```

> **Project folder:** for now, its full path must have no spaces and no accented characters.
> The pipeline's Delta reads fail on such paths.

> **Required — set `DATAFORGE_HOME` before running:**
>
> ```bash
> export DATAFORGE_HOME="$(pwd)"
> # Windows PowerShell: $env:DATAFORGE_HOME = (Get-Location).Path
> ```
>
> The engine resolves workspaces as `$DATAFORGE_HOME/workspaces/<name>`. Without this
> variable it looks in the OS data directory (`~/.local/share/DataForge`), not the clone,
> and the run fails with `Workspace 'GetFinance' not found`.

Run the full pipeline on synthetic data:

```bash
dataforge run GetFinance finance_demo
```

This produces curated Delta tables under `workspaces/GetFinance/data/` using
synthetic data — no bank, no Pluggy, no secrets. To start over, delete that `data/`.
The workspace's own `README.md` says what the demo runs and how its tests work.

---

## Bring your own bank (optional)

The same workspace has the real daily job, `finance_daily`, which fetches your accounts from a
real bank via [Pluggy](https://pluggy.ai) (Open Finance Brazil):

1. Delete the demo's `workspaces/GetFinance/data/` first: the real fetch refuses a raw layer the
   demo wrote, and the demo's editable tables and curated tables are synthetic too.
2. Copy the example settings and fill in your credentials:
   ```bash
   cp workspaces/GetFinance/.env.example workspaces/GetFinance/.env
   cp workspaces/GetFinance/config/investments.example.yaml workspaces/GetFinance/config/investments.yaml
   # edit workspaces/GetFinance/.env — add CLIENT_ID, CLIENT_SECRET, ITEM_IDS
   ```
3. Run the daily job:
   ```bash
   dataforge run GetFinance finance_daily
   ```

The `.env`, `data/` and your local config are gitignored, so real credentials and real data
never leave the machine. Every file a real run needs is in `workspaces/GetFinance/docs/commands.md`
("Configuration").

---

## Security

No secrets are committed. A pre-commit leak guard (gitleaks + a PII/private-path block,
see `scripts/leakguard.py` and `.pre-commit-config.yaml`) plus a CI leak-scan keep real
data out of the repository.

---

## More

- **CLI reference:** `dataforge --help`
- **Architecture & subsystems:** `docs/architecture.md`, `docs/`

---

MIT License — Copyright (c) 2026 Lucas Aguiar Garcia
