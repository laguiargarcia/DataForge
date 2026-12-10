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
(decision df-8x0m.23.21.1). Being built by the children of df-8x0m.23.21; today only the Google
client exists.

## What it does, what it does not

- `ninho/agenda/google.py`, the client: the authorization address, the swap of the code for a
  refresh token, a fresh access token, the calendars an account sees and the events of a calendar
  in a window. Plain `httpx`, no FastAPI, no database.
- Read only: the one scope asked is `calendar.readonly`. Creating an event from ninho is
  df-8x0m.23.21.8, for later.
- Still to come (df-8x0m.23.21): the command that authorizes a person's account and marks which
  calendars enter and whose each one is, the copy of the events in the app database, the route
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

`pytest tests/ninho/test_agenda_google.py`: every test answers for Google with
`httpx.MockTransport`; none talks to the network.

## Known traps

- Without the Google Calendar API enabled in the Google Cloud project, Google answers 403 even
  when the scope was granted. `ErroGoogle` says so in its message.
- Every failure of a call (an error status, the network, an answer that is not what was expected)
  is an `ErroGoogle`; its `status` is 0 when Google gave no answer.
- A private event of a shared calendar comes without a title: `titulo` is `''`.

## Who it talks to

| Arrow (`arquitetura/componentes-alvo.c4`) | Contract |
| --- | --- |
| Núcleo → here: mounts the router for module `agenda` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person, connection | `docs/architecture-v2/server-modules.md` |
| Here → app database: accounts, marked calendars, the copy of the events | `docs/architecture-v2/server-modules.md` (Tables) |
| Agenda screen → here | `docs/architecture-v2/server-modules.md` |
