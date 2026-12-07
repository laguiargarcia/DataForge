---
topic: Edits contract (the app database, how the pipeline reads what people edited, where the business rules live)
read_when: Changing where finance edits are stored, how a pipeline script reads them, the "apply" flow, or where classification and editing rules are imported from
related_issues: [df-8x0m.23.5, df-8x0m.23, df-8x0m.23.14.10]
code:
  - ninho/banco.py
  - ninho/financas
  - ninho/financas/regras/edicao.py
status: pronto
---

# Edits contract: app database → pipeline

A starting plan, not a frozen spec (see `README.md`). Today the finance edits live in
`data/edicao.db` (SQLite): categories, rules that map a text pattern to a category, per-transaction
corrections, explanations of balance differences, and a version number. The Finanças backend writes
it; the pipeline scripts (`classify`, the balance check, the backup) open the same file directly;
the backend imported the rules by adding `scripts/report` to `sys.path` (until df-8x0m.23.14.4). `classify` and the balance check
open it read-only (`abrir_leitura`). Only the seed task `carga_inicial_edicao` writes from the
pipeline: it opens with `abrir`, which creates the file and its tables when missing, and fills
categories and rules when empty, on every `finance_demo` run; it does not run in prod.

## What crosses

- **The edits.** The pipeline reads the finance edits from the app database and treats them as one
  more input, like raw data. It only reads: creating the tables and seeding them move to the
  server (or to a one-off step of the server), and the pipeline gets an open that cannot write.
- **The version number.** Every write to the edits adds 1 to it. The pipeline records which version
  it used, and the screen compares the two to say "there are edits not applied yet". This already
  works today and stays.
- **"Apply".** After editing, the server asks the engine for the job that redoes the categories and
  the numbers (`engine-interface.md`). Nothing else triggers it.
- **The rules.** Classification and editing rules live in one importable package inside the
  finance module of ninho (the house app, `README.md`). The pipeline scripts and the server both import it; neither keeps a copy.

## Owners

- The house server is the only writer of the app database.
- The pipeline is a read-only reader of the finance edits and never writes there.
- The finance module owns the rules package and the shape of the edits tables.

## Check

- A test that the pipeline opens the edits read-only (a write attempt from a pipeline script fails).
- A test that one edit, then "apply", changes the published table and brings the two version
  numbers together.
- A quality-gate rule, still to be written, refuses `sys.path` tricks to reach the rules: they are
  imported as a package.

**Covered by (walking skeleton, df-8x0m.23.13.6, 2026-11-24).** Tests in `tests/ninho/test_edicoes.py`
unless said otherwise:

- the pipeline opens the edits read-only: `test_a_abertura_do_pipeline_nao_consegue_escrever`,
  `test_a_abertura_do_pipeline_sem_arquivo_le_vazio_e_nao_cria_nada`, and
  `test_os_scripts_do_pipeline_abrem_o_banco_de_edicoes_so_para_leitura` (each pipeline script that
  reads the edits goes through `abrir_leitura`).
- one edit, then "apply", changes the published table and brings the two versions together:
  `test_uma_correcao_e_gravada_soma_1_na_versao_e_o_aplicar_a_publica`; through the server's own
  "apply" route, `tests/ninho/test_aplicar.py::test_aplicar_devolve_um_id_o_andamento_chega_a_sucesso_e_a_categoria_nova_aparece`;
  with the server as a process over HTTP, `tests/ninho/test_esqueleto.py`.
- only the server writes, and never into a folder that is not a workspace:
  `test_pasta_que_nao_e_um_workspace_nao_ganha_banco`, `test_sem_edicoes_no_banco_do_app_elas_sao_o_arquivo_da_conexao_edicao_do_workspace`.

Left for later: the `sys.path` rule of the quality gate (df-8x0m.23.14.5; the rules themselves are the
package `ninho.financas.regras` since df-8x0m.23.14.4); the seed
of categories and rules is still written by the pipeline (`carga_inicial_edicao`) and today's
Finanças backend still writes the same file, so "one writer" holds only for the corrections.

## Edits per person (df-8x0m.23.6.8.2, 2026-12-02)

The decision is in [people-and-visibility.md](people-and-visibility.md), "Finances per person".

- Every table carries the owner, `pessoa`, the id of the `pessoas` table of `NINHO_BANCO` (text; no
  foreign key, this file does not know that one): it is in the key of `categorias`, `mapeamento`,
  `correcoes` and `explicacoes`, so two people may each have a "Mercado". `versao` has one row per
  person, so one person's edit never raises another's. Every read and write function of `ninho/financas/regras/edicao.py`
  takes the person. A new person's list of categories starts empty.
- Migration, in the write open only (`edicao.abrir(caminho, financistas)`): a database from before
  the owners is migrated in one transaction (rename, create, copy, drop) and every row goes to the one
  person who has the finance module. With more than one the open refuses (`Recusa`, "conflito": 409
  on the route) and the file is untouched. The server (`ninho/banco.py::aberto`) passes the ids of
  the people with the module, read from `pessoas` on each request.
- The Finanças backend of the PC does not know people (until it goes, df-8x0m.23.61): it opens with
  no list, so a database before the owners is migrated to the placeholder owner `DONO_PROVISORIO`, and
  it writes as the only owner the database has, chosen inside the write's own transaction (`None` as
  the person: `_gravacao`), so a server adoption cannot fall between the choice and the write; with two
  it refuses with 409. The first server open with a list of exactly one person moves the
  placeholder's rows to her; the two versions are added (never goes back, and it differs from the
  applied one, since the merged edits are those of neither), so a database that got rows of both
  heals on that open. With more than one person with the module the refusal says the way out that
  exists: leave only one with the module (`python -m ninho pessoas modulos`) until the database is adopted.
  The seed of `finance_demo` (`carga_inicial`, and `semear_donos` for the synthetic accounts' owner) is
  written under the placeholder too, without raising its version (a seed is the starting point, not an
  edit); the adoption moves the placeholder's accounts (`contas_donos`) with its edits, so the
  dictionary and the accounts stay one person's. A seed alone has version 0, so its adoption leaves
  the adopter's version as it was and nothing shows pending, while the published tables still say the
  placeholder until the next apply: the skeleton applies right after adopting (`scripts/dev/esqueleto.py`,
  df-8x0m.23.6.8.14). With no placeholder row the open changes nothing (a test pins it: the adoption
  once ran on the real database).
- The pipeline opens read-only and migrates nothing. Per person (df-8x0m.23.6.8.5): `classify`
  classifies each account's transactions with the dictionary, rules and corrections of the account's
  owner, and the balance check uses only the owner's explanations on an account's intervals
  (`functions.py::per_owner`). A transaction of an account nobody owns gets nobody's edits (`pessoa`
  None: only the pipeline's own tags and the side's default; its row says `pessoa` null). A database
  still in the old schema reads as before: nobody owns an account there, and the edits read for
  nobody are all of them (everything is of one person). A person with accounts and no category yet
  is not an error (her list starts empty); no category of anyone is (`exigir_categorias`: the seed
  did not run). The owners, the edits and the versions are one snapshot (`ninho/financas/regras/edicao.py::retrato`), so a
  migration, adoption or edit in between cannot give owners and versions that do not go together.
  `dim_investments` still reads the aliases of the one person with edits (`dono_unico`, until
  df-8x0m.23.6.8.13) and uses nobody's when there are two.
- `edicao_aplicada` is one row per person (`pessoa`, `versao`, `aplicada_em`): every person who owns an
  account or has a version, with the version of her edits that run used (0 for one with accounts and
  no edits); an old-schema database gives one row of nobody. `pendente` compares a person's version
  with her row (`ninho/financas/leitura.py::versao_aplicada`; no row: 0), so one person's edit never
  shows as "not applied" to another. A table still in the shape from before people (one number, no
  `pessoa`: on disk between the deploy and the first run after it) counts for everyone, as it did; the
  run replaces it whole.
- Tests: `ninho/financas/pipeline/tests/test_edicao.py` (two "Mercado", versions apart, migration of an
  old schema and its refusal, adoption, the accounts adopted with the edits, the seed of owners),
  `test_classify_script.py` (the same description in two people's categories, one's correction does not
  reach the other, an account nobody owns, one row per person in `edicao_aplicada` replacing the old
  shape, one owner classifies as before people, reads an old schema), `test_conferencia_saldo.py`
  (only the owner's explanation counts; the validations of each write: categories, rules, corrections),
  `tests/ninho/test_conferencia.py` (the explanation of a difference per person: one cannot see or delete the other's, a write
  of one does not raise the other's version; the server's routes `PUT` and `DELETE /api/financas/explicacoes`, the account and the end in the body, df-8x0m.23.19.6, df-zso0z),
  `tests/ninho/test_edicoes.py` (the server migrates, refuses with two, versions per person, one person cannot undo the other's correction,
  the apply with two people and one's pending notice not shown to the other, the old shape of `edicao_aplicada`).
  Also there: two openers at once, an old database with only some tables, the merge of versions, the
  owner chosen inside the transaction, the read snapshot.

## The owner of each account (df-8x0m.23.6.8.3, 2026-12-02)

The decision is in [people-and-visibility.md](people-and-visibility.md), "Finances per person".

- The table `contas_donos` (`account_uuid` the key, `pessoa`) holds one row per account that has an
  owner; an account without a row is nobody's. It is created by the write open with the other
  tables, but is not part of the migration or the adoption (it was born with people), and owning an
  account does not make a person an owner of edits for `dono_unico`.
- Setting, changing or clearing an owner is an edit (`ninho/financas/regras/edicao.py::marcar_dono`): in one
  `BEGIN IMMEDIATE` transaction it writes the row and adds 1 to the version of the person who gets
  the account and of the one who loses it. Marking the owner an account already has writes nothing.
  Each person's `pendente` compares with her own row of `edicao_aplicada` (above), so whoever got or
  lost an account sees "edits not applied" until the next apply. The pipeline reads the table read-only and stamps each account's owner as the column
  `pessoa` ([published-tables.md](published-tables.md), "The owner of each row"; df-8x0m.23.6.8.4).
- The pipeline reads it with `ninho/financas/regras/edicao.py::ler_donos` (`account_uuid -> pessoa`), which answers empty
  on a database that does not have the table yet (the read-only open creates nothing). Nothing in
  the pipeline uses it yet: stamping `pessoa` on `dim_account` is df-8x0m.23.6.8.4.
- Routes, admin only (`ninho/servidor/dependencias.py::exigir_admin`, 403 for anyone else):
  `GET /api/admin/contas` answers `{"contas": [{account_uuid, nome, instituicao, tipo, pessoa_id}]}`,
  every account of the published `dim_account` with its owner's id or null;
  `PUT /api/admin/contas` with `{"account_uuid": ..., "pessoa_id": <id> | null}` sets or clears it (404
  for an account that is not published or a person who does not exist, a fixed 422 that does not say
  the body back when a field is missing, 503 while `dim_account` is not published, 409 when the
  edits database cannot be opened: "Edits per person").
- The one-time step: `python -m ninho financas contas-sem-dono <nome>` gives every published account
  nobody owns to the person, in one transaction, and adds 1 to her version once (`docs/commands.md`,
  "ninho house server"). It prints how many, never which.
- An `account_uuid` carries real digits: no message of these functions holds one, and the `PUT` takes
  it in the body, never in the path, because the server's log in prod keeps the path of every request
  (`scripts/prod/start-ninho.ps1`). A mark of an account that is no longer published (its id changed)
  stays in the table and no route shows or clears it.
- Tests: `tests/ninho/test_donos.py`.

## The alias of an investment (df-jppv.2, 2026-12-02)

Lucas, 2026-12-02 (df-jppv): the owner names each holding in the app, not in a file of the workspace.

- The table `apelidos_investimento` (`pessoa`, `holding_uuid` the key, `apelido`) holds the name a
  person gave a holding; a holding without a row keeps the name the bank sends. It is created by the
  write open with the other tables. It was born with people, so it is not part of the migration of an
  old schema, but it is an edit like the others: a row makes the person an owner of edits
  (`dono_unico`), and the adoption moves the placeholder's rows to her.
- Giving, changing or removing an alias (`ninho/financas/regras/edicao.py::salvar_apelido`, `::apagar_apelido`) adds 1 to the
  version of that person only. Saving the alias the holding already has writes nothing. Refusals:
  an empty alias or one over 80 characters is `invalido`; removing what does not exist is `ausente`.
  Whether the holding exists is for the route to check: this module does not read the lake.
- The pipeline reads it with `ninho/financas/regras/edicao.py::ler_apelidos` (`holding_uuid -> apelido` of one person), which
  answers empty on a database that does not have the table yet. The task `dim_investments` reads the
  aliases of the one person who has edits (`cleansed2curated_investments.py::apelidos`, df-jppv.3) and
  writes them as `dim_investment.name`, before the bank's name; it runs in `finance_daily` and in `reclassificar` (after `classify`, which records the version as
  applied: every reader of the edits reads after it), so an "apply" publishes an alias. With edits of
  two people it uses nobody's alias and goes on (until df-8x0m.23.6.8.13).
  The server's routes: `GET /api/financas/investimentos`, `PUT` and `DELETE /api/financas/investimentos/apelido`
  ([finanças](../caixas/casa.ninho.financasNinho.md); `tests/ninho/test_investimentos.py`).
- Tests: `ninho/financas/pipeline/tests/test_edicao.py`, `test_cleansed2curated_investments.py` (the alias before
  the bank's name, the reconnected holding, two people), `tests/ninho/test_edicoes.py::test_o_apelido_de_um_investimento_chega_ao_dim_pelo_aplicar`.

## Left to the implementer

Which database engine the app database is (SQLite with a single writer is enough to start), whether
the pipeline reads it directly or from a copy, the table and column names, and the package's name.
How today's `edicao.db` is carried over, and how that is undone:
[migration-order.md](migration-order.md), "The data sub-step: the way back".

## As built (df-8x0m.23.13.3, 2026-11-24)

- The app database is, for now, the SQLite file of the workspace's `edicao` connection
  (`data/edicao.db`): the server (`ninho/banco.py`) creates it and its tables; the pipeline opens it
  with `edicao.abrir_leitura`, which cannot write (and reads an empty in-memory database when the
  file does not exist yet, creating nothing).
- Routes of the server: `GET /api/financas/edicoes` (corrections, categories, version, version
  applied, `pendente`, the person's `regras` and the allowed `tipos`, all read in one snapshot), `PUT` and `DELETE /api/financas/correcoes` (the transaction's id in the body, df-nn6rz), `POST /api/financas/categorias`
  and `/api/financas/regras` (201), `PUT` and `DELETE` on `/api/financas/categorias/<subcategoria>` and
  `/api/financas/regras/<padrao>`. Every write is of the person logged in (never a value of the
  request), with the refusals of the workspace's rules (422, 409, 404 for what is not hers) and adds
  1 to her version only. A correction of a transaction, an explanation of an interval or an alias of a holding
  that is not of her accounts is refused as one that does not exist (404, 422 "intervalo não encontrado",
  404; df-8x0m.23.6.8.8): the admin too writes only on his own rows. `POST` and `PUT` on `/regras` answer `{"regra", "efeito"}`, the effect
  (`casa`, `vence`, `barradas`) computed by the pipeline's `efeito_da_regra` over the published
  `fact_transaction` (her rows only, df-8x0m.23.6.8.8) and the
  person's dictionary, rules and corrections; `efeito` is null while that table is not published.
  `PUT` and `DELETE /api/financas/explicacoes` (the account and the end of the interval in the body) mark and unmark a difference as
  explained (the person's own; the refusals are the server's, with the pipeline's states and instant reading
  of `ninho/financas/conferencias/conferencia_saldo.py`); `GET /api/financas/conferencia` hands them out with the two published tables.
- The rules have one copy, the package `ninho.financas.regras` (`ninho/financas/regras/edicao.py`), which
  the server and the pipeline's tasks import by name (df-8x0m.23.14.4).
- Still written by the pipeline, against this plan: the seed of categories and rules
  (`carga_inicial_edicao`, a task of `finance_demo`). Today's Finanças backend also still writes the
  same file. Tests: `tests/ninho/test_edicoes.py`.

## Where the edits are (df-8x0m.23.14.10.1, 2026-12-07)

The first half of moving the edits into the app database of the house (`NINHO_BANCO`); the command
that moves them is df-8x0m.23.14.10.2, and its way back is in
[migration-order.md](migration-order.md), "The data sub-step: the way back".

- The data says where the edits are, not the release installed: `edicao.py::onde(banco_app, antigo)`
  answers the app database when that file holds the edits tables (the mark is the table `versao`),
  and `data/edicao.db` otherwise. It only reads and creates neither file. So the code reaches prod
  before the data moves and nothing changes there, and taking the tables out of the app database
  sends everyone back to `data/edicao.db`.
- Everyone who opens the edits asks it. The pipeline scripts (`classify`, `dim_accounts`, the
  balance check, `dim_investments` and the seed) call it with the two files
  named by the workspace's connections: `banco_app` (`../../ninho-dados/ninho.db`, outside the
  workspace like `extratos`) and `edicao`. The server, through `ninho/banco.py::caminho`, which reads the
  same two connections, so the server and the pipeline cannot name different files. On prod the
  `banco_app` connection is the file of `NINHO_BANCO`.
- The table names do not change with the move (the same SQL serves both files); the module's prefix
  that [server-modules.md](server-modules.md) asks for waits until `data/edicao.db` is gone (df-oh8va).
- **Prod's edits are in the app database since 2026-12-07** (df-8x0m.23.14.11); its `data/edicao.db`
  is the copy of that moment, which nobody writes any more.
- Dev, CI and `finance_demo` stay on `data/edicao.db`: a fresh clone has no edits tables in an app
  database. They move when `data/edicao.db` goes (df-mqlg5). The `backup` job zips both files and fails without the one the edits are in (df-our8y).
- Tests: `ninho/financas/pipeline/tests/test_edicao.py::test_as_edicoes_estao_no_banco_do_app_so_quando_ele_tem_as_tabelas_delas`,
  `test_classify_script.py::test_com_as_tabelas_de_edicoes_no_banco_do_app_a_carga_e_a_classificacao_usam_ele`,
  `tests/ninho/test_edicoes.py::test_com_as_edicoes_no_banco_do_app_a_correcao_e_o_aplicar_passam_por_ele`
  (one file for the people and the edits, a correction, the apply, and `data/edicao.db` byte for byte
  as it was) and `::test_todo_script_do_pipeline_que_abre_as_edicoes_pergunta_onde_elas_estao`.

## Moving the edits (df-8x0m.23.14.10.2, 2026-12-07)

`python -m ninho financas migrar-edicoes` (`docs/commands.md`, "ninho house server"); when and in
which order it is run on prod, and what is checked around it, is
[migration-order.md](migration-order.md), "The data sub-step: the way back".

- **Forward** (`edicao.py::levar_para_o_banco_do_app`): the seven edits tables of `data/edicao.db`
  are copied into the app database, each person's version with them. `data/edicao.db` is attached
  read-only and stays byte for byte as it was. The tables are created in the app database in the
  same transaction as the copy, so `onde` starts answering the app database only with the edits
  already there. Refused, with nothing changed: a file that does not exist, an app database that
  already holds the edits (a second use never puts old edits over new ones), a `data/edicao.db`
  still from before people (the server migrates that one on its first open).
- **Back** (`--volta`, `edicao.py::trazer_do_banco_do_app`): the edits tables of the app database,
  with what was edited after the move, replace those of `data/edicao.db` (created when missing) and
  are dropped from the app database, in one transaction over the two files; `onde` answers
  `data/edicao.db` again. The other tables of the app database are not touched. Refused when the
  app database does not hold all seven tables, checked inside the transaction (two runs at once
  cannot empty `data/edicao.db`: a missing table is never read as "no rows"), and when a person's
  version in `data/edicao.db` is higher than in the app database: those tables are not the ones the
  forward took there (a server request that asked `onde` just before a way back creates them again,
  empty, when it opens the file). After it the forward direction can run again.
- **The server is stopped while the command runs, in either direction.** A request that asked `onde`
  before the commit writes to the file the edits just left; nothing in the command can see that.
  On prod the deploy starts the server by itself, so the run also waits for no deploy to be due
  (migration-order.md).
- The command goes through `ninho/financas/edicoes.py::mudar_de_arquivo`. Its app database (`--banco` or `NINHO_BANCO`) has to be the file the workspace's
  `banco_app` connection names, where the server and the pipeline look; otherwise the command
  refuses. On prod they are the same file; in the skeleton and in the tests they are not, unless
  the test puts the app database there.
- One transaction over two files is all-or-nothing after a crash only while neither file is in WAL
  mode (SQLite's rule for attached databases); the command refuses when either is.
- A database error in either file is refused as "um dos dois bancos", with SQLite's own message.
- It prints the rows of each table, never a value. Tests: `tests/ninho/test_migrar_edicoes.py`.

## Decision

Lucas, 2026-11-23 and 24: only the server writes what people type; an edit keeps going through the
"apply" job (about 3 s in prod), not merged at read time; the plan can change as the walking
skeleton shows what works. Not decided yet: nothing that blocks the skeleton.
