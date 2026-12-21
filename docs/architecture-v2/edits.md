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

A starting plan, not a frozen spec (see `README.md`). The finance edits are SQLite tables (in
which file: "Where the edits are" below): categories, rules that map a text pattern to a category, per-transaction
corrections, explanations of balance differences, and a version number. The house server writes
them; the pipeline scripts (`classify`, the balance check, the backup) open the same file directly. `classify` and the balance check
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
- A quality-gate rule refuses `sys.path` tricks to reach the rules: they are imported as a package
  (DF007, `docs/quality-gate.md`; df-8x0m.23.14.5).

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
  `test_pasta_que_nao_e_um_workspace_nao_ganha_banco`, `test_as_edicoes_sao_o_arquivo_da_conexao_banco_app_do_workspace`.
- no `sys.path` trick reaches the rules (the package `ninho.financas.regras` since df-8x0m.23.14.4):
  DF007, `tests/test_quality_gate.py::test_the_real_ninho_passes_df007` (df-8x0m.23.14.5).

Left for later: the seed of categories and rules is still written by the pipeline
(`carga_inicial_edicao`), so "one writer" holds for everything but that seed; moving it to the
server is df-8x0m.23.77.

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
- The pipeline's seed (`carga_inicial_edicao`) does not know people: it opens with
  no list, so a database before the owners is migrated to the placeholder owner `DONO_PROVISORIO`, and
  it writes as the only owner the database has, chosen inside the write's own transaction (`None` as
  the person: `_gravacao`), so a server adoption cannot fall between the choice and the write; with two
  it refuses (`Recusa`, "conflito"). The first server open with a list of exactly one person moves the
  placeholder's rows to her; her version becomes the two added plus 1 (above hers before, so never the
  one applied for her, and the merged edits are those of neither), so a database that got rows of both
  heals on that open and she sees that an apply is due. With more than one person with the module the refusal says the way out that
  exists: leave only one with the module (`python -m ninho pessoas modulos`) until the database is adopted.
  The seed of `finance_demo` (`carga_inicial`, and `semear_donos` for the synthetic accounts' owner) is
  written under the placeholder too, without raising its version (a seed is the starting point, not an
  edit); the adoption moves the placeholder's accounts (`contas_donos`) with its edits, so the
  dictionary and the accounts stay one person's. A seed alone has version 0; the plus 1 is what makes
  its adoption show pending, since the published tables still say the placeholder until the next apply
  (df-8x0m.23.6.8.26). The skeleton applies right after adopting (`scripts/dev/esqueleto.py`,
  df-8x0m.23.6.8.14), so it starts with nothing pending. With no placeholder row the open changes nothing (a test pins it: the adoption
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

- The table `contas_donos` (`account_uuid` the key, `pessoa`) holds one row per account the admin
  marked. An account without a row is of the person who connected the item that brought it
  (`financas_itens`, a removed item too; `ninho/financas/regras/itens.py::donos_das_contas`, df-qrc49.5), and
  nobody's when the table does not have that item: clearing a mark gives the account back to the item's person. It is created by the write open with the other
  tables, but is not part of the migration or the adoption (it was born with people), and owning an
  account does not make a person an owner of edits for `dono_unico`.
- Setting, changing or clearing a mark is an edit (`ninho/financas/regras/edicao.py::marcar_dono`): in one
  `BEGIN IMMEDIATE` transaction it writes the row and adds 1 to the version of the person who gets
  the account and of the one who loses it. For an account that had, or is left with, no mark, that person
  is the one who connected its item (`do_item`, which `ninho/financas/donos.py::marcar` gives it): she loses
  the account marked for someone else and gets it back when the mark goes (df-qrc49.5). Marking the person
  an account is already marked for writes nothing, and a mark that changes no owner (for the item's own
  person) is nobody's edit.
  Each person's `pendente` compares with her own row of `edicao_aplicada` (above), so whoever got or
  lost an account sees "edits not applied" until the next apply. The pipeline reads the table read-only and stamps each account's owner as the column
  `pessoa` ([published-tables.md](published-tables.md), "The owner of each row"; df-8x0m.23.6.8.4).
- The pipeline reads it through `ninho/financas/regras/itens.py::donos_das_contas` (`account_uuid -> pessoa`: the
  marks of `ninho/financas/regras/edicao.py::ler_donos` over the people of the items), which answers empty
  on a database that has neither table yet (the read-only open creates nothing).
- Routes, admin only (`ninho/servidor/dependencias.py::exigir_admin`, 403 for anyone else):
  `GET /api/admin/contas` answers `{"contas": [{account_uuid, nome, instituicao, tipo, pessoa_id, pessoa_do_item}], "pendente": bool}`,
  every account of the published `dim_account` with its owner's id or null and the person it goes back to when the mark is
  cleared (who connected its item, even a disconnected one; null when nobody did, df-qrc49.11), and `pendente` true while
  some mark differs from the `pessoa` the last run stamped on that account in `dim_account`
  (`leitura.py::donos_publicados`; df-8x0m.23.6.8.12): a mark not yet applied;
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
  writes them as `dim_investment.name`, before the bank's name; it runs in `finance_daily` and in `refazer` (before `classify`, which records as applied no version past the one
  `dim_accounts`, the first reader of the run, read: `curated.edicao_lida`; df-5exw.13), so an "apply" publishes an alias. With edits of
  two people it uses nobody's alias and goes on (until df-8x0m.23.6.8.13).
  The server's routes: `GET /api/financas/investimentos`, `PUT` and `DELETE /api/financas/investimentos/apelido`
  ([finanças](../caixas/casa.ninho.financasNinho.md); `tests/ninho/test_investimentos.py`).
- Tests: `ninho/financas/pipeline/tests/test_edicao.py`, `test_cleansed2curated_investments.py` (the alias before
  the bank's name, the reconnected holding, two people), `tests/ninho/test_edicoes.py::test_o_apelido_de_um_investimento_chega_ao_dim_pelo_aplicar`.

## The history of the edits (df-1jt6e, 2026-12-14)

From the study of similar apps (df-t5jto): who changed what, with the before and the after, only ever added to.

- The table `historico` (`id`, `pessoa`, `autor`, `quando`, `o_que`, `chave`, `antes`, `depois`) gets one row for each change
  of a category (`o_que` `categoria`, the key the subcategory), a correction (`correcao`, the transaction id) or the
  owner of an account (`dono`, the `account_uuid`), written in the same transaction as the change
  (`ninho/financas/regras/edicao.py::_registrar`). `pessoa` is whose edits changed; an owner change is a row for the
  person who loses the account and one for the one who gets it. `autor` is the id of who changed it: the person
  herself for her categories and corrections, the admin for an owner, null for the one-time command
  (`contas-sem-dono`). No foreign key: the row stays if the person leaves the house, and the screen says so.
  `antes` and `depois` are JSON objects, null when the thing did not exist or stopped existing; a write that changes
  nothing (the same values again) and a refused write leave no row. Renaming a category also moves the corrections
  that point to it, and only the category's row records that: no correction row is written for them.
- Who loses an account keeps the row that says so, with the account's published name: she is told it is no longer
  hers, and no transaction of it reaches her.
- Only added to: SQLite triggers refuse an `UPDATE` or a `DELETE` of a row (`_TABELAS`), and no route writes it. It is
  not an edit: it raises no version, makes nobody an owner of edits, and the adoption does not move it (the
  placeholder's rows stay the placeholder's).
- Not yet in it: the rules, the explanations, the aliases and the decisions (df-cudmq).
- The server's route `GET /api/financas/historico` (the person's, or the admin's `?pessoa=`) answers
  `{"historico": [...], "pessoas": {id: nome}, "contas": {account_uuid: nome}}`, the last two only for the ids the
  rows cite; the screen is the part "O que mudou" of the finance screens.
- Tests: `ninho/financas/pipeline/tests/test_historico.py` (each change with its before and after, the refusal of an
  `UPDATE` or `DELETE`, and a property: replaying the corrections' history gives what is saved),
  `tests/ninho/test_historico.py` (a category edit through the API records author, time, before and after; no
  route changes or deletes it; the owner change seen by both people).

## The decisions on the queue (df-5exw.9, 2026-12-13)

Lucas, 2026-12-12 (df-5exw, R4): the person decides whether an entry exists ("não é real", "são o mesmo")
in a queue; the decision is kept in the app, lasts, wins over the pipeline and follows the entry if its id changes.

- The table `decisoes` (`pessoa`, `transacao_id`, `decisao`, `mesmo_que`, `motivo_respondido`, `status_visto`,
  `valor_visto`, `decidido_em`; the key is `pessoa, transacao_id, motivo_respondido`) holds the answers to the
  cases of the queue. `decisao` is `nao_e_real`, `e_real` or `sao_o_mesmo`; only `sao_o_mesmo` names
  `mesmo_que`, the entry that stays. `motivo_respondido` is the reason of the case answered. An `e_real`
  protects only against that reason, so an entry in the queue under two reasons needs two, one per reason;
  saving one takes away a `nao_e_real` or `sao_o_mesmo` of the entry. `nao_e_real` and `sao_o_mesmo` are one
  per entry: saving one takes away everything the entry had. `status_visto` and `valor_visto` are the state
  the person saw (the mother's `estado_visto`, in two columns so the pipeline compares them without parsing;
  the status may be null, as raw only flags a null status as suspicious): if the entry changes, the decision
  stops holding. It was
  born with the prefix and with people, so it is outside the prefix rename and the migration, but it is an
  edit like the others: it adds 1 to the person's version, makes her an owner of edits and passes in the adoption.
- `ninho/financas/regras/edicao.py::salvar_decisao`, `::excluir_decisao` validate the shape (a decision
  outside the list, `sao_o_mesmo` without another entry or with itself, `mesmo_que` with another decision,
  an empty reason: `invalido`; undoing a case that has no answer: `ausente`). Whether the case is in
  the person's queue is the server's to check.
- The server (`ninho/financas/edicoes.py::decidir`) takes the case from the published
  `lancamentos_suspeitos`: the entry and the reason must be a row of the person's (else 404, another
  person's too), and its `status` and `amount` become the state seen. `mesmo_que` must be an entry of hers,
  classified or in her queue (same owner, so also of the same account; else 422).
- The pipeline reads it with `edicao.py::ler_decisoes` (a frame of `SCHEMA_DECISOES` of one person), empty
  on a database without the table yet. `raw2cleansed.py` reads every person's and `julgar()` applies them
  (df-5exw.10): an `e_real` protects against the reason of the saída whose `motivo_respondido` it names
  (`pendente_vencido`, `copia_na_fatura`).
- The server's routes: `GET /api/financas/decisoes`, `PUT` and `DELETE /api/financas/decisoes` (the id and
  the reason in the body; [finanças](../caixas/casa.ninho.financasNinho.md)).
- Tests: `ninho/financas/pipeline/tests/test_edicao.py` (`-k decis`), `tests/ninho/test_decisoes.py`.

## The split of an expense is not an edit (df-rzldh.2, 2026-12-14)

The table `financas_divisoes` (who paid, the transaction, `metade` or `tudo_do_outro`, the other person) lives in the
same file but is not one of these tables: the pipeline does not read it and no published number changes with it, so
it raises no version and needs no "apply"; it counts at once (Lucas, df-rzldh.1). "An edit goes through the apply"
(Decision, below) is about what the pipeline reads. The server makes and writes it (`ninho/financas/divisoes.py`);
routes and refusals: [finanças](../caixas/casa.ninho.financasNinho.md).

## Left to the implementer

Which database engine the app database is (SQLite with a single writer is enough to start), whether
the pipeline reads it directly or from a copy, the table and column names, and the package's name.
How the old `edicao.db` was carried over (done on 2026-12-07):
[migration-order.md](migration-order.md), "The data sub-step: the way back".

## As built (df-8x0m.23.13.3, 2026-11-24)

- The app database was then the SQLite file of the workspace's `edicao` connection
  (`data/edicao.db`); since df-mqlg5.1 it is the file of the `banco_app` connection ("Where the edits
  are" below). The server (`ninho/banco.py`) creates it and its tables; the pipeline opens it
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
  (`carga_inicial_edicao`, a task of `finance_demo`). Tests: `tests/ninho/test_edicoes.py`.

## Where the edits are (df-8x0m.23.14.10, df-mqlg5.1; 2026-12-07)

The finance edits are tables of the app database of the house, in prod, dev, CI and the demo.

- One name for the file: the workspace's `banco_app` connection (`../../ninho-dados/ninho.db`, outside
  the workspace like `extratos`; on prod, the file of `NINHO_BANCO`). The pipeline scripts (`classify`,
  `dim_accounts`, `transform`, the balance check, `dim_investments`, the seed and the backup) open
  `_connection_root("banco_app")`; the server reads the same entry (`ninho/banco.py::caminho`), so the
  two cannot name different files.
- In dev and in the tests the people's database (`NINHO_BANCO`) may be another file than the
  connection's: the server then keeps people in one and the edits in the other. A fresh clone gets
  the file from the demo's seed (`ninho/ninho-dados/ninho.db`, gitignored).
- How it got there: the tables lived in the workspace's `data/edicao.db`; the code first read
  whichever file held them (`edicao.onde`, df-8x0m.23.14.10.1), a command copied them on prod on
  2026-12-07 (`python -m ninho financas migrar-edicoes`, df-8x0m.23.14.10.2, run in
  df-8x0m.23.14.11), and then the choice, the command, its way back and the `edicao` connection
  were removed (df-mqlg5.1). Going back now means restoring a backup zip
  ([migration-order.md](migration-order.md)).
- **In the database every edits table is named `financas_<name>`** (`financas_categorias`,
  `financas_versao`, ...: `ninho/financas/regras/edicao.py::PREFIXO`, df-oh8va), the module's prefix that
  [server-modules.md](server-modules.md) asks for. The docs write the short name. A database from
  before the prefix is renamed by the write open (the server's, the seed's) in one transaction; the
  same table under both names is refused and nothing changes. Until then the read-only open of the
  pipeline refuses it (`edicao.py::abrir_leitura`) instead of reading "no edits" in silence; the leak
  guard reads the rules under either name (`scripts/leakguard_values.py::RULE_TABLES`).
  **Going back to a release from before the prefix needs the names put back first**
  (`ALTER TABLE financas_<name> RENAME TO <name>` for the seven, server stopped), or a backup restore:
  the old code finds no table it knows, creates seven empty ones and serves "no edits" with 200, and
  the new code then refuses the file with both names until someone merges them by hand. No row is lost. Tests: `ninho/financas/pipeline/tests/test_edicao.py::test_a_abertura_de_escrita_da_o_prefixo_as_tabelas_antigas_sem_perder_linha`,
  `::test_a_mesma_tabela_com_e_sem_o_prefixo_recusa_e_nada_muda`,
  `::test_a_leitura_recusa_um_banco_sem_o_prefixo_em_vez_de_ler_vazio`,
  `::test_um_banco_novo_so_tem_tabelas_com_o_prefixo_do_modulo`.
- Tests: `tests/ninho/test_edicoes.py::test_com_as_pessoas_e_as_edicoes_no_mesmo_arquivo_a_correcao_e_o_aplicar_passam_por_ele`
  (one file for the people and the edits, as on prod),
  `::test_todo_script_do_pipeline_que_abre_as_edicoes_as_acha_pela_conexao_banco_app` and
  `::test_as_edicoes_sao_o_arquivo_da_conexao_banco_app_do_workspace`.

## The mark "revisado" is not an edit (df-8ghce, 2026-12-14)

The table `financas_revisoes` (`pessoa`, `transacao_id`, `origem`, `revisado_em`; key `pessoa` + `transacao_id`) is in
the app database beside the edits tables but is not one: the server alone writes it (`PUT` and `DELETE
/api/financas/revisoes`, `ninho/financas/revisoes.py`) and the manual command `python -m ninho financas triagem`
(origin "triagem", same module), a write does not raise the person's version, asks no "apply" and
the pipeline never reads it. `origem` is "pessoa" (her own mark) or "triagem" (the manual command that checks a first
load). It is made by the first mark, like `financas_extratos_enviados`. Tests: `tests/ninho/test_revisoes.py`.

## The Pluggy items of the house (df-qrc49.2, 2026-12-19)

The table `financas_itens` (`numero`, `item_id`, `pessoa`, `estado`, `criado_em`, `conexao`) is the list of
bank connections the fetch goes through, in the place of the list the `.env` held
(`ninho/financas/regras/itens.py`). Lucas, 2026-12-19 (df-qrc49): a person connects a bank on a screen of
ninho, in her own name, and the list lives in the app database.

- One row per Pluggy item, with the person who connected it. `numero` is how the rest of the system knows
  the item (the screen, `raw.items`): never reused (`AUTOINCREMENT`). `item_id` and `conexao` (the id of the
  item's connection at Pluggy, which the person gives by pasting the link of its page, `itens.py::ligar`, df-qrc49.13) are real values: no message, log or answer a screen reads holds one (the one place `conexao` goes out is the redirect of `GET /api/financas/bancos/{numero}/pluggy`, to Pluggy's own page).
  The leak guard reads both from every row, whatever its state, and blocks them in a commit or a push
  (`scripts/leakguard_values.py::_item_ids`, df-qrc49.4).
- `estado`: `ativo` (fetched), `parado` (fetched, and the person knows it stopped updating) or `removido` (out of the fetch; the row stays, so the accounts it brought keep whose
  they were). `a_apagar`: 1 on a removed item still alive at Pluggy (below); the column is added by the first write to a table made before it.
- `itens.py::guardar`, `::trocar` (a reconnection: the new item in and the old one out in one transaction,
  since both in one fetch would be read as two accounts for good, df-plnmm), `::marcar_parado`, `::remover`,
  `::ler`. The server alone writes; the pipeline reads through `edicao.py::abrir_leitura`. The table is made
  by the first write, never by a read.
- Not an edit: a write raises nobody's version and asks no "apply".
- A person connects a bank through the server (df-qrc49.6, `ninho/financas/bancos.py::registrar`): the
  screen hands the id of the item Pluggy Connect created, and the server asks Pluggy before keeping it. The
  item must be of Meu Pluggy, carry the person's id as `clientUserId` (the tag of the connect token) and
  already list its accounts (one with none could not be compared: refused as too early, to be asked again).
  Its accounts are compared with those of every item in the fetch, asked to Pluggy at that moment and not
  read from the published tables, which may be a day old. Accounts of an item of the same person: a
  reconnection (`itens.py::trocar`, and the old item is deleted at Pluggy). An item of the same person that Pluggy
  no longer has lists nothing to compare: it is recognized by the accounts it had in the published `dim_account`, by
  kind and last 4 digits (`ninho/financas/regras/contas.py`, df-26imq), and swapped the same way; never one still
  alive at Pluggy nor another person's, since 4 digits are too little to delete or refuse on. The bank is not compared: another bank of hers with the same
  kind and digits would only take out an item that brought nothing any more, and what it had published stays. Accounts of another person's item:
  refused, and the new item deleted at Pluggy. The same item of the same person again answers its number,
  also when the two requests come at once (the second to write reads what the first kept). An old item
  Pluggy failed to delete stays `removido` here and alive there, logged by its number and marked in its row
  (`a_apagar`, `itens.py::dever_apagar`); the next connection or disconnection of anyone tries it again
  (`bancos.py::apagar_pendentes`, df-qrc49.15), and the mark leaves when Pluggy deleted it or no longer has it.
  Nothing tries on its own between those. The refused item of another person's accounts is never a row: a failed
  delete of it is only logged.
- The person who connected an item marks it as stopped or disconnects it (df-qrc49.7, `bancos.py::parar`,
  `::desconectar`), nobody else, the admin included. Disconnecting deletes the item at Pluggy first and marks the
  row `removido` after: a failure of Pluggy leaves the row as it was. How each connection is comes from the published
  `dim_item`, by `numero` (`published-tables.md`, "What crosses"), never from the item's id.
- The fetch walks the rows that are not `removido`, in the order of `numero`, and `raw.items` names each by
  its `numero` (`scripts/functions/functions.py::pluggy_items`, `scripts/landing/landing2raw.py`, df-qrc49.3); partitions
  written before that carry the position in the list the `.env` held until df-qrc49.12. With no such row the
  fetch asks Pluggy nothing.
- Tests: `tests/ninho/test_itens.py`; the fetch, `ninho/financas/pipeline/tests/test_landing2raw_fake_pluggy.py`.

## Decision

Lucas, 2026-11-23 and 24: only the server writes what people type; an edit keeps going through the
"apply" job (about 3 s in prod), not merged at read time; the plan can change as the walking
skeleton shows what works. Not decided yet: nothing that blocks the skeleton.
