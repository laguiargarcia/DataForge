---
topic: "Agenda"
read_when: "When building or changing the agenda module of ninho (the Google Calendar client, /api/agenda)"
code:
  - ninho/agenda
status: pronto
---

# Agenda

A read-only view of the Google calendars of the two people of the house, joined and marked as one
person's or shared. **Google Calendar owns the events**: ninho builds no calendar of its own
(decision df-8x0m.23.21.1). Being built by the children of df-8x0m.23.21; today the Google client,
the command that authorizes an account and marks the calendars, the copy of the events and the route
that serves it exist, and so does the [screen](casa.telasNinho.agendaTelas.md).

## What it does, what it does not

- `ninho/agenda/google.py`, the client: the authorization address, the swap of the code for a
  refresh token, a fresh access token, the calendars an account sees and the events of a calendar
  in a window. Plain `httpx`, no FastAPI, no database.
- Read only: the one scope asked is `calendar.readonly`. Creating an event from ninho is
  df-8x0m.23.21.8, for later.
- `ninho/agenda/contas.py`, the accounts: the tables `agenda_contas` (one row per person, by the
  person's id: OAuth client id and secret, refresh token, when it was authorized) and
  `agenda_fontes` (one row per marked calendar: its id, the person whose token reads it, its name,
  and whose it is: a person's id or `conjunto`), created on first use in the app database; and the
  loopback that receives the browser's return.
- The command `python -m ninho agenda ...` (`--banco` or `NINHO_BANCO`, like `pessoas`):
  - `autorizar <nome> <cliente.json> [--porta N]`: reads the Desktop-app client JSON
    (`{"installed": ...}`), prints the link on a line of its own, waits on
    `http://127.0.0.1:<porta>/` (the address it listens on, one callback, `state` checked, five minutes),
    swaps the code and keeps the person's row; authorizing again replaces it. It refuses a refresh
    token that comes with `refresh_token_expires_in`: Google sends it only to a project in
    'Testing', whose token dies in 7 days (df-seow5).
  - `agendas <nome>`: id, name, role and mark of each calendar the person's account sees.
  - `marcar <nome> <id_agenda> <pessoa|conjunto>` and `desmarcar <id_agenda>`.
  - `contas`: who authorized and when, no secret and no token.
  - No command prints the secret, the code or a token.
- `ninho/agenda/eventos.py`, the copy of the events, in the app database, tables created on first use:
  `agenda_eventos` (calendar, event id, title, start, end, all-day, place; key calendar + event id)
  and `agenda_copias` (one row per calendar: when it was copied, when it was last tried, the error
  of that try and `reautorizar`, whether that error asks to authorize the account again).
  - `atualizar(conn, agora)` (`agora` a timezone-aware UTC datetime) remakes the copy of each marked
    calendar never tried or last tried, with success or not, more than five minutes ago, with the window from seven
    days before to ninety days after `agora`. One access token is asked per account per call. The
    replace of a calendar (old rows out, new rows in, the copy note) is one transaction.
  - A calendar Google fails on (or whose account has no credentials) keeps its old rows and its
    old copy time, gets the error text noted and waits the five minutes like any other, so a Google
    that hangs is not asked again by every request; the other calendars go on. A successful copy clears the error. An unmarked calendar loses its rows on the
    next call.
  - `listar(conn, de, ate)` (`AAAA-MM-DD`) returns `{eventos, copiado_em, desatualizada, reautorizar}`: the events
    that touch those days, each with the `de_quem` of its calendar, `copiado_em` the oldest copy
    among the calendars (None while one was never copied) and `desatualizada` true when a calendar's
    last try failed; `reautorizar` the ids of the people whose account failed that way on the last try (df-5zh6l).
    Days are compared as the first ten characters Google wrote (the end is exclusive: an
    all-day event's end date and an end at midnight sharp do not touch that day); the order is by the written start text.
- `ninho/agenda/rotas.py`, the route `GET /api/agenda/eventos?de=AAAA-MM-DD&ate=AAAA-MM-DD`, mounted
  behind the login and the module `agenda` (403 without it, 401 without a session, 503 without
  `NINHO_BANCO`). `de` defaults to today and `ate` to thirty days after `de`, today taken in UTC
  (`datetime.now(UTC).date()`: no time-zone database on prod); a text that is not exactly an
  `AAAA-MM-DD` date, an `ate` before `de` or a window over 400 days is a 422 with a message in Portuguese.
  - **A caller in Brazil sends `de`**: from 21:00 local, today in UTC is already tomorrow, and the
    default would leave tonight's events out. The screen asks with its own dates, one day of margin
    at each end.
  - **Only the copied window has events**: 7 days back to 90 ahead of the last copy. A request
    outside it is answered 200 with an empty list and `desatualizada` false, which does not tell
    "nothing scheduled" from "not copied"; the 400-day limit only bounds the query.
  - The answer is `{eventos, copiado_em, desatualizada, reautorizar, sem_conta}`: all but `sem_conta` are what
    `listar` returns (each event keeps `fonte`, `id`, `titulo`, `inicio`, `fim`, `dia_inteiro`, `local`
    and `de_quem`, the id of a person or `conjunto`; the screen has the names from `GET /api/pessoas`).
    `fonte` is the Google id of the calendar, often an e-mail address of someone of the house: with
    `id` it is the event's key, since Google may repeat an event id across calendars.
    Nothing else: no stored error text, client id, secret or token.
  - **The route waits for `atualizar` before it answers** (decision of 2026-12-10): the cost is
    bounded by `tentado_em`, since with Google hanging only the first request in each five minutes
    waits (up to ~20 s per account or calendar). The handler is a plain `def`, so FastAPI runs it in
    its thread pool.
  - With nobody authorized (`contas.contas` empty) the answer is 200 with `eventos: []`,
    `copiado_em: null`, `desatualizada: false`, `reautorizar: []` and `sem_conta: true`, and Google is not called; in
    every other case `sem_conta` is false.
  - A `sqlite3.OperationalError` out of `atualizar` (the database locked by another writer for more
    than five seconds) is not a 500: the route still reads the copy and answers it with
    `desatualizada: true`.
  - A person does not have the module because the code knows it: `python -m ninho pessoas modulos <nome>
    ...,agenda` gives it.
- The screen is [Tela da agenda](casa.telasNinho.agendaTelas.md) (`ninho/telas/src/agenda`).
- No sync token and no webhook: the copy is remade by window when it is older than five minutes.

## Rules it must follow

- The module contract, `docs/architecture-v2/server-modules.md`: one router under `/api/agenda/`,
  mounted by the server behind the login and the module `agenda` (in
  `ninho/servidor/pessoas.py::MODULOS`); its own tables, prefix `agenda_`; its screen
  under `ninho/telas/src/agenda/`, following `ninho/identidade/README.md` (df-mugj).
- OAuth in Google's Personal mode: only the account that created the Google Cloud project can
  authorize it. So the OAuth client and the refresh token are kept per person, and the other
  person's calendar comes through Google's own sharing. A Personal-mode project has no 7-day expiry
  of 'Testing': its refresh token falls only after six months unused or a revocation
  (https://support.google.com/cloud/answer/15549945,
  https://developers.google.com/identity/protocols/oauth2#expiration).
- The server converts no time zone (prod's Windows Python has no time-zone database): a date stays
  the text Google sent, and the screen formats it.
- No real value (a calendar id, an e-mail, a client id or secret, a token) in a versioned file or
  a test.

## How to run and test

`pytest tests/ninho/test_agenda_google.py tests/ninho/test_agenda_contas.py tests/ninho/test_agenda_eventos.py tests/ninho/test_agenda.py`: every test answers
for Google with `httpx.MockTransport` or a fake of its functions, on a temporary database; the
browser's return is a request to the local server on `127.0.0.1`. None talks to the network.

## Known traps

- Without the Google Calendar API enabled in the Google Cloud project, Google answers 403 even
  when the scope was granted. `ErroGoogle` says so in its message.
- Every failure of a call (an error status, the network, an answer that is not what was expected)
  is an `ErroGoogle`; its `status` is 0 when Google gave no answer. Only `invalid_grant` (the refresh
  token expired or was revoked) sets its `reautorizar`: retrying cannot help, so the screen asks for
  `agenda autorizar` on the server; any other failure (Google down, a 5xx) is retried after five
  minutes and the screen shows the copy as outdated (df-5zh6l). An account with no credentials counts as
  `reautorizar` too.
- The link of authorization must be copied whole: a terminal can cut its last parameter, and
  without `state` the return is refused.
- `conjunto` is a word of the command: a person with that name cannot be marked as the owner of a
  calendar by name.
- A private event of a shared calendar comes without a title: `titulo` is `''`.

## Who it talks to

| Arrow (`arquitetura/componentes-alvo.c4`) | Contract |
| --- | --- |
| Núcleo → here: mounts the router for module `agenda` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person, connection | `docs/architecture-v2/server-modules.md` |
| Here → app database: accounts, marked calendars, the copy of the events | `docs/architecture-v2/server-modules.md` (Tables) |
| [Agenda screen](casa.telasNinho.agendaTelas.md) → here | `docs/architecture-v2/server-modules.md` |
