---
topic: "Tela da agenda"
read_when: "When changing the Agenda screen of the ninho: the days it lists, which day an event belongs to, the filter of whose, or its states (loading, error, outdated, authorize again, no account), or the colour and initial of each person"
code:
  - ninho/telas/src/agenda
status: pronto
---

# Tela da agenda

## What it does, and what not

- The screen titled "Agenda" (module id `agenda`, `src/App.tsx::MODULOS`, shown only to who has the module):
  the next days that have an event, each day a heading and a list of lines with the time (or "dia inteiro"),
  the title ("Ocupado" when Google sends it empty), the place and whose it is
  (`src/agenda/Agenda.tsx::Agenda`, `::DiaDeEventos`, `::Linha`).
- Read only: no create, edit or delete, and no link out to Google. Google Calendar owns the events
  ([Agenda](casa.servidor.agenda.md)).
- Reads `/api/agenda/eventos` and `/api/pessoas` together (`src/agenda/Agenda.tsx::lerDados`); loading and
  re-reading on open and when the page is visible again come from `useDados`
  ([Comum às telas](casa.telasNinho.comumTelas.md)). Needs the network: no local copy yet (df-8x0m.23.8).
- The filter, one choice, in the header: Todos, Em conjunto and one entry per person, named as `/api/pessoas`
  says (`src/agenda/api.ts::filtros`, `::filtrar`). An event whose `de_quem` is nobody known still shows
  under Todos, with no mark of whose it is (`::quemE`). A filter whose person left the house falls back to Todos.
- Each person has a fixed colour, always with the initial of the name, never colour alone (df-cg9gu): a round mark
  beside the event and in that person's filter chip, so the filter is the legend. The colours are the list colours
  of the identity (`src/listas.tsx::CORES`), given in the order the people were created (`/api/pessoas`); an event
  em conjunto, and the "Em conjunto" chip, carry the marks of everyone; Todos and an unknown `de_quem` carry none
  (`src/agenda/api.ts::marcas`). The marks are `aria-hidden`: the name is written beside them.
- The pure functions (dates, grouping, filter, marks, texts) are in `src/agenda/api.ts`, tested in `src/agenda/api.test.ts`.

## Which day an event belongs to

- The server writes down the date text as Google sent it, in the zone of that calendar, and decides the day by its
  first ten characters, so a calendar in UTC writes an event at 22:00 in Brasília as 01:00 of the next day.
  The screen decides the day by the instant, in the zone of the device (`src/agenda/api.ts::diasDoEvento`).
- It asks for the window with one day of margin at each end (`::janela`: from the local day before today to the
  local day after today plus 30), shows the days from today to today plus 30 (31 days, the server's own default
  window) and drops what the margin brought in from outside them (`::agruparPorDia`).
- A day is the text `AAAA-MM-DD` of the device's calendar, made from the local parts of the date, never from
  `toISOString()` (UTC: in the evening in Brazil it is already tomorrow) and never from `new Date('AAAA-MM-DD')`
  (UTC midnight: it is yesterday in Brazil). An all-day event is that calendar day, end excluded.
- An event of several days shows on each day it touches inside the window; on the days after the start, an
  event with a time says "continua". An end at midnight sharp does not touch the next day.
- Inside a day: all-day (and "continua") first, then by the instant of the start, then by the title.
- The key of an event on screen is `(fonte, id)`; `fonte`, the Google calendar, is never shown.

## States

| State | What the person reads |
| --- | --- |
| loading | the common skeleton (`src/Esqueleto.tsx`), announced as "Carregando…" |
| first read failed | "Não foi possível carregar a agenda: <the server's message>" and "Tentar de novo" |
| a re-read failed, data on screen | the old list stays, with an alert "Não foi possível reler a agenda: <message>" |
| `sem_conta` | "Ainda não há conta do Google ligada à agenda. Ela é ligada no servidor da casa, não por aqui." (no button, no filter) |
| no event in the window | "Nenhum evento nos próximos dias. Os eventos são marcados na agenda do Google." (under a filter: "Nenhum evento em conjunto nos próximos dias." or "Nenhum evento de <name> nos próximos dias.", with the same second sentence; `src/agenda/api.ts::semEventos`) |
| `desatualizada` | a discreet line above the days: "A agenda pode estar desatualizada: a última cópia é de 10/12 às 14:32." (without the time when `copiado_em` is null) |
| `reautorizar` not empty | in place of the outdated line: "O Google não aceita mais a conta de ana: ela precisa ser autorizada de novo no servidor da casa. Até lá, a agenda mostra a última cópia, de 10/12 às 14:32." The events stay (`src/agenda/api.ts::aviso`, df-5zh6l) |

## Rules and invariants

- Never `fonte`, and no real value (name, e-mail, calendar id) in tests and mocks, only fakes.
- The identity is [ninho/identidade/README.md](../../ninho/identidade/README.md): the same colours, type and
  pills as the other screens.

## How to run and test

`npm test` in `ninho/telas` runs `src/agenda/api.test.ts` (its timed events are written in an offset that is never the machine's, and CI runs it with `TZ=America/Sao_Paulo`: under UTC a screen that read the UTC hour would pass).
The browser test `e2e/agenda.spec.ts` mocks `/api/agenda/eventos` (the skeleton has no Google account) and checks
the day by the device's zone, the order, the filter and its marks, the margin, the outdated notice, the authorize-again notice, the error with retry, and
the real server's "sem conta". It logs in as a person who has only the agenda (`NINHO_ESQUELETO_NOME_AGENDA`,
[commands.md](../commands.md)). Commands: [commands.md, "The ninho screen"](../commands.md).

## Known traps

- A date that cannot be read touches no day, so that event does not show.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Agenda: mounts the screen (`arquitetura/componentes-telas.c4::cascaHoje->agendaTelasHoje`) | none; TS import |
| Agenda → [Agenda](casa.servidor.agenda.md) (`/api/agenda/eventos`) | [server-modules](../architecture-v2/server-modules.md) |
| Agenda → [ninho server](casa.ninho.servidor.md) (`/api/pessoas`) | [people-and-visibility](../architecture-v2/people-and-visibility.md) |
| Agenda → [Comum às telas](casa.telasNinho.comumTelas.md) (request, `useDados`, the header's corner with the Logo, people) | none; TS import |

Target (`agendaTelasAlvo`): the same, and with no network it shows the local copy
([Cópia local e fila](casa.appCelular.copiaLocal.md), df-8x0m.23.8).
