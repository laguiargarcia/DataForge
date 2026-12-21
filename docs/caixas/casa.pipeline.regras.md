---
topic: "Regras de edição e classificação"
read_when: "Working on the C4 box casaHoje.pipelineHoje.regrasHoje, casaAlvo.pipelineAlvo.regrasAlvo or the code it covers"
code:
  - ninho/financas/regras
status: pronto
---

# Regras de edição e classificação

The package `ninho.financas.regras` (`ninho/financas/regras/`), imported by name by the pipeline's tasks
and by the ninho server (df-8x0m.23.14.4):

- `ninho/financas/regras/classificacao.py`: pure functions that give each live transaction subcategory, category, Tipo and
  side; no I/O (its docstring). `ninho/financas/regras/classificacao.py::classificar`, `::efeito_da_regra`
  for the edit screen's warning, and `::no_vivo`, which takes a table keyed by `transacao_id` (the corrections)
  to the live id of each transaction's group (`curated.vivo_do_id`, df-5exw.6).
- `ninho/financas/regras/edicao.py`: the edited tables in SQLite (categories, rules, corrections, explanations) and their
  version (its docstring; `ninho/financas/regras/edicao.py::T_CATEGORIAS` and the table names after it, each with the module's prefix `financas_`: `::PREFIXO`, df-oh8va).
- `ninho/financas/regras/contas.py`: what identifies a Pluggy account besides its id, the kind and the last 4 digits that end
  its `account_uuid`: the pipeline builds the id with it, and the server recognizes a bank connected again (df-26imq).

## What it does, and what not

- It holds the rules and the edits; it does not apply them to the lake. The ETL classifies on each
  run by importing it (`arquitetura/componentes-pipeline.c4::cleansed2curatedHoje->regrasHoje`), and after an edit the
  `refazer` job runs that again (`jobs/refazer/`).
- It touches no Delta table: `ninho/financas/regras/classificacao.py` has no I/O, and `ninho/financas/regras/edicao.py` only its SQLite file.
- It has no route or screen: the Finanças backend and ninho's finance module call it (below).

## Rules and invariants

- Precedence (the user's correction wins, then `etl_tag`, then the rules): the docstring of
  `ninho/financas/regras/classificacao.py`.
- A transfer between two accounts of the house, of one person or of two, is neutral: the row with `etl_tag`
  `transferencia` gets the subcategory and Tipo `Transferência`, side `neutro`, so it counts neither as
  income nor as expense, and no rule overrides it (`ninho/financas/regras/classificacao.py::TAG_TRANSFERENCIA`,
  `::SUB_TRANSFERENCIA`; df-83m8o, decided by Lucas). Only the person's correction of that transaction does.
  The debit that pays another person's card is not one of them: it stays the payer's expense
  (df-8x0m.23.6.8.19).
- The edits are a person's own: `pessoa` is in the key of every table, every function takes it, and
  `versao` is one row per person; a database from before is migrated on the write open
  ([edits.md](../architecture-v2/edits.md), "Edits per person"; `ninho/financas/regras/edicao.py::abrir`, `::_migrar`).
  The ETL reads each account owner's edits for that account's rows, all in one snapshot (`::retrato`, `::ler_versoes`;
  df-8x0m.23.6.8.5); only the aliases are still read for the one person who has rows (`::dono_unico`, refusing with two).
- The owner of each account is the table `contas_donos` (`ninho/financas/regras/edicao.py::marcar_dono`, `::marcar_sem_dono`,
  `::ler_donos`): a mark adds 1 to the version of who gets and who loses the account, and it does not count as
  having rows for `::dono_unico` ([edits.md](../architecture-v2/edits.md), "The owner of each account"). An account
  without a mark is of the person who connected the item that brought it: `ninho/financas/regras/itens.py::donos_das_contas`
  gives both, and is what `dim_accounts`, `classify` and the admin's list read (df-qrc49.5).
- The alias of an investment is the table `apelidos_investimento` (`ninho/financas/regras/edicao.py::salvar_apelido`,
  `::apagar_apelido`, `::ler_apelidos`; df-jppv.2): the name a person gives a holding (`holding_uuid`), 1 to 80
  characters. It is an edit of hers like a correction: it adds 1 to her version only, makes her an owner of edits
  for `::dono_unico` and is carried by the adoption (`::_EDITAVEIS`). Saving the alias a holding already has writes
  nothing. The task `dim_investments` reads it into `dim_investment.name` ([cleansed2curated](casa.pipeline.cleansed2curated.md)).
- The person's decisions on the queue are the table `decisoes` (`ninho/financas/regras/edicao.py::salvar_decisao`,
  `::excluir_decisao`, `::ler_decisoes`; df-5exw.9): the answers to the cases of the queue, "não é real", "é real"
  (one per reason answered) or "são o mesmo" (these two one per entry), with the status and amount seen. An edit of hers like a correction (`::_EDITAVEIS`); the contract
  is [edits.md](../architecture-v2/edits.md), "The decisions on the queue".
- The Pluggy items the fetch goes through are the table `financas_itens` (`ninho/financas/regras/itens.py::ler`, `::guardar`,
  `::trocar`; df-qrc49.2): not an edit, no version. [edits.md](../architecture-v2/edits.md), "The Pluggy items of the house".
- The history is the table `historico` (`ninho/financas/regras/edicao.py::_registrar`, `::ler_historico`; df-1jt6e): each change
  of a category, correction or account owner adds a row (author, time, before, after) in the write's own transaction,
  and triggers refuse to change or delete one. Not an edit: no version, no owner of edits, not adopted
  ([edits.md](../architecture-v2/edits.md), "The history of the edits").
- The ETL only reads, through `ninho/financas/regras/edicao.py::abrir_leitura` (df-8x0m.23.13.3; the contract is
  [edits.md](../architecture-v2/edits.md)). A file whose tables are still without the prefix is refused, not read as empty (the write open renames them: `::_prefixar`). With no file yet it reads an empty database, which has no
  categories, so `classify` then fails (`::exigir_categorias`; [report](casa.pipeline.report.md)).
- Each write validates, writes and adds 1 to `versao` in one `BEGIN IMMEDIATE` transaction; a refused
  write raises `Recusa` and changes nothing (`ninho/financas/regras/edicao.py::Recusa`, `::_gravacao`).
- A Tipo outside the lists is refused, else a rule would match no row (`ninho/financas/regras/edicao.py::salvar_categoria`; df-8uck).
- `carga_inicial` fills only a person's empty tables (`ninho/financas/regras/edicao.py::carga_inicial`; under the placeholder owner `DONO_PROVISORIO` in `finance_demo`); it runs only there. With `--donos` its script also gives each listed account to its person while no account has an owner, without raising a version (`ninho/financas/regras/edicao.py::semear_donos`, df-8x0m.23.6.8.4): `finance_demo` gives the synthetic accounts to the placeholder owner, the owner of the seeded dictionary (`config/edicao/donos.csv`), and the first server open moves both to the person with finances and adds 1 to her version, so she sees an apply is due while the published tables still say the placeholder (`ninho/financas/regras/edicao.py::_adotar`, df-8x0m.23.6.8.5, df-8x0m.23.6.8.26).

## How to run and test

`pytest ninho/financas/pipeline/tests/test_edicao.py ninho/financas/pipeline/tests/test_classificacao.py
ninho/financas/pipeline/tests/test_classificacao_propriedades.py`; ninho's side: `tests/ninho/test_edicoes.py`.

## Known traps

- A task is a process of its own: it finds the package only where ninho is installed (the dev venv; in
  prod the ninho wheel in `.venv-prod`, which the same deploy updates with the workspace's mirror).

## Who it talks to

| From | Arrow | Contract |
| --- | --- | --- |
| raw2cleansed, cleansed2curated, report, conferencias import them | `arquitetura/componentes-pipeline.c4::raw2cleansedHoje->regrasHoje`, `::cleansed2curatedHoje->regrasHoje`, `::reportHoje->regrasHoje`, `::conferenciasHoje->regrasHoje` | none |
| ninho's finance module imports `edicao` and `classificacao` and writes corrections | `arquitetura/componentes-ninho.c4::financasNinhoHoje->regrasHoje` | `docs/architecture-v2/edits.md` |

## Target

As built: the package is the target (df-8x0m.23.14.4).
