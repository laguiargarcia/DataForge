# GetFinance — the one GetFinance workspace

GetFinance is a DataForge workspace: the daily job (`finance_daily`) collects bank data from Pluggy
and builds the raw, cleansed and curated layers and the report tables behind the ninho finance screens. Since
2026-11-12 (DataForge df-sgyf) there is **one** GetFinance workspace: this repo. There is no
GetFinance-Dev any more (archived in `projects/_archive/GetFinance-Dev-2026-11-12`) and no deploy
between workspaces.

Why: GetFinance is not in real use yet. The Dev/prod split cost a deploy per change and two copies of
the data, and protected nothing that cannot be rebuilt.

## Demo: the whole pipeline on synthetic data, no credentials

`jobs/finance_demo` is `finance_daily` with one task swapped: `fetch` runs
`scripts/synthetic/generate_synthetic_data.py`, which writes six months of fabricated Pluggy
payloads (fixed seed and date, so every run is the same) instead of calling Pluggy. It needs no
`.env`. Its versioned input is `config/edicao/*.csv` (the categories and rules, seeded into
the app database, `../../ninho-dados/ninho.db`, by the task `seed_edicao` when it is empty, and `donos.csv`, which gives both synthetic
accounts to the placeholder owner `provisorio`, the seeded dictionary's, while no account has an owner:
`classify` uses the dictionary of each account's owner); the synthetic holdings get derived
identities and keep their own names (no alias is seeded). From a DataForge venv, with `DATAFORGE_HOME` set to the DataForge
folder that holds this workspace:

```bash
DATAFORGE_HOME=<DataForge folder> dataforge run GetFinance finance_demo
```

It writes `data/` in the workspace's state folder like the daily job (in a checkout,
`ninho-dados/financas/` of the repo, as `workspaces.yaml` registers it; on a home without a registry, this
folder), and the ninho finance screens then show the synthetic data. To start over, delete that `data/`.

The demo and the real data never share a `data/raw/`:

- The synthetic fetch writes only into an empty `data/raw/` or one it wrote itself (it leaves the
  file `data/raw/SYNTHETIC`), and otherwise exits 1 before writing anything. Every demo task that
  writes waits for `fetch`, so on a checkout with real data the demo writes nothing and ends failed.
- The real fetch (`landing/landing2raw.py`) refuses a `data/raw/` that holds `SYNTHETIC`, before any
  Pluggy call. **To go from the demo to real data, delete `data/` and the demo's `../../ninho-dados/ninho.db` first**: the demo's
  edits and curated tables are synthetic too.

`tests/test_finance_demo.py` keeps every other task equal to `finance_daily`'s (the intended
differences are that the demo's `calendar` waits for `fetch` and its `dim_accounts` for `seed_edicao`):
change a task in both job files.

## The finance screens

The screens over the report tables (Resumo, Conferência, Categorias, Transações, Extratos) are the
finance module of ninho, the house app (`ninho/financas` for the server, `ninho/telas` for the screen;
`docs/commands.md`, "ninho"). The PC Finanças app was deleted (DataForge df-8x0m.23.61). Every save goes straight to the edits tables of the house app's database (`docs/architecture-v2/edits.md`, "Where the edits are"; the validations live in
`ninho/financas/regras/edicao.py`, the one module that writes there); the numbers change only after
**Aplicar**, which asks the engine for a `refazer` run (the daily job without the fetch).

The job `coleta` (df-7p0bm.2, no schedule) is the daily job only when the Pluggy has something new: its task
`novidade` compares each item's `lastUpdatedAt` with `data/raw/items` and, with nothing new, ends the run in a
second or two, a success that wrote nothing; with something new it runs `finance_daily` whole. The ninho is to ask for
it when the Finanças screen opens (df-7p0bm.3).

## Where it lives

- **Development** happens in the DataForge repo, where this workspace is `ninho/financas/pipeline`
  (DataForge df-bsb2.2): a change is made in a DataForge worktree like any other. The repo has no real
  `data/`: the real data stays in prod, read through `GETFINANCE_DATA` (see Tests).
- **Prod** is `workspaces/GetFinance` under the Windows DataForge folder, run daily by the Task
  Scheduler. Its real `data/`, `.env`, `triggers/` and `dataforge.db` are in prod's
  `ninho-dados/financas`, the state folder of prod's registry (DataForge df-8x0m.23.14.13.7). Nobody edits code there: DataForge's
  `scripts/prod/deploy.sh`, run after each merge to main, installs the engine and then mirrors this
  workspace of the same commit over prod's (`scripts/prod/mirror_workspace.py`). The mirror writes the
  repo's files and deletes the ones it wrote before and the repo dropped (`.mirrored-files` lists
  them); prod's own files are never touched: `data/`, `.env`, `dataforge.db` and `triggers/`.

## The state folder

The connection paths of `connections/connections.yaml` (the lake, the notices, the app database, the
statements) and the backup's `destino` are relative to the workspace's **state folder**: the folder the
engine passes to every python task in `DATAFORGE_WORKSPACE_STATE` (the `state` of the workspace in the
registry, DataForge df-8x0m.23.14.13.3). Without the variable it is the workspace folder itself, as
before. `connections.yaml`, `config/` and the scripts are code and are always read from the workspace.
The state folder must sit at the same depth as the workspace, so `../../ninho-dados/` and
`../../../_backups/` still name the same folders. The paths below are written from that folder.

## What is precious and what is not

| Data | Rebuildable? | How |
|---|---|---|
| `data/raw/` | **No.** Pluggy only returns a short window of history | Backed up weekly by the `backup` job |
| `../../ninho-dados/extratos/` (the bank statement PDFs, beside the house app's database; outside the workspace) | **No.** The bank's app exports them | Same backup |
| `../../ninho-dados/ninho.db` (the house app's database: people, shopping list, wishes and the finance edits, that is, the categories, rules and corrections you edit; outside the workspace) | **No** | Same backup |
| `data/cleansed/` | Yes | Rebuilt from all of `data/raw/` on every run (`finance_daily`) |
| `data/cleansed/holding_identities/` (the identity of each investment holding; DataForge df-jppv.1) | **No.** Never delete it with the rest of cleansed | Same backup (DataForge df-jppv.9) |
| `data/curated/` | Yes | Dropped and recreated on every run (`finance_daily` or `refazer`) |
| `data/curated/fact_investment_position/` (one position a day of each investment; it accumulates) | **No** job rebuilds it. Never delete it with the rest of curated | Same backup (DataForge df-rd0i0) |
| `data/validation/`, `data/avisos/` (the checks' findings, the pending notices and when the last good run ended) | Yes | Rewritten on every `finance_daily` and `refazer` run (each Aplicar and statement upload), and by a `coleta` that found something new (a `coleta` with nothing new writes nothing); `avisos/ultima_rodada_boa.json` only on a `finance_daily` where nothing failed |

Rules that follow from this table:

- **Never write to `data/raw/` or `../../ninho-dados/ninho.db` from an experiment, a test or a one-off script.**
  Only `landing/landing2raw.py` writes raw (one partition per UTC day; a same-day rerun is a new file in it, df-8x0m.23.78), and only the house server or
  `scripts/report/carga_inicial_edicao.py` writes the edits. A change to `landing2raw.py` deserves
  extra care: it is the one script whose bug cannot be undone by a rerun.
- Before a risky change near raw (a migration, a rename), run the backup by hand first:
  `dataforge run GetFinance backup`.
- Breaking cleansed or curated is cheap: fix the code and rebuild. Don't hold back on that.
- Don't run experiments at the time of the daily trigger (`triggers/daily.yaml`): two jobs writing the
  same tables at once is not yet queued (DataForge df-1mdh.10).

## Backup

`jobs/backup` (trigger `triggers/backup.yaml`, weekly) zips `data/raw/`, the statement PDFs of `../../ninho-dados/extratos/` (the connection `extratos`), the Delta folder
`data/cleansed/holding_identities/` (where the lake has it) and a consistent copy of the house app's
database (`../../ninho-dados/ninho.db`, the `banco_app` connection, with the finance edits in it; the job fails without it) into `../../../_backups/GetFinance/` (relative to the state folder, so
`projects/_backups/GetFinance/` on the same disk, outside every repo) and keeps one zip per week of the newest few weeks. The
destination and how many to keep are params in `jobs/backup/job.yaml`. To restore, unzip `raw/` over
`data/raw/`, `extratos/` over `../../ninho-dados/extratos/` and
`cleansed/holding_identities/` over `data/cleansed/holding_identities/`, then run `finance_daily`, which rebuilds the rest of
cleansed (it does not bring back `holding_identities`: without it a holding whose identity
was given by hand gets a new one, DataForge df-jppv.9). To restore the house app's database, stop the ninho server, put the zip's `ninho.db`
at the path `NINHO_BANCO` names (removing a `ninho.db-wal` and a `ninho.db-shm` left beside it) and start
the server again; sessions older than the copy are still valid, newer ones log in again.

## Bank statements (df-z4fh.5)

The bank only exports the checking-account statement as a PDF. Add it on the **Extratos** screen of the
ninho finance module: "Escolher PDF" sends it to `POST /api/financas/extratos` of the house server, which checks the file,
saves it in `../../ninho-dados/extratos/` under the name it was sent with and runs the job `refazer` at once; the
screen shows whether it was accepted (or why not) and its period, and follows the job until the Conferência has
the new verdict. If the file was saved
but the job could not be asked for (502), the verdict comes with the next daily run: sending the same
file again would be refused as already stored. The screen also lists the stored statements
(`GET /api/financas/extratos`). Saving the PDF by hand still works: as the bank's app exports it, in `ninho-dados/extratos/`
of prod, beside `workspaces/` (create the folder the first time; any file name ending in `.pdf`). A bank that sends
its statement as OFX (Nubank, by e-mail, when asked in its app: "Pedir extrato") is read from the `.ofx` file, saved the same
way; an OFX has only the balance of its last day, so the daily check closes between the last days of two files (df-maqba.2). The upload refuses a file whose bytes are already in the folder under any name, and a
statement of the same account and period that an earlier upload saved; a file saved by hand under another
name with different bytes (another export of the same period) is not seen as the same one, so it is
accepted and both stay (no entry is counted twice: each day's entries come from one file). The next
`finance_daily` reads them all, before the transactions, into `cleansed.extrato` (one row per entry) and
`cleansed.extrato_saldos` (each daily balance and whether it closes with the entries), by Pluggy account
id; `curated.extrato` and `curated.extrato_saldos` are the same with the account and its owner, and the weekly
backup keeps them. Overlapping periods are fine: each day's entries come from one file only, the newest
(by its "Emitido em") of the files that have entries that day, so an entry the bank removed later does not
stay. The day's balance comes from that same file when it has it, otherwise from the newest file. When two
files print different balances for one day, the run does not stop: that balance is kept, the day gets
`divergente` = true in `cleansed.extrato_saldos`, and the task prints a warning with the dates. A PDF the
task cannot read, or whose agency and account match no BANK account, is left out (the others are still
read) with a warning, a data notice on the Finanças screen naming its position (the log says why); a file
an earlier run read keeps the days it had proved until then. The run goes on: move it out and tell a
session. The log names a file by its position in the folder (by name order) and its period, never by its name. The reading needs `pypdf`, a
DataForge dependency (`uv.lock`); without it the task only warns and leaves the tables as they were.
Then every suspect transaction gets the statement's verdict (`curated.veredito_suspeitos`: in the
statement, not in it, or not covered), the statement lines with no transaction go to
`curated.extrato_sem_lancamento`, and `curated.acerto_por_motivo` counts how often each suspect reason is
right (df-z4fh.3).
The job `refazer` (the daily job without the fetch, df-5exw.13) reads the folder again on demand, without calling the
bank, and redoes the verdict over the data the last `finance_daily` fetched.
Statements hold real names and amounts: never put one in git, a canvas or a public repo.

## Report logic and the editable tables (since 2026-11-09, df-cns)

The Excel workbooks of `report/` and their `data/bridge/` CSVs were deleted from prod (DataForge df-qzabd, 2026-12-10). The scripts
that refreshed them (`export_bridge.py`, `build_report.py`) were removed (DataForge df-wfiu); git keeps them.
The report logic:

- pure modules, packages of `ninho.financas` beside the workspace: `ninho/financas/regras/classificacao.py`
  (category routing E3/E3a), `ninho/financas/regras/edicao.py` (the editable tables),
  `ninho/financas/relatorio/saude.py` (Saúde do mês + breakdown), `ninho/financas/relatorio/cartao_listas.py`
  (active installments, next-bill items), `ninho/financas/relatorio/report_lib.py` (cartão, investimentos,
  liquidez);
- task scripts, in `scripts/report/`: `classify.py` → `curated.fact_transaction_classified` and `curated.edicao_aplicada`
  (the `versao` of the edits it used); `report_curated.py` →
  `curated.report_*`, summed per (month, `pessoa`), the rows of accounts nobody owns as `pessoa` null
  (df-8x0m.23.6.8.6). Both run at the end of `finance_daily` and of `refazer`, the same job without the Pluggy fetch
  (df-5exw.13), which Aplicar asks for: it rebuilds every table, so an interval marked as explained, an alias
  and an account's owner marked in the app (the column `pessoa`, df-8x0m.23.6.8.4) show after it.

Categories (`categorias`), rules (`mapeamento`), per-transaction corrections (`correcoes`, Pluggy id
→ subcategory; a correction beats every other step, `etl_tag` included, and follows the transaction's
group: one made on a pending id applies to the posted one that replaced it) and explained divergences of the
balance check (`explicacoes`: account, interval end, the `diferenca` at marking, reason) are user data in
the edits tables (connection `banco_app`; in the database each name carries the prefix `financas_`), with `versao`, a counter every write bumps. Their content has
real names: never put it in git, a canvas or a public repo. A correction reaches every report that
reads categories: `report_saude*`, the classified list, the bill items and the investment flows of
`report_investimentos` (a row corrected to `Investimentos` counts as applied, one corrected away from
it no longer does). `report_cartao` and `report_liquidity` come from balances and installments. A BANK balance the bank
contradicts (negative, with no overdraft in use to cover it) counts in `report_liquidity` as the calculated
one of `conferencia_saldo`, marked `caixa_corrigido` (df-27rx1), so `conferencia_saldo` runs before `report`.
Any other balance that does not close with its transactions (`em_aberto`, `nao_fecha`) stays the bank's, marked
`caixa_nao_fecha` (df-19vnu): a notice, not a correction.

## Leak guard

DataForge's `scripts/leakguard.py` guards this workspace too (it took in the guard this workspace
had, df-bsb2.2.2). It runs in pre-commit, on the staged files and on the commit message, and in CI
(job `leak-scan`, with gitleaks). It blocks private files (here, in any case: `data/`, `report/`,
`docs/archive/`, `docs/workbook.md`, an archive such as a `.zip` of a
backup, and any binary file other than the app's fonts and images; anywhere: a `.env` other than
`.env.example`, a `.db`/`.parquet`/`.xlsx`), CPF/CNPJ with valid check digits, account short codes and personal
e-mails. On the owner's machine it also blocks every **real value** read from the real `data/`
(Pluggy ids, account numbers, owner and counterparty names, documents; the person or shop named in a
transaction's description, an amount with cents from 100 up, a card's last four digits next to
"final", `cardNumber` or `****`), the house app database of the `banco_app` connection (category rules) and the `.env` beside the workspace's `data/`. A
round amount, a small one and the bank's own wording ("Pix enviado", "PAGAMENTO RECEBIDO") pass, so
a test may use those. Examples in code, docs and tests use fake values only (e.g.
`901/0001/00012345-6`); a real account number in a docstring example reached the public DataForge
repo this way (df-k37o). Audit the whole history with `scripts/leakguard.py --history`.

Where the real values come from (any of them; the guard reads them all):

- `GETFINANCE_DATA=<state folder>/data`: the `data/` with the real data, with `raw/` in it; on this
  machine prod's `ninho-dados/financas/data`. A Claude session gets it from the SessionStart hook,
  which reads prod.env (DataForge's `docs/commands.md`, "Setup"); a shell outside one sets it on
  the command (`GETFINANCE_DATA=<state folder>/data git commit ...`).
- DataForge's gitignored `.leakguard-workspaces` at the main checkout's root: one state folder per
  line, each with `data/raw` (on this machine prod's `ninho-dados/financas`). A listed folder
  without `data/raw` fails the guard: prod's `workspaces/GetFinance` is a code-only mirror, and
  the app database it still reaches would pass a check that read almost nothing.
- This folder's `data/` in the main checkout, found with nothing set, when it holds `raw/`
  and is not the demo's synthetic data (`data/raw/SYNTHETIC`).

With none of them, the guard **fails** outside CI and says what to set. Whoever has no real data at
all (another contributor, a fresh clone) declares it with `LEAKGUARD_NO_REAL_DATA=1` on the command
or in the shell; an unset variable never counts as "no real data". CI needs neither: it has no real
data by design.

## Tests

The pipeline tests live here, in `tests/`, with their own `pytest.ini`. They run on DataForge's
venv (`uv sync`; the engine is the checkout's own `dataforge/`, no pin), from the DataForge root:
`python -m pytest ninho/financas/pipeline -m 'not integration'`. They cannot share one pytest run with
DataForge's `tests/` (both are a package named `tests`), so the engine's tests are a second command,
`python -m pytest tests -m 'not integration'`. CI runs these in their own job, `tests-getfinance`,
whose coverage goes to SonarQube Cloud with the engine's, and again on Windows in
`tests-getfinance-windows` (production runs Windows Python), which the `tests-windows` check gates.

- **Each checkout tests itself.** `tests/_delta_util.py` gives `ROOT` and `SCRIPTS` (this folder in
  this checkout, a worktree or the main one) and `REAL_DATA`. When the environment variable
  `GETFINANCE_DATA` is set, `REAL_DATA` is the directory it names: prod's `ninho-dados/financas/data`
  (with `raw/`), read-only; it wins over any `data/` in the checkout. Without it, `REAL_DATA` is
  `data/` of this folder in the main checkout, since a worktree has none. A Claude session on this
  machine has it set (above), so `python -m pytest ninho/financas/pipeline -m integration` reads the
  real data; elsewhere put it on the command.
  No hardcoded workspace paths.
- **Two tiers.** Deterministic tests build their data in `tmp_path` and run in CI
  (`-m "not integration"`). Tests that read the real data are marked `integration`, read
  `REAL_DATA` and never write it; they skip where there is none (CI, a fresh clone). Run everything
  locally with `GETFINANCE_DATA` set.
- **Fake values only.** A test never pins a real account, agency, document, name or id: the leak guard
  blocks the commit. Build examples from fakes (`901/0001/00012345-6`, CPF/CNPJ with invalid check digits).

## Git

This workspace is a folder of the public DataForge repo (df-bsb2.2): same rules as the rest of it.
Change it through a branch and a PR from a DataForge worktree, never by committing to `main`. CI is
the gate; on every PR, read what SonarQube reports even when its check is green. Real data never
enters git: the leak guard and the `.gitignore` keep `data/`, `.env` and the real config out.
