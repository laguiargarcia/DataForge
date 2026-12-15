---
topic: People-and-visibility contract (who logs in to ninho, how, and what each person may open)
read_when: Changing login, adding a person, deciding which module or which data a person sees, marking data as someone's or shared, saying which bank account is whose or what the admin sees, or building anything that depends on who is using the app (the wishlist's three parts, the surprise gift)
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
- **Data a person may not see** (first one: the wishlist's surprise gift, df-8x0m.23.23; then a
  wishlist list hidden from one person, df-q0f5n.3). The server hides it, never only the screen; see
  the next two sections. Outside finances and these two, everyone with a module sees all of it.

## The first hidden data: the surprise gift

- **What is hidden, from whom.** The "vou dar" mark on a wish of one person (table
  `desejos_presentes`: the wish, who will give it, when, and when it was given) is hidden from the
  owner of the wish, who is the owner of its list. It has two steps, "vou dar" and "dei" (df-yataq;
  Lucas, 2026-12-13: no "comprei" step, so no purchase is lost when a mark is deleted), and both are
  hidden alike. Every other person sees it as `presente: {de: <name>, meu: <bool>, dado: <bool>}`. The
  owner's "recebi" is the wish's own `realizado`, apart from the mark. A wish of
  both has no mark (422): there is nobody to hide it from; nor has one of a 'simples' list (df-q0f5n).
- **How it is kept hidden.** One function of `ninho/desejos/desejos.py` (`_vista`) builds every
  wish a route answers, for the person calling; for the owner it gives `presente: null` whatever the
  mark, and a wish, its list and its mark are read in one statement, so no change between two reads can
  show the mark to a new owner. The gift routes (`PUT`/`DELETE /api/desejos/{id}/presente` and `.../presente/dado`) refuse the owner
  (422) before they read the mark. The order of the list, the counts and the error texts never
  use the mark, and the app writes no log line of its own about it. One place does show it: the
  server's access log has the line of the giver's `PUT`/`DELETE .../presente` (and `.../dado`). Whoever operates the
  server machine can read that line if the log is kept; in prod the server runs with a hidden window
  and no log file (accepted, 2026-11-24, df-8x0m.23.23.1). Moving the wish to a list that is not a 'desejos' list of the same owner deletes the mark, so the secret never
  crosses to someone who may be the giver. The mark of a person who no longer has the module
  `desejos` counts as no mark for everyone: nobody sees it and another person marks over it
  (df-8x0m.23.23.6).
- **Check.** `tests/ninho/test_desejos.py` builds the same house twice with fixed ids and times,
  once without beto's mark on ana's wish, once with "vou dar" and once with "dei", and asks every route that touches a wish as
  ana: status, content type and bytes, and her list afterwards, must be equal. A change that lets
  the mark reach the owner makes these comparisons fail.

## The first finance data both people see: a split expense

Finances are per person (below, "Finances per person"), and every account keeps one owner (df-5sypa). The split of
an expense (df-rzldh; `edits.md`, "The split of an expense is not an edit") is the one finance datum two people see: who paid marks
her expense `metade` or `tudo_do_outro` with another person who has finances, and both read it at
`GET /api/financas/divisoes` (df-rzldh.3).

- **What the other person sees of the transaction:** its date, description, value (what went out), her part (half
  or all of it) and who paid, as a person's id. Never the account, the category, the transaction's id nor any
  other column of the payer's rows: the server builds the answer for the person calling, field by field
  (`ninho/financas/divisoes.py::ver`), and only who paid gets `transacao_id` (to undo it). The screen hides nothing
  the server sent.
- **What each person owes:** `saldos`, one per person she has splits with whose sum is not zero:
  `{deve, a, valor}`, the net of every part, the same for both of them (exact to the half-cent, the odd
  half-cent to the even cent). A list, not one figure, because a split may be with any person who has
  finances; in a couple it has one item or none.
- **What drops out:** a split whose transaction is no longer published as the payer's (its id changed, or its
  account has another owner now) counts for nobody and is not listed; its row stays.
- **Who:** only the two people of a split see it, the admin too (`?pessoa=` of anyone else is 403): he is not
  given the splits of others.
- **Check.** `tests/ninho/test_divisoes.py` asks every other `GET` of `/api/financas` as the other person on a lake
  with the payer's rows and her split, and on one without either: status and bytes must be equal, as the
  surprise gift's check.

## Lists hidden from one person


The exception to "everyone with the module sees everything" in the wishlist (decision df-q0f5n, built
in df-q0f5n.3), for things such as a list of gift ideas for the other person.

- **What is hidden, from whom.** A list of `desejos_listas` with `escondida_de` set to a person of the
  house, and every wish on it, are hidden from that person. Everyone else sees and edits them as any
  list. Only a list of a person is hidden, and never from its owner: a list of both is hidden from
  nobody, since both own it. Nobody hides a list from themselves: they would lose it on the spot.
  Each of these is a 422 (Lucas, 2026-12-13, df-q0f5n). The admin is no exception: "the admin sees
  everything" is of finances, and a list hidden from the admin is hidden like the gift is from its owner.
- **How it is kept hidden.** Every read by id of a list, and of a wish through its list, goes
  through one subquery of `ninho/desejos/desejos.py` (`_VISIVEIS`) that takes the person asking as its
  first parameter; a query built on it cannot run without the person. The few reads of the table
  that do not use it (the migration, whose list for a wish skips every hidden list, and the end of
  the order) never answer differently for a hidden list. Nothing stops a new
  direct read of `desejos_listas`: the tests below are the check. To the hidden person the list
  and its wishes are ids that do not exist: `GET /api/desejos/listas` and `GET /api/desejos` leave them
  out, every route by their id answers the same 404 (same bytes) as an id that does not exist, and a
  `lista_id` pointing at the list is the same 422 as one that does not exist. So only who is not
  hidden from a list changes `escondida_de`.
- **What still shows.** A gap in `ordem` (a new list goes after the largest one, hidden or not); a
  deleted list leaves the same gap. Whoever operates the server machine reads the database (as with
  the gift).
- **The hidden person's gift mark goes.** A mark "vou dar" the person put on a wish is deleted when
  its list is hidden from that person or the wish moves onto such a list, in the same transaction;
  it does not come back when the list is shown again (Lucas, 2026-12-13, df-q0f5n.8). Kept, the others
  would see "X vai dar" on a wish X no longer sees nor can unmark. The marks of the others stay. Refusing
  the hiding instead would tell the owner, who hides their own list, that someone marked a gift.
- **Check.** `tests/ninho/test_desejos.py`: a Hypothesis property starts from a list hidden from `a`
  with a wish on it, runs any sequence of the others' steps (create, hide, add, move, mark, and `a`
  marking) and checks that `a` never gets a list hidden from `a` nor a wish of one, that every call
  by id on them gives `a` the error of an id that does not exist and changes nothing, and that no wish
  keeps a mark of someone its list is hidden from; a route test compares, status and bytes, each route by id on a hidden list with the
  same route on an id that does not exist, and another fails when a new route that takes an id of a
  list, a wish or a note (in its path, query or body) is left out.

## Finances per person: the owner's mark of an account

Decided by Lucas on 2026-12-01 (df-8x0m.23.6.8; the options that lost and why are in that bead and
in this file's history). Built so far: the edits per person (df-8x0m.23.6.8.2) and the mark itself with the
admin's routes (df-8x0m.23.6.8.3; `edits.md`, "The owner of each account"), and the column `pessoa` the
pipeline stamps on `dim_account` and the tables per transaction or account (df-8x0m.23.6.8.4;
`published-tables.md`, "The owner of each row"), and `classify` per person with `edicao_aplicada` one row
per person (df-8x0m.23.6.8.5; `edits.md`, "Edits per person"), and the month's `report_*` summed per
(month, person) (df-8x0m.23.6.8.6; `published-tables.md`, "The month's sums per person"), and the finance routes per person
(df-8x0m.23.6.8.8; `published-tables.md`, "Routes of the house server"); the rest is the other
children of df-8x0m.23.6.8.

- **The mark is per account, in the edits database, read by the pipeline.** A table
  `contas_donos` (`account_uuid -> pessoa_id`) among the edits tables of the app database, written only by the server like
  the other edits. The pipeline reads it with the edits, stamps `pessoa` on `dim_account` and from
  there on every published table. Setting or changing an owner is an edit: the version goes up and
  an "apply" publishes it.
- **The admin sees everything and sets the marks, in the app.** Lucas's user is the admin: his
  finance screens can show any person's data and the accounts nobody owns yet, and a control panel
  in the app is where he says which account is whose ("minha conta admin vai poder ver no app tudo
  mesmo e fazer esse tipo de edicao de qual conta ve o que e tal. Um control panel"). "Each person
  sees only their own" is the rule for everyone else.
- **Who loses an account** keeps, in her "O que mudou", the line saying it moved and the account's published
  name (df-1jt6e; `edits.md`, "The history of the edits"): she is told, and none of its rows reach her.
- **An account nobody marked** is seen by the admin only, in the control panel, until he marks it;
  its rows reach him alone, when a finance route is asked with `?pessoa=sem-dono` (df-8x0m.23.6.8.8).
- Dropped: the mark per bank connection or per account in a prod file (a hand edit of prod, and a
  reconnect can change the connection's id), the mark known only to the server (the pipeline has
  to pick each person's dictionary), and a mark per transaction (no account holds two people's
  rows).
- **Also decided** (Lucas, 2026-12-01, "essas 3 perguntas é isso mesmo"): a new person's category
  list starts empty, not as a copy of someone else's; when one pays the other's card or sends the
  other money, each sees only their own side (an outgoing for one, an incoming for the other); a
  person's investments follow the owner of the bank accounts of the same connection.

### What the mark has to serve

- **The routes and the screen.** Every finance route answers only rows of the person calling (built:
  df-8x0m.23.6.8.8; the admin asks for another person's with `?pessoa=<id>`). The routes read `fact_transaction_classified`, `report_saude`, `report_saude_categoria`,
  `report_cartao`, `report_liquidity`, `report_investimentos`, `dim_account` and `edicao_aplicada`
  (`ninho/financas/leitura.py::transacoes`, `::meses`, `::resumo`, `::existe`,
  `::versao_aplicada`); the rest of the PC app's list in `published-tables.md` follows.
- **The pipeline, because the dictionary is one per person** (Lucas, 2026-12-01). `classify` picks
  a category with the dictionary, rules and corrections it reads from the edits database
  (`ninho/financas/pipeline/scripts/report/classify.py`, `ninho/financas/regras/classificacao.py::classificar`): with
  one dictionary per person it must know whose each transaction is *before* it classifies. So a
  mark the pipeline cannot read is not enough, wherever it lives.
- **The month's aggregates.** `report_saude`, `report_saude_categoria`, `report_cartao`,
  `report_liquidity`, `report_investimentos` are sums per month, and `report_parcelas`,
  `report_fatura_itens` lists of the last month, over everyone's rows (`report/report_curated.py`, `ninho/financas/relatorio/saude.py::saude_por_mes`,
  `ninho/financas/relatorio/report_lib.py`). A route cannot take one person out of a sum: either the pipeline sums
  per person, or the server recomputes them from the transactions. The pipeline sums per person
  (df-8x0m.23.6.8.6): `pessoa` is in the key of each of them.
- **Investments have no account.** Positions come per bank connection ("item"):
  `landing/landing2raw.py` stamps `itemId` on each, and `cleansed2curated_investments.py` names the
  bank through the item's accounts. A per-account mark reaches them only through "every account of
  the item has the same owner".
- **Cross-account pairing.** `cleansed2curated/cleansed2curated.py` (`_bank_mirror_ids`,
  `_pix_mirror_ids`, `_mirror_ids`) pairs a bank debit with a card payment of the same amount.
  It pairs only within one person (df-8x0m.23.6.8.7), or her card payment would cancel against
  his debit: when one pays the other's card, each sees only their own side, and an account
  nobody owns pairs only with another nobody owns. The debit of the one who paid is an expense of
  hers (decided by Lucas, 2026-12-03; df-8x0m.23.6.8.19): a bank leg its category tags as a card
  payment, with no card leg of its owner but one of another person, gets the tag
  `paid_anothers_card` and is classified like any untagged row. The other person's card leg stays
  a payment, and the leg-without-pair warning takes the two as a pair. One pairing crosses people on
  purpose: a transfer between two BANK accounts of the house (`_transfers`, tag `transferencia`;
  df-83m8o, decided by Lucas, 2026-12-14) is neutral whoever owns each account, since the money only
  changes place.

### How accounts arrive today

- One Pluggy application (`CLIENT_ID`/`CLIENT_SECRET`) and a list of connections, `ITEM_IDS`, in
  the prod-only `.env` (`ninho/financas/pipeline/.env.example`;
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
- Edits: tables of the app database (the workspace's `banco_app` connection), written by the server (`ninho/banco.py::aberto`,
  `ninho/financas/edicoes.py`), read read-only by the pipeline (`ninho/financas/regras/edicao.py::abrir_leitura`).
  Tables `categorias` (key `pessoa, subcategoria`), `mapeamento` (key `pessoa, padrao`), `correcoes`
  (key `pessoa, transacao_id`), `explicacoes` (key `pessoa, conta, ate`), `versao` (one row per
  `pessoa`), `contas_donos` (key `account_uuid`, the owner of each account; df-8x0m.23.6.8.3) and `decisoes` (key `pessoa, transacao_id, motivo_respondido`, her answers to the queue; df-5exw.9), and `historico`, only added to (who changed a category, a correction or an owner, with before and after; df-1jt6e) (`ninho/financas/regras/edicao.py::_TABELAS`; df-8x0m.23.6.8.2). `pessoa` is the id of `pessoas`, with no
  foreign key. A correction is written only on a transaction of the person's own accounts: another
  person's is 404, as one that does not exist (df-8x0m.23.6.8.8).

### What changes

- **Pipeline:** `dim_account` gains `pessoa`; every published table carries it (facts, `extrato*`,
  `conferencia_saldo`, `lancamentos_suspeitos`, investments by item); `classify` runs per person
  with that person's dictionary, rules and corrections; every `report_*` sums per
  `(anomes_key, pessoa)` instead of per month; the bill-payment mirror pairing stays within one person; the
  statements folder (`extrato`) needs to know whose a PDF is (its account says it).
- **Published tables:** a `pessoa` column in each, declared in the schema (`published-tables.md`).
  Rows without an owner are written (nothing is dropped); only the admin's control panel shows them.
- **Server routes:** every function of `ninho/financas/leitura.py` takes the person and filters on
  `pessoa`; `existe` too, so a correction of someone else's transaction answers 404, not 200. The
  admin may ask as another person (he picks whose data a screen shows); anyone else asking so gets
  403. `pessoas` gains the admin mark, and the control panel has its own routes, admin only. Check:
  the byte-equality test of the surprise gift, run with his accounts present and absent, asked as
  her.
- **Edits database:** `categorias`, `mapeamento` get `pessoa` in their key (two people may both
  have a "Mercado"); `correcoes` and `explicacoes` get it too, checked against the owner of the
  transaction or account; `versao` and `edicao_aplicada` become one per person (else her edit shows
  "edits not applied" to him). Today's rows all become Lucas's in one migration.
- **Already planned work that changes:** df-8x0m.23.19.4 (categories and rules routes) writes into
  the per-person tables, so it waits for the edits database by person (a child of the bead above).
- **Today's data:** a one-time step marks every current account as Lucas's; nothing else is
  rebuilt by hand, the next run re-stamps everything (curated is rebuilt from raw).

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
  not, 401 without a valid login. `tests/ninho/test_rotas_protegidas.py` checks, from the app's own
  routes, the 401 and 403 of every module and admin route and the 401 of `/api/eu` and `/api/pessoas`.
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

Lucas, 2026-12-01, where the owner's mark lives ("Finances per person", above):

- Per account, in the edits database, read by the pipeline (the option written up as C).
- Nothing is hidden from the admin: his user sees everything in the app and edits which account
  is whose, in a control panel.

- The category dictionary and the rules are one per person ("um por pessoa").

Until the children of df-8x0m.23.6.8 are all built the split stays by module: only Lucas's accounts
enter the pipeline and only his user has finances.
