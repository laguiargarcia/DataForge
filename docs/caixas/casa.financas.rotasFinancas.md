---
topic: "Rotas do backend Finanças"
read_when: "When adding or changing a route of the Finanças backend (edits, apply, bank statement upload)"
code:
  - workspaces/GetFinance/apps/financas/backend/__init__.py
  - workspaces/GetFinance/apps/financas/backend/main.py
status: pronto
---

# Rotas do backend Finanças

`backend/main.py`, the FastAPI app of the [Backend GetFinance](casa.financas.md). `backend/__init__.py`
is empty (it makes `backend.main` importable). Bare line numbers below are of `backend/main.py`.

## What it does, and what not

| Route | Does |
| --- | --- |
| `GET /edicao` | categories, rules, corrections (each with `encontrada`), explanations, types, `versao`, `aplicada`, `pendente` (`main.py:137-155`) |
| `POST/PUT/DELETE /categorias`, `/regras` | write through `edicao.salvar_*`/`excluir_*`; a rule answers its effect on today's data (`:158-189`, `:124-134`) |
| `PUT/DELETE /correcoes/{id}` | a correction; PUT only for an id the classified curated knows (`:194-196`), DELETE checks none (`:201-203`) |
| `PUT/DELETE /explicacoes/{conta}/{ate}` | marks a balance-check interval as explained, with its current difference (`:218-237`, df-y26v) |
| `POST /aplicar`, `GET /aplicar/{id}` | asks for `reclassificar` and reads its state from `/executions` (`:260-273`) |
| `POST /extratos`, `GET /extratos` | the PDF upload, then the `extrato` job; the stored list (`:382-416`, df-7xk9.2) |

It does not classify and does not compute the balance check: those are the pipeline's rules
(`edicao`, `classificacao`, `extrato`, imported at `:34-38`).

## Rules and invariants

- A refusal of `edicao` maps to 422/409/404 (`:48`, `:114-121`); DataForge down or erroring is 502 (`:249-257`).
- Saving writes the official `edicao.db` directly, with no draft; Apply only queues the job, which
  waits if another job of the workspace runs (`:4-7`, `:262`).
- Paths come from the workspace's `connections/connections.yaml` (`:84-92`), the same the scripts use.
- Upload: the raw body as the PDF (the client sends `application/pdf`; the route does not check the
  Content-Type, `:402-405`), max 20 MB, 413 past it (`:42`, `:277-289`); exactly one BANK account
  must match (`:386-388`); a duplicate is 409: the same bytes under any name, or the same period
  and account among the PDFs the app named (`extrato_<de>_<ate>.pdf`; a hand-placed PDF under
  another name does not count) (`:336-345`);
  written to a temp file and hard-linked under a free name, so the task never reads half a PDF and no
  name is overwritten (`:348-366`); temps older than an hour are removed (`:44`, `:328-333`).
- No refusal carries a value, an account or the sent file's name (`:11-12`, `:296-309`).
- If the PDF was stored but the job request failed, the 502 says the file is stored (`:369-379`);
  nothing asks for the job again, so the verdict waits for the next daily run (df-ye8f).

## How to run and test

```bash
pytest workspaces/GetFinance/tests/test_backend_edicao.py workspaces/GetFinance/tests/test_backend_extratos.py
```

End to end through the screens: `npm run test:e2e` in the app folder, after `finance_demo`
([Front](casa.frontFinancas.md#how-to-run-and-test)).

## Known traps

- `andamento` looks for the run among the last 100 executions only (`:268`): an older id is 404.
- Path segments with `/` or `.` must be encoded by the client (`src/edicao.ts:38-40`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| apps (DataForge) → Rotas: starts and stops the uvicorn process with the token | [workspace-layout.md](../workspace-layout.md), "Writing a backend" |
| API → Rotas: proxies `/apps/<ws>/financas/api` with the token | same; [api](../subsystems/api.md) |
| Rotas → API: jobs `reclassificar`/`extrato`, `/executions` (HTTP, `DATAFORGE_API`) | [api](../subsystems/api.md) |
| Rotas → apps (`app_guard`), delta_pool, tasks (importing `dataforge` registers task types) | none; Python import |
| Rotas → regras (`edicao`, `classificacao`), conferências (`extrato`) | none; Python import by `sys.path` |
| Rotas → arquivos do workspace (`connections.yaml`) | [workspace-layout.md](../workspace-layout.md) |
| Rotas → lago: reads curated and cleansed `accounts` | [published-tables.md](../architecture-v2/published-tables.md) |
| Rotas → edição (`edicao.db`): reads and writes | [edits.md](../architecture-v2/edits.md) |
| Rotas → extratos (`data/extratos`): writes the PDF, rereads, cleans temps | none |
