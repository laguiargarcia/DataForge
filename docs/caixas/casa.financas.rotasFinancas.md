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
is empty (it makes `backend.main` importable).

## What it does, and what not

| Route | Does |
| --- | --- |
| `GET /edicao` | categories, rules, corrections (each with `encontrada`), explanations, types, `versao`, `aplicada`, `pendente` (`main.py::ler_edicao`) |
| `POST/PUT/DELETE /categorias`, `/regras` | write through `edicao.salvar_*`/`excluir_*`; a rule answers its effect on today's data (`main.py::criar_categoria` and the five routes after it; `::_efeito`) |
| `PUT/DELETE /correcoes/{id}` | a correction; PUT only for an id the classified curated knows (`main.py::corrigir`), DELETE checks none (`::desfazer_correcao`) |
| `PUT/DELETE /explicacoes/{conta}/{ate}` | marks a balance-check interval as explained, with its current difference (`main.py::explicar`, `::desfazer_explicacao`, df-y26v) |
| `POST /aplicar`, `GET /aplicar/{id}` | asks for `reclassificar` and reads its state from `/executions` (`main.py::aplicar`, `::andamento`) |
| `POST /extratos`, `GET /extratos` | the PDF upload, then the `extrato` job; the stored list (`main.py::subir_extrato`, `::listar_extratos`, df-7xk9.2) |

It does not classify and does not compute the balance check: those are the pipeline's rules
(`edicao`, `classificacao`, `extrato`, imported by `sys.path`: [Backend GetFinance](casa.financas.md#rules-and-invariants)).

## Rules and invariants

- A refusal of `edicao` maps to 422/409/404 (`main.py::_STATUS`, `::_gravar`); DataForge down or erroring is 502 (`::_pedir`).
- The app does not know people: it writes and reads as the only owner `edicao.db` has (the placeholder owner on a database from before the owners) and answers 409 when the database has more than one (`main.py::_leitura`, `::_gravar`; [edits](../architecture-v2/edits.md), "Edits per person").
- Saving writes the official `edicao.db` directly, with no draft; Apply only queues the job, which
  waits if another job of the workspace runs (`main.py::_gravar`, `::aplicar`).
- Paths come from the workspace's `connections/connections.yaml` (`main.py::_conexao`), the same the scripts use.
- Upload: the raw body as the PDF (the client sends `application/pdf`; the route does not check the
  Content-Type, `main.py::subir_extrato`), a size limit (`::LIMITE_EXTRATO`), 413 past it (`::_corpo_limitado`); exactly one BANK account
  must match (`::_guardar_extrato`); a duplicate is 409: the same bytes under any name, or the same period
  and account among the PDFs the app named (`extrato_<de>_<ate>.pdf`; a hand-placed PDF under
  another name does not count) (`::_recusar_duplicata`);
  written to a temp file and hard-linked under a free name, so the task never reads half a PDF and no
  name is overwritten (`::_gravar_pdf`); stale temps are removed (`::VIDA_PARCIAL`, `::_limpar_parciais`).
- No refusal carries a value, an account or the sent file's name (the docstring of `main.py`; `main.py::_ler_extrato`).
- If the PDF was stored but the job request failed, the 502 says the file is stored (`main.py::_pedir_job_extrato`);
  nothing asks for the job again, so the verdict waits for the next daily run (df-ye8f).

## How to run and test

```bash
pytest workspaces/GetFinance/tests/test_backend_edicao.py workspaces/GetFinance/tests/test_backend_extratos.py
```

End to end through the screens: `npm run test:e2e` in the app folder, after `finance_demo`
([Front](casa.frontFinancas.md#how-to-run-and-test)).

## Known traps

- `andamento` looks for the run among the last 100 executions only (`main.py::andamento`): an older id is 404.
- Path segments with `/` or `.` must be encoded by the client (`src/edicao.ts::seg`).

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
| Rotas → extratos (`ninho-dados/extratos`): writes the PDF, rereads, cleans temps | none |
