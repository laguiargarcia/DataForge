---
topic: People-and-visibility contract (who logs in to ninho, how, and what each person may open)
read_when: Changing login, adding a person, deciding which module or which data a person sees, marking data as someone's or shared, or building anything that depends on who is using the app (the wishlist's three parts, the surprise gift)
related_issues: [df-8x0m.23.6, df-8x0m.23.6.8, df-8x0m.23.31, df-8x0m.23.22, df-8x0m.23.23, df-8x0m.23]
code:
  - ninho/__main__.py
status: pronto
---

# People-and-visibility contract: house server ↔ the people who use it

A starting plan, not a frozen spec (see `README.md`). Until now ninho had one shared password
(`NINHO_SENHA`): whoever had it opened everything, finances included, and the name typed at login was
only a label. This contract replaces it with people.

## What crosses

- **A person** is a row of the table `pessoas` in the app database (`NINHO_BANCO`): a login name, the
  hash of a password, and the list of modules the person may open. There are two, Lucas's and hers.
  It is a table, not two constants, because the code is public and someone else may run it.
- **Login** is a screen of ninho: a form with the person's name and password, which the phone's
  password manager fills. The server checks them once and opens a **session** (below); the password
  is not sent again. There is no HTTP Basic: the browser's own box never shows, and a request
  carrying an `Authorization: Basic` header is a request without a login.
- **No sign-up screen.** People are created, and a password is changed, by a command run on the
  server machine. The password is typed at the command's prompt, never given as an argument.
- **What a route gets from the server:** the person who is calling. A module's routes answer only to
  a person who has that module; anyone else gets 403.
- **What the screen gets:** one route that says who is logged in and which modules they have; the
  bottom bar shows only those.
- **The people of the house.** The server hands a module that needs them the list of people, id and
  name only, and gives the same list to the screen (`GET /api/pessoas`, to anyone logged in). Never
  the hash, never the modules of someone else.
- **Marking data as someone's.** A module that separates data by person stores the person's id, or
  nothing for "shared by both" (first user: the wishlist's three parts, df-8x0m.23.22).
- **Inside finances there is no "shared".** Each person sees only their own bank accounts and what
  comes from them. Where the owner's mark lives (the bank connection, the account, the
  transaction; a column of the published tables or a table of the app database) is not decided
  (df-8x0m.23.6.8). The rule is of the routes and the screen: whoever administers the machine can
  still read the files, and Lucas accepts that.
- **Data a person may not see** (first one: the wishlist's surprise gift, df-8x0m.23.23). The
  server hides it, never only the screen; see the next section.

## The first hidden data: the surprise gift

- **What is hidden, from whom.** The "vou dar" mark on a wish of one person (table
  `desejos_presentes`: the wish, who will give it, when) is hidden from the owner of the wish. Every
  other person sees it as `presente: {de: <name>, meu: <bool>}`. A wish of both has no mark (422):
  there is nobody to hide it from.
- **How it is kept hidden.** One function of `ninho/desejos/desejos.py` (`_vista`) builds every
  wish a route answers, for the person calling; for the owner it gives `presente: null` whatever the
  mark, and a wish and its mark are read in one statement, so no change between two reads can
  show the mark to a new owner. The gift routes (`PUT`/`DELETE /api/desejos/{id}/presente`) refuse the owner
  (422) before they read the mark. The order of the list, the counts and the error texts never
  use the mark, and the app writes no log line of its own about it. One place does show it: the
  server's access log has the line of the giver's `PUT`/`DELETE .../presente`. Whoever operates the
  server machine can read that line if the log is kept; in prod the server runs with a hidden window
  and no log file (accepted, 2026-11-24, df-8x0m.23.23.1). Moving the wish to another owner deletes the mark, so the secret never
  crosses to someone who may be the giver.
- **Check.** `tests/ninho/test_desejos.py` builds the same house twice with fixed ids and times,
  once with beto's mark on ana's wish and once without, and asks every route that touches a wish as
  ana: status, content type and bytes, and her list afterwards, must be equal. A change that lets
  the mark reach the owner makes these comparisons fail.

## Where the owner's mark of finance accounts lives: options (WAITING FOR LUCAS, not decided)

Options written for Lucas to choose (df-8x0m.23.6.8, 2026-12-01). Nothing here is decided or
built; the chosen option moves to "Decision" below with his "ok" and the date, and the rest of
this section goes away.

### What the mark has to serve

- **The routes and the screen.** Every finance route answers only rows of the person calling. Today
  the routes read `fact_transaction_classified`, `report_saude`, `report_saude_categoria`,
  `report_cartao`, `report_liquidity`, `report_investimentos` and `edicao_aplicada`
  (`ninho/financas/leitura.py::transacoes_do_mes`, `::meses`, `::resumo`, `::existe`,
  `::versao_aplicada`); the rest of the PC app's list in `published-tables.md` follows.
- **The pipeline, because the dictionary is one per person** (Lucas, 2026-12-01). `classify` picks
  a category with the dictionary, rules and corrections it reads from the edits database
  (`workspaces/GetFinance/scripts/report/classify.py`, `report/classificacao.py::classificar`): with
  one dictionary per person it must know whose each transaction is *before* it classifies. So a
  mark the pipeline cannot read is not enough, wherever it lives.
- **The month's aggregates.** `report_saude`, `report_saude_categoria`, `report_cartao`,
  `report_liquidity`, `report_investimentos` are sums per month, and `report_parcelas`,
  `report_fatura_itens` lists of the last month, over everyone's rows (`report/report_curated.py`, `report/saude.py::saude_por_mes`,
  `report/report_lib.py`). A route cannot take one person out of a sum: either the pipeline sums
  per person, or the server recomputes them from the transactions.
- **Investments have no account.** Positions come per bank connection ("item"):
  `landing/landing2raw.py` stamps `itemId` on each, and `cleansed2curated_investments.py` names the
  bank through the item's accounts. A per-account mark reaches them only through "every account of
  the item has the same owner".
- **Cross-account pairing.** `cleansed2curated/cleansed2curated.py` (`_bank_mirror_ids`,
  `_pix_mirror_ids`, `_mirror_ids`) pairs a bank debit with a card payment of the same amount
  across all accounts. With two people it must pair only within one person, or her card payment
  can cancel against his debit.

### How accounts arrive today

- One Pluggy application (`CLIENT_ID`/`CLIENT_SECRET`) and a list of connections, `ITEM_IDS`, in
  the prod-only `.env` (`workspaces/GetFinance/.env.example`;
  `scripts/functions/functions.py::ITEMS_ID`). `landing2raw.py` walks each item, its accounts, their
  transactions, bills and the item's investments.
- `curated.dim_account` (`cleansed2curated/cleansed2curated_accounts.py`) has one row per account:
  `account_uuid` (built from the bank, the kind and the account's last 4 digits, e.g.
  `banco-x-checking-0000`), `pluggy_account_id`, name, institution, type, currency. `account_uuid`
  survives a reconnect; the Pluggy item and account ids may change on one
  (`config/institutions.yaml`, header). Every fact joins on `account_uuid`.
- `account_uuid` carries real last digits: it may live in a prod database, never in a versioned
  file.

### Where the people and the edits live

- People: the table `pessoas` of `NINHO_BANCO` (`ninho/servidor/pessoas.py::_TABELA`), id, name,
  modules, the admin mark. The pipeline does not read this file.
- Edits: `data/edicao.db` of the workspace, written by the server (`ninho/banco.py::aberto`,
  `ninho/financas/edicoes.py`), read read-only by the pipeline (`report/edicao.py::abrir_leitura`).
  Tables `categorias` (key `pessoa, subcategoria`), `mapeamento` (key `pessoa, padrao`), `correcoes`
  (key `pessoa, transacao_id`), `explicacoes` (key `pessoa, conta, ate`) and `versao` (one row per
  `pessoa`) (`report/edicao.py::_TABELAS`; df-8x0m.23.6.8.2). `pessoa` is the id of `pessoas`, with no
  foreign key. The owner of a correction is not yet checked against the owner of the transaction
  (that waits for the owner of each account, df-8x0m.23.6.8.3).

### The options

The grain (connection, account, transaction) and the place (a pipeline file or the app's database)
combine. These are the ones worth comparing:

**A. Per connection, in the pipeline's config** (e.g. `ITEM_IDS=<pessoa>:<item>,...` in the
prod `.env`, or a prod-only yaml next to `investments.yaml`). The pipeline stamps `pessoa` on
`dim_account` from the item and carries it to every fact and investment.
- Good: one line per bank; investments are covered with no extra rule; the mark is set where the
  connection is added, in one step.
- Cost: a reconnect can bring a new item id, and its accounts land with no owner (or the old
  owner's line points at nothing) until someone edits the prod file. Changing an owner is editing a
  prod file by hand and waiting for the next run; the app cannot do it. Person ids from
  `NINHO_BANCO` copied into a prod text file.
- A new person's bank: connect it in Pluggy, add `pessoa:item` to the prod `.env`, run.

**B. Per account, in the pipeline's config** (a prod-only yaml `account_uuid -> pessoa`).
- Good: the key survives reconnects.
- Cost: as A for editing (hand edit of a prod file); one line per account, not per bank; it cannot
  be versioned (the key has real digits); investments need the "same owner for the whole item"
  rule.
- A new person's bank: connect, run once so the accounts appear, read their `account_uuid` in prod,
  write the lines, run again.

**C. Per account, in the edits database, read by the pipeline** (a table `contas_donos`:
`account_uuid -> pessoa_id` in `data/edicao.db`, written only by the server, like the other edits).
The pipeline reads it with the edits, stamps `pessoa` on `dim_account` and from there on every
published table; an account with no line gets no owner and **nobody** sees it.
- Good: the key survives reconnects; setting or changing an owner is an edit like a category
  (version +1, then "apply"), done by a server command or an admin screen, never a prod file by
  hand; a new account is hidden until marked (fails closed); it sits next to the per-person
  dictionary the pipeline already has to read; "only the server writes what people type"
  (`edits.md`) holds.
- Cost: a new table and a command (or screen) to mark accounts; the pipeline gets one more input;
  investments need the "same owner for the whole item" rule (the pipeline refuses an item whose
  accounts have two owners); the person id is copied across two files with no foreign key (a person
  deleted leaves orphan lines, which then hide those accounts from everyone).
- A new person's bank: connect it in Pluggy, add the item to `ITEM_IDS`, run; the new accounts show
  up as "without owner" to the admin; mark them (`python -m ninho ...` or a screen), apply.

**D. Per account, in the app database, server only** (the pipeline never knows; the server joins
`account_uuid -> pessoa` at read time).
- Cost: does not work with the per-person dictionary (the pipeline cannot pick her dictionary), and
  every `report_*` sum would have to be recomputed by the server from the transactions, moving the
  Resumo's arithmetic out of the pipeline. Listed to be discarded.

**E. Per transaction** (an owner on each row, set by default from its account, overridable).
- Only useful if one account can hold rows of both people, which "no shared in finances" rules
  out. Every option above already puts a `pessoa` column on the transaction tables, derived from
  the account. Listed to be discarded.

### What changes, whichever of A, B or C

- **Pipeline:** `dim_account` gains `pessoa`; every published table carries it (facts, `extrato*`,
  `conferencia_saldo`, `lancamentos_suspeitos`, investments by item); `classify` runs per person
  with that person's dictionary, rules and corrections; every `report_*` sums per
  `(anomes_key, pessoa)` instead of per month; the mirror pairing stays within one person; the
  statements folder (`extrato`) needs to know whose a PDF is (its account says it).
- **Published tables:** a `pessoa` column in each, declared in the schema (`published-tables.md`).
  Rows without an owner are written (nothing is dropped) but no route returns them.
- **Server routes:** every function of `ninho/financas/leitura.py` takes the person and filters on
  `pessoa`; `existe` too, so a correction of someone else's transaction answers 404, not 200. Check:
  the byte-equality test of the surprise gift, run with her accounts present and absent, asked as
  Lucas.
- **Edits database:** `categorias`, `mapeamento` get `pessoa` in their key (two people may both
  have a "Mercado"); `correcoes` and `explicacoes` get it too, checked against the owner of the
  transaction or account; `versao` and `edicao_aplicada` become one per person (else her edit shows
  "edits not applied" to him). Today's rows all become Lucas's in one migration.
- **Already planned work that changes:** df-8x0m.23.19.4 (categories and rules routes) writes into
  the per-person tables, so it waits for this or is redone.
- **Today's data:** a one-time step marks every current account as Lucas's; nothing else is
  rebuilt by hand, the next run re-stamps everything (curated is rebuilt from raw).

### Recommendation

**C**: per account, a table of the edits database written by the server, read by the pipeline. The
pipeline has to know the owner anyway (per-person dictionary), `account_uuid` is the stable key,
the owner is set from the app instead of a prod file, and a new account stays hidden until someone
marks it.

### Questions for Lucas

1. Do you agree with C: each bank account gets an owner, marked in the app, and an account nobody
   marked is seen by nobody until it is?
2. Who marks a new account: only you (a command on the server, like creating a person), or also
   her, from a screen?
3. When she starts, does her category list start empty or as a copy of yours?
4. If one of you pays the other's card or transfers money to the other, is it fine that each sees
   only their own side (an outgoing for one, an incoming for the other)?
5. Her investments: is it fine that they belong to whoever owns the bank accounts of the same
   connection?

## The session

Why: the iPhone's home-screen app does not keep HTTP Basic credentials between openings, shows the
native box slowly, and the iCloud Passwords cannot fill it (df-8x0m.23.31).

- **Entering.** `POST /api/entrar` with the JSON `{"nome": ..., "senha": ...}`. Right: 204 and the
  cookie. Wrong password, unknown name or an empty field: the same 401, with no cookie and no
  `WWW-Authenticate` header. It costs one scrypt either way. A body out of shape gets a fixed 422
  that does not say back what was sent (it would be the password). The session opens only while
  the stored hash is still the one the password was checked against, in one write transaction with
  the check: a password changed during a login opens nothing. Logging in again from a browser that
  holds a session ends that one.
- **The cookie** is `ninho_sessao`: `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`, `Max-Age` of
  90 days. Its value is a random token (at least 32 bytes from `secrets`), which means nothing by
  itself.
- **On the server** a session is a row of the table `sessoes` of the app database: the SHA-256 of
  the token (never the token), the person's id, when it was created, when it was last used and when
  it expires. It survives a restart of the server.
- **Life.** 90 days from the last use (decided by Lucas on 2026-11-24). A request with a live session pushes the
  expiry to 90 days from now and sends the cookie again, at most once a day per session, so a
  normal request writes nothing. The cookie goes with whatever the route answers, an error
  included. An expired session is a request without a login, and its row is deleted.
- **Every `/api/` route but `/api/entrar` and `/api/sair`** (which answers 204 without one,
  `ninho/servidor/app.py::encerrar_sessao`) needs a live session: 401 without one, with no
  `WWW-Authenticate` header (it is what makes a browser show its box). The person of the session is
  read from `pessoas` on every request: a module taken from someone stops answering at once, and a
  person deleted has no session.
- **The files of the screen** (`/`, its scripts, styles and icons) are open to anyone: they hold no
  data, the code is public, and the login form has to load before there is a login.
- **Leaving.** `POST /api/sair` deletes the session's row and clears the cookie: 204, also when
  there was no session.
- **A password changed** (`python -m ninho pessoas senha`) deletes every session of that person.
  `python -m ninho pessoas sair <nome>` does only that: the answer to a lost phone.
- **A request made by another site** carries no cookie (`SameSite=Strict`), and the routes that
  write take JSON; there is no separate CSRF token.
- **The screen** asks who is logged in (`GET /api/eu`); a 401 there, or from any later call, shows
  the login form in place of the modules. The form's fields carry `autocomplete="username"` and
  `autocomplete="current-password"`. The screen has a way out ("Sair").

## Owners

- The server owns `pessoas` and the password check. A module never reads a password or the table;
  it receives the person.
- The command that creates a person or changes a password is the only other writer of `pessoas`.
  It runs on the server machine, as whoever operates it.

## Check

- Route tests with two people: each module answers 200 to a person who has it, 403 to one who does
  not, 401 without a valid login, for every route of the module.
- A wrong password, an unknown name and an empty field all answer the same 401 at `/api/entrar`.
- No answer of the server carries `WWW-Authenticate`; an `Authorization: Basic` header with a right
  name and password gets 401.
- The cookie has `HttpOnly`, `Secure`, `SameSite=Strict` and the 90 days; the table holds the hash
  of the token, not the token.
- A session used after its expiry, after `sair`, after the person's password changed or after the
  person was deleted answers 401. A session used within its life is pushed forward.
- The stored hash is never the password, and no route returns it.
- The module list of the "who am I" route matches what the routes allow.
- Data hidden from a person: the answers that person gets are byte-for-byte the same with the
  hidden data and without it (the surprise gift, above).

## Left to the implementer

The hash function (from the standard library, slow on purpose, with a salt per person), the shape
of the command, the names of columns, how the cookie is sent again when the session is pushed
forward, when expired rows are swept, and whether `/api/entrar` slows repeated wrong tries.

## Decision

Lucas, 2026-11-24:

- People in a table, two fixed ones, no sign-up screen ("a princípio é overkill mas é o certo").
- Each has their own name and password; the shared password goes away. They were first typed in
  the browser's box (HTTP Basic). Changed the same day, after the iPhone home-screen app asked for
  them at every opening and slowly (df-8x0m.23.31): a login screen of ninho and a session cookie of
  90 days, renewed by use; HTTP Basic leaves for good.
- There must be a command to change a password.
- Until the finance rule is told, her user opens the shopping list and the wishlist; finances stay
  on Lucas's user only.
- The wishlist waits for people; the surprise gift (df-8x0m.23.23) comes after both.

Lucas, 2026-12-01, the rule inside finances, for now:

- No "shared" in finances any more ("nao tem comum mais"): each person sees only their own bank,
  and she sees only hers. This replaces "what is shared plus what is hers".
- She may fire "apply".
- He is the admin and has access to the data, so in practice he can see hers: not a problem.

- The category dictionary and the rules are one per person ("um por pessoa").

Still open (df-8x0m.23.6.8): where the owner's mark lives (he is not sure yet). Until it is built the split
stays by module: only Lucas's accounts enter the pipeline and only his user has finances.
