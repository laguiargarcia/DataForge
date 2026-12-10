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
(decision df-8x0m.23.21.1). Being built by the children of df-8x0m.23.21; today the Google client
and the command that authorizes an account and marks the calendars exist.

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
    swaps the code and keeps the person's row; authorizing again replaces it.
  - `agendas <nome>`: id, name, role and mark of each calendar the person's account sees.
  - `marcar <nome> <id_agenda> <pessoa|conjunto>` and `desmarcar <id_agenda>`.
  - `contas`: who authorized and when, no secret and no token.
  - No command prints the secret, the code or a token.
- Still to come (df-8x0m.23.21): the copy of the events in the app database, the route
  `GET /api/agenda/eventos` behind a new module `agenda`, and the screen.
- No sync token and no webhook: the copy will be remade by window when it is older than five
  minutes.

## Rules it must follow

- The module contract, `docs/architecture-v2/server-modules.md`: one router under `/api/agenda/`,
  mounted by the server behind the login and a new module `agenda` (which has to join
  `MODULOS`, `ninho/servidor/pessoas.py::MODULOS`); its own tables, prefix `agenda_`; its screen
  under `ninho/telas/src/agenda/`, following `ninho/identidade/README.md` (df-mugj).
- OAuth in Google's Personal mode: only the account that created the Google Cloud project can
  authorize it. So the OAuth client and the refresh token are kept per person, and the other
  person's calendar comes through Google's own sharing.
- The server converts no time zone (prod's Windows Python has no time-zone database): a date stays
  the text Google sent, and the screen formats it.
- No real value (a calendar id, an e-mail, a client id or secret, a token) in a versioned file or
  a test.

## How to run and test

`pytest tests/ninho/test_agenda_google.py tests/ninho/test_agenda_contas.py`: every test answers
for Google with `httpx.MockTransport` or a fake of its functions, on a temporary database; the
browser's return is a request to the local server on `127.0.0.1`. None talks to the network.

## Known traps

- Without the Google Calendar API enabled in the Google Cloud project, Google answers 403 even
  when the scope was granted. `ErroGoogle` says so in its message.
- Every failure of a call (an error status, the network, an answer that is not what was expected)
  is an `ErroGoogle`; its `status` is 0 when Google gave no answer.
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
| Agenda screen → here | `docs/architecture-v2/server-modules.md` |
