---
topic: "Finanças"
read_when: "When changing what the /api/financas routes do: reading the published transactions, the category corrections, the pending-edit check or the apply job"
code:
  - ninho/banco.py
  - ninho/financas
status: pronto
---

# Finanças

The finance module of ninho: reads the tables the GetFinance pipeline publishes, writes the
corrections of one transaction's category, and asks the engine to apply them. Its routes are the
router `ninho/financas/rotas.py` (`/api/financas`, and `/api/admin/contas` for the admin), which the
[núcleo](casa.ninho.servidor.md) mounts behind the login and the module check; it reads `NINHO_WORKSPACE` and answers
503 when that folder has no `workspace.yaml` (`rotas.py::workspace_do_ambiente`). The lake, the notices and the
edits are found in the workspace's state folder, `NINHO_FINANCAS_ESTADO` or, unset, the workspace
itself: `connections.yaml` is read from the workspace and its paths joined to the state folder
(`ninho/financas/pastas.py`, df-8x0m.23.14.13.5). With the variable set, the finance routes answer 503
when that folder is missing or its `banco_app` is not the file of `NINHO_BANCO`, so a state folder at
another depth never gets an empty edits database (`rotas.py::_confere_estado`).

## What it does, and what not

- Answers each person her own rows (df-8x0m.23.6.8.8; [published-tables.md](../architecture-v2/published-tables.md),
  "Routes of the house server"): every read of the lake filters on the column `pessoa` inside the Delta scan
  (`ninho/financas/leitura.py::_de`). On the reading routes (`/transacoes`, `/meses`, `/resumo`, `/conferencia`,
  `/investimentos`, `/edicoes`) `?pessoa=<id>` is for the admin only, who then receives that person's answer, and
  `?pessoa=sem-dono` gives him the rows nobody owns; anyone else asking for another person's gets 403
  (`ninho/financas/rotas.py::_de_quem`, `::SEM_DONO`). Writes are always the logged person's, on her own rows;
  a write with `?pessoa=` of anyone else is 403 (`rotas.py::_propria`). A statement PDF is accepted only for an
  account of hers (the admin: also one nobody owns), found in `dim_account` by `pluggy_account_id`; another person's is
  refused like an account that matches nothing, and without the owners published every upload is 503.
- Reads the person's transactions of every month from `fact_transaction_classified` in `<workspace>/data/curated`
  (df-65be2: about 300 bytes each, so the screen gets them all in one answer), only the columns in `COLUNAS`, plus
  `"banco"`, the `institution` of the account in `dim_account` (null for an account the table does not have), and
  `"revisado": bool` on each item: whether the person whose rows these are has the mark "revisado" on it
  (`ninho/financas/leitura.py::transacoes`, `revisoes.py::lidos`; always false for `?pessoa=sem-dono`).
- Builds the summary of a month, or with `?ate=AAAA-MM` of the months from `mes` to `ate` (df-ynlyt: what came in, went out and was left and each category add up over the months; cash, invested and next card bill are balances, so they are the ones of `ate`; an `ate` before `mes` is 422) (`GET /api/financas/resumo`), from `report_saude`, `report_saude_categoria`, `report_liquidity`, `report_investimentos`, `report_cartao` and the cash lines of `fact_transaction_classified`, doing the sums the screen would otherwise do (a bar's `largura` never goes below 0; categories of equal value come in reading order, accents and case aside; `na_conta_corrigido` says the cash counts a calculated balance, false on a `report_liquidity` from before that column, df-27rx1; `na_conta_nao_fecha` the same for a balance that does not close and was not corrected, df-19vnu) (`ninho/financas/leitura.py::resumo`, `::_alfabetica`).
- Reads the logged person's corrections, categories and edits version, and compares it with the version of
  hers the pipeline last applied (her row of `edicao_aplicada`, df-8x0m.23.6.8.5) to say whether an edit is pending
  (`ninho/financas/edicoes.py::ler`, `leitura.py::versao_aplicada`).
- Writes and undoes a correction of the logged person (her own version goes up, nobody else's); a transaction that was never published,
  or is another person's, is refused with 404 (`edicoes.py::corrigir`, `::desfazer`, `leitura.py::existe`).
- Writes and takes off the mark "revisado" of one or several transactions of the logged person (`PUT` and `DELETE
  /api/financas/revisoes`, body `{"transacao_ids": [...]}`, 204; ids in the body, never in the path). It is not an edit: the
  rows are in `financas_revisoes` of the app database (`pessoa`, `transacao_id`, `origem` "pessoa" or "triagem",
  `revisado_em`), made by the first mark and never by a read, so the edits version does not move, nothing waits for
  "apply" and the pipeline does not read it. Marking again keeps the row. A transaction that is not hers or was never
  published is 404 and none of the list is changed; an empty list, a missing field or a non-text id is the fixed 422 that
  does not say the body back; `?pessoa=` of anyone else, the admin included, is 403
  (`ninho/financas/revisoes.py::marcar`, `::desmarcar`, `::revisados`; `rotas.py::revisar`, `::desrevisar`).
- Has no route that counts or lists the not-reviewed (df-uyqru, Lucas on 2026-12-19: the screen only filters
  `revisado` over the rows of `/transacoes`). A mark whose id is no longer published shows nowhere and is not deleted.
  The read of the marks opens the app database read-only and, with no file or no table, nobody reviewed anything: it
  never creates either (`revisoes.py::lidos`; `rotas.py::transacoes`; `tests/ninho/test_revisoes.py`).
- Triages a load by command, not by route: `python -m ninho financas triagem <nome> --relatorio <arquivo>` marks as
  reviewed, with `origem` "triagem", every published transaction of that person (one read, `leitura.py::para_triagem`,
  and her suspects, `::lancamentos_suspeitos`) that falls in none of the criteria below, and leaves the rest with no
  mark (df-8ghce.3, approved by Lucas). Left in the queue: (A) `subcategoria` "(sem categoria)"; (B) a `subcategoria`
  that is not in her dictionary (`financas_categorias`, compared as the classifier's join does: the text as it is, with
  no case, accent or blank folding) and is not neutral (Investimentos, Aplicação automática, Transferência, Pagamento
  cartão), that is, the category the bank sent went straight through; (C) the id is in `lancamentos_suspeitos`. The
  pipeline does not publish which path classified a row, so a rule that classifies wrongly passes, and a bank
  category that happens to equal one of her dictionary passes. A mark of any `origem` is never touched and none is
  taken off: running again marks only what now passes. It is not an edit (the edits version stays). It prints counts
  only (marked now, already marked, left in the queue, by criterion), never an id, a description or an amount; the
  detail goes to the report, which holds real values, so a `--relatorio` inside a git repository (some folder above it
  has a `.git`) is refused before anything is read or written
  (`revisoes.py::ler_do_lago`, `::triar`, `::relatorio`; `__main__.py::_triagem`). A table the pipeline has not published (`fact_transaction_classified` or `lancamentos_suspeitos`) refuses the command before any database is opened; the report file is opened for writing (an existing one is overwritten) before any mark is made.
- Asks for the fetch from a screen (df-7p0bm.3): `POST /api/financas/coleta` with `{"origem": "tela"}` (the Finanças
  screen opening) or `{"origem": "banco"}` (the Atualizar agora of a bank on the Bancos screen) asks for the job `coleta`
  (`aplicar.py::JOB_COLETA`: the daily only when Pluggy has something new, `docs/caixas/casa.pipeline.landing.md`) with
  `--if-busy refuse`, never queued. 202 with `run_id`, the run the screen follows by `GET /api/financas/aplicar/{run_id}`
  (null when there is none), and `motivo`: null, a run started now (the engine's answer); `recente`, from the screen
  only, when a fetch run started here less than `PISO_DA_TELA` (10 minutes) ago, since each check asks Pluggy and starts
  the engine: nothing is asked, `run_id` is that run and `ultima` when it started; `ocupado`, another run holds the
  workspace and nothing is queued (the fetch enters the next one): `run_id` is the holder when it is a fetch
  (`coleta` or `finance_daily`), else null. The button has no floor, and its runs and a new bank's count for the
  screen's. The time and the run live in the server's memory: a restart costs one check more
  (`rotas.py::pedir_coleta`, `aplicar.py::coletar_pela_tela`, `::coletar`). 422 an unknown `origem`, 502 when the
  engine fails.
- Asks for the job `refazer` (the daily job without the fetch; df-5exw.13) with `dataforge run --detach --if-busy refuse`, and
  without the option when the run that holds the workspace does not give the same (below), and follows it with
  `run-state --wait` (`ninho/financas/aplicar.py::pedir`, `::andamento`).
- Keeps the PDF of a bank statement the logged person sends (`POST /api/financas/extratos?nome=<file name>.pdf` or `.ofx`,
  the raw body, `Content-Type: application/pdf`; no multipart, which is not a dependency) in `extratos` beside the app
  database, then asks for the apply's job `refazer`, which reads the statements folder again (`ninho/financas/extratos.py::guardar`, `rotas.py::_pedido`, `aplicar.py::pedir`).
  A PDF sent while a run goes gets a run queued behind it, never that run, which may have read the folder already
  (df-5exw.20; the rule: below).
  The answer has `execucao`, the run to follow at `GET /api/financas/extratos/<run id>`; when the engine cannot be asked
  the PDF stays and the answer is 502, and `POST /api/financas/extratos/job` asks again. Refusals: 413 over 20 MB (the
  declared length first, then what arrives), 415 not `application/pdf` (a name ending in `.ofx` is an OFX statement,
  read with `extrato.py::ler_ofx`, and its type is `application/x-ofx`: `ninho/financas/extratos.py::TIPOS`, df-maqba.2), 422 a name that is not a plain `.pdf` or `.ofx` file
  name (no device name such as `con.x.pdf`, ASCII only), content that does not start `%PDF-` and end `%%EOF`,
  that does not read, a layout the pipeline's reader does not know, or an account that does not match exactly one of her (for the admin, also nobody's) BANK
  account of `cleansed.accounts`, 409 same bytes under any name, a name already taken or the same period of the same
  account already sent (the texts never say who sent it), 502 (the PDF stays, the text says so) when the engine
  does not answer. The upload reads the statement with the pipeline's own reader, imported from the package the
  `transform_extrato` task imports (`ninho/financas/conferencias/extrato.py::ler`), and refuses before the folder or any
  file exists: a PDF the job cannot read would be left out of every later run, with a data notice, until someone moves it. The blocking work (reading, writing, the
  engine) runs off the event loop. Who sent each file, its period and its account are a row of
  `financas_extratos_enviados` in the app database (made by the first upload, never by a list), not a mark in the
  folder, so the pipeline reads the folder as before; `GET /api/financas/extratos` lists only the files of the
  person logged in (df-7m4yx). Files put in the folder by hand belong to nobody and are not listed.
- Never writes to the lake (`leitura.py:1-7`) and never imports `dataforge` (`aplicar.py:4-7`).
- Creates, changes and deletes the logged person's categories and classification rules
  (`edicoes.py::salvar_categoria`, `::excluir_categoria`, `::salvar_regra`, `::excluir_regra`; routes
  `POST`, `PUT` and `DELETE` on `/api/financas/categorias` and `/api/financas/regras`), with the
  workspace's own refusals; saving a rule answers its effect on the published `fact_transaction` (null
  without it; only her rows of it; `edicoes.py::efeito_da_regra`).
- Answers the balance check (`GET /api/financas/conferencia`): the published `conferencia_saldo` (intervals by account) and
  `lancamentos_suspeitos` (suspect entries) whole, dates and instants as ISO text, and the logged person's
  explanations of differences. A table the pipeline has not published comes as null, so the screen says which one is
  missing. Only the rows of the person's accounts. Writes and undoes the
  person's explanation of a difference (`PUT` and `DELETE` on `/api/financas/explicacoes`, with `conta` and `ate`, the end of the interval, in the body: never in the path, which the access log keeps, df-zso0z;
  `edicoes.py::explicar`, `::desfazer_explicacao`): it takes the difference the interval has now in the published table,
  and refuses (422) an interval that does not exist, one that already closes, an end that is not an instant or an empty
  reason; an interval of another person's account is "not found" (422) too; undoing what is not marked is 404. The explanation shows in `conferencia_saldo` only after the next "apply".
- Answers what changed in the person's edits (`GET /api/financas/historico`, the admin's `?pessoa=` too; 422 for the rows
  nobody owns; `rotas.py::historico`, `edicoes.py::historico`; df-1jt6e): every change of a category, a correction or an
  account's owner, newest first, with the author's id, the time, the before and the after, and the names of the people
  and of the published accounts the rows cite. No route changes or deletes a row; an owner change records the admin
  who made it (`rotas.py::marcar_dono` passes her to `donos.py::marcar`). The contract: [edits](../architecture-v2/edits.md),
  "The history of the edits".
- Keeps the logged person's decisions on the cases of her queue (`GET`, `PUT` and `DELETE` on
  `/api/financas/decisoes`; `edicoes.py::decisoes`, `::decidir`, `::desfazer_decisao`, `leitura.py::caso_da_fila`,
  `::lancamento_de`; df-5exw.9). `PUT` takes `{"transacao_id", "decisao", "motivo", "mesmo_que"}`: `decisao` is
  `nao_e_real`, `e_real` or `sao_o_mesmo` (only this one with `mesmo_que`, the entry that stays), `motivo` the reason
  the entry is in the published `lancamentos_suspeitos`; the server records that row's `status` and `amount` as the
  state she saw and answers the record. An `e_real` is one per reason; `nao_e_real` and `sao_o_mesmo` are one per
  entry and replace what it had. `DELETE` takes `{"transacao_id", "motivo"}` and undoes that one answer. The `GET` answers `{"decisoes": [...]}` (none for the rows nobody owns). It is
  an edit of hers: her version goes up. Refusals: 404 a case not in her queue (another person's too) or, on
  `DELETE`, a case with no answer of hers; 422 a decision outside the list, a `mesmo_que` that is not an entry of
  hers, and a fixed 422 that does not say the body back; 503 naming the published table that is missing.
- Keeps the split of an expense between two people of the house (`PUT` and `DELETE /api/financas/divisoes`;
  `ninho/financas/divisoes.py::dividir`, `::desfazer`, `leitura.py::valor`; df-rzldh.2). Who paid is the owner of the
  account, so only she marks it: `PUT` takes `{"transacao_id", "modo", "outra_pessoa"}`, `modo` `metade` (half is the
  other's) or `tudo_do_outro` (all of it), and replaces the split it had; `DELETE` takes `{"transacao_id"}` and makes it
  hers alone again. A row of `financas_divisoes` in the app database, made on first use. It is data of ninho only, not
  an edit: the pipeline does not read it, no version goes up and it counts at once, with no "apply" (Lucas, df-rzldh.1).
  Refusals: 404 a transaction she did not publish (another person's is the same bytes as one that does not exist) or,
  on `DELETE`, one she has not split; 422 an income, an `outra_pessoa` who is herself, does not exist or has no
  finances, and a fixed 422 that does not say the body back; 503 while `fact_transaction_classified` is not published.
- Answers the splits the person logged in is in, as who paid or as the other (`GET /api/financas/divisoes`,
  `{"saldos": [{"deve", "a", "valor"}], "transacoes": [{"data", "descricao", "valor", "parte", "pagou"}]}`, newest first;
  `transacao_id` only on the payer's lines; `ninho/financas/divisoes.py::ver`, `leitura.py::divididas`; df-rzldh.3). The
  published rows are read by (payer, id), whoever owns them, so a split whose id left the table or whose account
  changed owner counts for nobody. What the other person sees and why: [people-and-visibility.md](../architecture-v2/people-and-visibility.md),
  "The first finance data both people see". Only her own, the admin's too (`?pessoa=` of another is 403); no table
  yet is no split, and the read never creates it; with a split, 503 while `fact_transaction_classified` is not published.
- Answers what the pipeline left pending (`GET /api/financas/avisos`, `{"avisos": [...], "ultima_rodada_boa": ...}`): the lines of
  `data/avisos/pendentes.jsonl` of the workspace, found by its `avisos` connection
  (`ninho/financas/avisos.py::pendentes`, `::caminho`; the file: [validation](casa.pipeline.validation.md), "The
  pending notices file"). Only `kind`, `key`, `check`, `rule`, `tasks`, `date` (text) and `count` (a whole number) leave
  the server; a line without `kind` and `key`, or that is not JSON, is left out (`avisos.py::_aviso`). No file
  yet, or nothing pending, is an empty list. The server never writes or clears the file: the pipeline does.
  `ultima_rodada_boa` is the instant the pipeline's last good run ended, read from
  `ultima_rodada_boa.json` beside that file (`avisos.py::ultima_rodada_boa`; df-8x0m.23.69): ISO text with
  its time zone, or null when there is no file or it does not hold such an instant. The server does not
  judge the age: the screen does.
  Beside it, the backup job's `backup.json` (`avisos.py::backup`, df-fghwr): read here for the admin's
  `GET /api/admin/saude` ([Núcleo do servidor](casa.ninho.servidor.md)), not for a finance route.
- Connects a bank of the logged person (df-qrc49.6; `ninho/financas/pluggy.py`, the server's own client of Pluggy, and
  `ninho/financas/bancos.py::registrar`). `POST /api/financas/bancos/token` (body `{"retorno"}`, optional) answers
  `{"connect_token"}`, the token the screen opens Pluggy Connect with: tagged with her id (`clientUserId`), never with
  `avoidDuplicates` (Pluggy then refuses every new Meu Pluggy item while the app has one). `retorno` is where the bank's
  login comes back to on a phone (`oauthRedirectUri`): an HTTPS address of the screen itself, checked against the
  request's `Origin`, 422 otherwise. `POST /api/financas/bancos` (body `{"item_id"}`, a UUID, never in the path) keeps the item
  Connect created and answers `{"numero", "trocou", "coleta"}`; on a phone the id comes in the address of the return
  (`?itemId=`) and, with the first tab still open, again from the widget, so the same item of the same person
  answers its number again. What the server checks at Pluggy before keeping it, and the reconnection: `edits.md`, "The Pluggy
  items of the house". The item may still be updating. Refusals: 404 an item Pluggy does not have as hers (another
  person's answers the same, kept here or not), 422 one that is not of Meu Pluggy or an id that is not a UUID, 409 an account
  another person of the house connected (the new item is deleted at Pluggy) or an item she disconnected, 425 while the item
  lists no account yet (the screen asks again). 502 when Pluggy fails (the answer says
  the call and the status, never a key, an id or a body), 503 without `CLIENT_ID` and `CLIENT_SECRET` in the `.env` of
  the state folder or without the app database. Not an edit and no "apply".
- Fetches a bank right after it is connected (df-qrc49.8; `rotas.py::_coleta`, `bancos.py::pronto`, `aplicar.py::coletar`). Once an
  item is kept, the server waits for it to have its data at Pluggy (status `UPDATED`; right after the login it is
  `UPDATING` for some seconds, asked again every 2 s for up to 20 s, outside the lock of the apply) and asks the engine
  for the job `coleta` with `--if-busy refuse` (`coletar(workspace, job)` asks any fetch job that way; `coleta` fetches
  since the bank is new to `raw.items`, df-7p0bm.3). `coleta` in the
  answer is `{"run_id"}`, a run the screen follows by `GET /api/financas/aplicar/{run_id}`, or `"depois"`: another run
  holds the workspace (nothing is queued; Lucas, 2026-12-19), the item did not get ready in time or its login failed, or
  Pluggy or the engine failed (logged with the bank's number). The bank is kept in every case and enters the next fetch.
  Only an item kept now asks for a run: one the table already had (the phone hands the id twice; a page reloaded with
  the id in its address) answers the run of its registration, which the server remembers until it restarts, else
  `"depois"`, and never starts another.
- Lists the bank connections and lets the person stop or disconnect one (df-qrc49.7; `ninho/financas/bancos.py::listar`,
  `::parar`, `::desconectar`). `GET /api/financas/bancos` answers `{"bancos", "atencao"}`: her connections in the fetch
  (every person's for the admin), each with `numero`, `pessoa_id`, `banco` (the institution of its accounts), `estado`,
  `parado_aceito`, `atualizado_em` and `contas` (`account_uuid`, `nome`, the owner now as `pessoa_id`), never an id of
  Pluggy. The state comes from the published `dim_item` and the accounts from `dim_account`
  (`leitura.py::itens_coletados`, `::contas_por_item`), so it is the latest run's and Pluggy is not asked: `esperando`
  (no fetch saw it yet, or it had brought no data when one did), `reconectar` (Pluggy says the login failed, or no longer has the item), `sem_atualizar` (nothing for more than 7 days),
  `parado` (the same, and the person said she knows), `atualizado`. `atencao` is true when one of her own is
  `sem_atualizar` or `reconectar`. `PUT /api/financas/bancos/{numero}/parado` (body `{"parado"}`) marks or unmarks it;
  the item stays in the fetch and the pipeline's notice goes quiet. `DELETE /api/financas/bancos/{numero}` deletes the
  item at Pluggy and only then marks it `removido` (one Pluggy no longer has is removed the same way; 502 leaves it as
  it was); what the raw holds stays. Both answer 204, and 404 for a connection that is not hers, checked before
  anything is asked of Pluggy, the admin's too: he reads every connection and changes only his own.
- Takes the person to where she refreshes a bank by hand (df-qrc49.13; `ninho/financas/bancos.py::ligar`, `::pagina`):
  Pluggy refuses the refresh of a Meu Pluggy item through the API, so it is done on the connection's page at Meu
  Pluggy. `PUT /api/financas/bancos/{numero}/conexao` (body `{"link"}`) keeps the link of that page, which the person
  pastes once: only its id is kept, in `financas_itens.conexao`, and `null` or blank forgets it (204; 422 for what is
  not `https://passport.pluggy.ai/connections/<id>`). `GET /api/financas/bancos/{numero}/pluggy` answers 303 to that
  page, or to Meu Pluggy's own start while no link was given; the screen opens it in another tab and never reads it, so
  the id is in no answer the screen reads, and in no log. Each connection of the list says `link` (whether one is
  kept). Both are of who connected the bank only (404 otherwise). The data comes in through
  `POST /api/financas/coleta` with `"origem": "banco"`, which the screen asks while it waits.
- Lists the person's active holdings the pipeline published (`report_investimentos_holdings`) and keeps the alias the logged person
  gives one (`GET /api/financas/investimentos`, `PUT` and `DELETE /api/financas/investimentos/apelido`;
  `ninho/financas/investimentos.py::listar`, `::apelidar`, `::tirar_apelido`, `leitura.py::holdings_ativos`; df-jppv.5).
  The list answers `{"holdings": [{holding_uuid, nome, apelido, instituicao, subtipo, vencimento, valor}], "investido"}`:
  only the active ones, those that count in the Investido and are worth more than zero (the bank keeps sending a fully
  withdrawn holding, worth 0; df-5tb8h), larger value first; `nome` is the published name, `apelido` the one she
  saved (applied or not) or null; `investido` is their sum, the same number as the summary's. The alias goes in the body (`{"holding_uuid", "apelido"}`; the `DELETE` takes
  `{"holding_uuid"}`), never in the path. It is an edit of hers: her version goes up and an "apply" publishes it as
  the holding's name. Refusals: 404 a holding that is not an active one of hers or, on `DELETE`, one with no alias of hers; 422
  an empty alias or one over 80 characters, and a fixed 422 that does not say the body back when a field is missing;
  503 while the table is not published.
- Lists every published account (`dim_account`) with its owner and sets, changes or clears the owner, for the admin
  only (`GET /api/admin/contas`, `PUT /api/admin/contas` with `{"account_uuid": ..., "pessoa_id": <id> | null}`, the account in the body so it never reaches the access log;
  `ninho/financas/donos.py::listar`, `::marcar`, `leitura.py::contas_publicadas`; the owner listed is the mark, else the
  person who connected the item that brought the account, `leitura.py::itens_das_contas`, df-qrc49.5, also given by itself
  as `pessoa_do_item`, df-qrc49.11; the list says
  `pendente` while that owner differs from the one published in `dim_account`, `leitura.py::donos_publicados`). A mark is an edit of the person who
  gets the account and of the one who loses it (the item's person, when the account had or is left with no mark):
  their versions go up and an apply publishes it. `pessoa_id: null` takes the mark away, and the `PUT` answers the
  owner the account has now. The one-time
  `python -m ninho financas contas-sem-dono <nome>` gives her every account nobody owns, never one that is someone's
  by its item (`donos.py::marcar_sem_dono`).
  After the apply the account's rows are in the new owner's answers, not the old one's (df-8x0m.23.6.8.8).

## Rules and invariants

- Every write goes through the workspace's `edicao` rules (what a write does there:
  [regras](casa.pipeline.regras.md)); a refusal keeps its reason (`invalido`, `conflito`,
  `ausente`) and the route maps it to 422, 409, 404 (`ninho/financas/rotas.py::_STATUS`, `::_recusada`).
- The edits file is told by the workspace's `connections.yaml`: the `banco_app` entry, the app
  database ([edits](../architecture-v2/edits.md), "Where the edits are"). The same entry the pipeline
  reads, so the two can never name different files (`ninho/banco.py::caminho`).
- Delta reads run on a pool of long-lived threads (`ninho/financas/leitura.py::_POOL`, `::_ler`): on Windows a Delta
  read on a thread that then ends crashes the process later (df-5lk8). `_ler` is the only read of the lake in ninho, each call
  naming a published table by a constant of `leitura.py` (quality-gate rule DF006, df-8x0m.23.45.3).
- An apply or an upload never runs what the run going already gives (df-8x0m.23.57, df-6p3iu): when the run that
  holds the workspace is a `refazer` asked at least a second after the last edit (`edicoes.py::editado_em`, whole
  seconds) and the last statement (`extratos.py::enviado_em`), it reads them all, and the request answers that run.
  Else (a `refazer` asked before the change, or a job that fetches, `coleta` or the daily, whose tasks stop at a failed fetch) the request waits
  in the engine's queue and starts when that run ends. While the run asked last has not started (`pending`,
  `waiting`), the next request answers it: a lost answer or a second tab never makes a queue of its own
  (`ninho/financas/aplicar.py::pedir`, `::_em_curso_que_basta`, `ninho/financas/rotas.py::_pedido`).
- An engine that does not answer as the contract says is 502; the reason goes to the server log,
  not the screen, since it may carry paths (`ninho/financas/aplicar.py::SemMotor`, `ninho/financas/rotas.py::_sem_motor`).
- A missing published table is 503 naming it, not an empty list (`ninho/financas/leitura.py::TabelaAusente`, `ninho/financas/rotas.py::transacoes`, `::resumo`).

## How to run and test

Run and route shapes: `docs/commands.md`, "ninho house server".

```bash
pytest tests/ninho/test_leitura.py tests/ninho/test_edicoes.py tests/ninho/test_aplicar.py tests/ninho/test_donos.py tests/ninho/test_avisos.py tests/ninho/test_investimentos.py tests/ninho/test_por_pessoa.py tests/ninho/test_divisoes.py
```

`test_leitura.py` runs `finance_demo` on a scratch copy of the workspace (synthetic data), then, after ana adopts
the demo, the apply's job `refazer`, so every row is hers (`tests/ninho/conftest.py::montar_demo`, fixed ids in `IDS`).
`test_por_pessoa.py` adds copies of her rows for beto and for nobody.

## Known traps

- The folder `extratos` is made by the first upload (its parent, the app database's, must exist), or by the pipeline's first statement from the mailbox ([Caixa de e-mail](email.md)); a list never makes it.
  A PDF is written to a temporary `.subindo-*.parcial` of the same folder and linked to its name, so the job never reads
  half a PDF; an upload that died leaves its temporary until the next upload deletes the ones over an hour old
  (`extratos.py::_gravar`, `::_limpar_parciais`).

- The run asked last lives in the server's memory (`aplicar.py::_PEDIDA`) and covers only the runs the server asked:
  after a restart, or with a `refazer` asked by hand also waiting, a request queues one more run behind them, which
  only costs one more run of the pipeline.
- The rules and the checks are packages the server imports (`ninho.financas.regras`,
  `ninho.financas.conferencias`; df-8x0m.23.14.4), the same ones the pipeline's tasks import: a change
  there reaches the server with the next deploy, as any of its code.
- The engine's home is `NINHO_DATAFORGE_HOME` when set, and the apply then asks by the name the
  workspace's `workspace.yaml` gives, which must be the name the engine's registry (df-7cyk) holds
  it under; unset, the default layout: the home two folders above the workspace and the name its
  folder's, as on prod (`ninho/financas/aplicar.py::_motor`, df-8x0m.23.14.1).
- `NINHO_DATAFORGE` overrides which `dataforge` runs; else the one next to this Python
  (`ninho/financas/aplicar.py::_comando`).
- Sonar S6350 flags the `subprocess.run` of `_chamar` (`ninho/financas/aplicar.py::_chamar`) as command injection;
  the workspace's name comes from `NINHO_WORKSPACE` or its `workspace.yaml`, not the request, so it is marked a false positive
  (PR #199).
- The edits have an owner, the person's id: the routes pass the person logged in and the ids of the people with
  the module, with which the first open migrates a database from before the owners; more than one such
  person refuses with 409 ([edits.md](../architecture-v2/edits.md), "Edits per person").
- ninho creates the edits file when it is missing, folder, file and schema, even on a
  `GET /api/financas/edicoes`: `ninho/banco.py::aberto` calls `edicao.abrir`
  (`ninho/financas/regras/edicao.py::abrir`; `ninho/financas/edicoes.py::ler`). In dev or a test whose
  workspace has no `../../ninho-dados`, that creates the folder outside the workspace; on prod it is the
  folder of `NINHO_BANCO`, whose absence already answers 503 ([ninho.db](casa.bancoNinho.md)).
- `ninho/banco.py` opens the file of the workspace's `banco_app` connection, `ninho/servidor/banco.py`
  the one of `NINHO_BANCO`: the same file on prod, not necessarily in dev ([ninho.db](casa.bancoNinho.md)).

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| [Núcleo](casa.ninho.servidor.md) → here: answers `/api/financas` for module `financas` | `docs/architecture-v2/server-modules.md` |
| Here → DataForge CLI: `run --detach [--if-busy refuse]`, `run-state --wait` | `docs/architecture-v2/engine-interface.md` |
| Here → lake: reads `fact_transaction_classified`, the `report_*` of the summary, `report_investimentos_holdings`, `edicao_aplicada`, `dim_account`, `dim_item` | `docs/architecture-v2/published-tables.md` |
| Here → the edits tables of the app database: reads and writes corrections and the owner of each account | `docs/architecture-v2/edits.md` |
| Here → its own tables of the app database: `financas_extratos_enviados`, `financas_divisoes`, `financas_itens` (the Pluggy items, `ninho/financas/bancos.py`; `edits.md`, "The Pluggy items of the house") | `docs/architecture-v2/server-modules.md` |
| Here → the rules and checks the pipeline also imports (`ninho/financas/regras`, `ninho/financas/conferencias`) | `docs/architecture-v2/edits.md`; [regras](casa.pipeline.regras.md) |
| Here → workspace files: `connections.yaml` | none written; `ninho/banco.py::caminho`, `ninho/financas/avisos.py::caminho` |
| Here → the pending notices file: reads it | [operations.md](../architecture-v2/operations.md), "Notice of a failure"; [validation](casa.pipeline.validation.md) |

## Target

Same box as `casaAlvo.servidorAlvo.financasNinhoAlvo`. Planned: the only writer of the edits (the PC app
was deleted, df-8x0m.23.61); reads published tables through domain
routes (df-8x0m.23.45); imports the rules as a package and creates the edits tables and seed from
its own package, not the workspace's, and `NINHO_WORKSPACE` changes when the workspace moves to `ninho/financas` (df-8x0m.23.14); asks the job by name, the workspace registered in the engine's folder registry; what each
person sees (df-8x0m.23.6).
