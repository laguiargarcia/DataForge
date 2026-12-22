---
topic: Calendar contract (ninho_calendario, the house's calendar and task app; what an item is, its data, its routes, its own shell)
read_when: Building or changing anything of the calendar (the module calendario, /api/calendario, the /calendario/ screens), asking how an item, a repetition, a tag or a hidden item works, or bringing Google Calendar in
related_issues: [df-8j22x, df-8j22x.7, df-8j22x.9, df-8j22x.10, df-8j22x.11, df-8j22x.12, df-8j22x.13, df-8j22x.14, df-8j22x.15]
code: []
status: pronto
---

# Calendar contract: ninho_calendario

A starting plan, not a frozen spec (see `README.md`). `ninho_calendario` is one phone app that does
what Google Calendar and Google Tasks do in two: the hours of the day and what is left to do, on the
same screen. It is a module of the house server like the others ([server-modules.md](server-modules.md))
with a shell of its own. Nothing of it is built yet; the beads are the children of df-8j22x.

The screens were approved by Lucas as a prototype with invented data:
[calendar-prototype.html](calendar-prototype.html) (open the file in a browser). It is the reference
for looks and gestures while the screens are built, and is deleted with the last of them (df-8j22x.28).
Where it and this contract differ, the contract wins.

## What crosses

### An item

One record with a type. Two questions give the type: does it take up time, and does it have to be done?

| Type | Takes up time | Has a done box | When |
| --- | --- | --- | --- |
| `compromisso` | yes | no, it passes by itself | a day with a start and an end time |
| `afazer` | no | yes | a day, a period, or no date at all |
| `lembrete` | no | no, it only informs | a day or a period |

- **There is no deadline field.** "Until Friday" is a period that ends on Friday. An afazer of a period
  shows in Hoje on every day of it, discreet, highlighted on the last one, and leaves when done.
- An afazer not done by its last day is **overdue**: it stays in Hoje, under Atrasados, until someone
  marks, moves or deletes it. Its date never changes by itself.
- An item belongs to one person or to both. Both see and change everything, except what is hidden.
- **Hidden:** the person who hides an item is the only one who sees it. For the other it does not
  exist: no route returns it, not even as "busy", its id answers 404, and the other's stamp does not move with it.
  The server does the hiding; a screen never receives an item it must not show.
- An item has at most one tag and takes the tag's colour. Tags belong to the house: anyone makes, renames, recolours
  or deletes one, among the six colours of `ninho/telas/src/listas.tsx::CORES`. A tag's name is seen by
  both even when every item on it is hidden. Deleting a tag leaves its items without a colour.
- An afazer may have steps: a text and a box, with no date and no owner.
- Every item keeps where it came from (`origem`, `id_externo`) from the first version, so Google comes in
  without a migration.

### Repetition

- The rule is stored as an RRULE text (every N days, weeks on chosen days, months or years, with an
  optional last day), and the server expands it (`python-dateutil`); the phone only receives the days asked for.
- A day that a month does not have becomes the month's last: rent on the 31st falls on 30 April, a
  29 February on the 28th. In RRULE that is `BYMONTHDAY=28,29,30,31;BYSETPOS=-1`; a plain
  `BYMONTHDAY=31` skips the month.
- Weeks start on Sunday (`WKST=SU`), which matters for "every 2 weeks".
- An occurrence is named by the day the rule gives it, even after it moved. Done marks, steps and
  exceptions hang on that day.
- Changing or deleting an occurrence asks for the reach. **Só este**: the occurrence leaves the series and,
  when changed, becomes an item of its own. **Este e os próximos**: the series ends the day before and a new one starts there.
  **Todos**: the series itself changes. No reach changes what was marked done before.
- An overdue series shows once, its latest missed occurrence, and not at all when today's is already open.
- **Depois de feito** (afazer only) is not a rule: marking it done moves the item to that day plus N days.

### Time

Days are plain dates and times are local times of the item's zone (`America/Sao_Paulo` unless
Google says another). The server says what "today" is; the phone never does the time-zone arithmetic.

### Tables

In the app database, with the module's prefix, created on first use:

| Table | Holds |
| --- | --- |
| `calendario_itens` | the item: type, title, days, times, zone, owner, who hid it, tag, repetition, origin and external id |
| `calendario_feitos` | an occurrence marked done, when and by whom |
| `calendario_excecoes` | an occurrence that left its series |
| `calendario_passos`, `calendario_passos_feitos` | the steps of an afazer, and which are done in each occurrence |
| `calendario_etiquetas` | the tags |
| `calendario_operacoes` | what each change replaced, by its `op_id` |

### Routes

Under `/api/calendario/`, behind the session and the module `calendario`:

- `GET /dias?de&ate`: for each day (at most 42, a month's grid), its items already expanded and in order; the
  overdue ones when today is among the days; and what day today is. The three dated screens read only this.
- `GET /sem-data`, `GET /busca?q`, `GET /etiquetas`, `GET /carimbo` (what changes when something the person sees changes).
- `POST /itens`, `PATCH` and `DELETE /itens/{id}` (with the reach and the occurrence when it repeats),
  `PUT` and `DELETE /itens/{id}/feito`, and the routes of steps and tags.
- **Every write takes or makes an `op_id`** and answers it. The same one sent twice is applied once, and
  `POST /desfazer` with it puts the rows back as they were, or answers 409 when they changed since. This is the
  same `op_id` the queue without a network needs ([mobile-client.md](mobile-client.md)).

### The shell

- Another address, `/calendario/`, on the same server, with its own page, name and icon. It is a second page of the
  same build (`ninho/telas`), so the login, the request to the server, the colours and the shared pieces are the same
  code, not copies. `ninho/telas/src/calendario/` holds the rest.
- The ninho's bottom bar does not have the module, and the calendar does not show the ninho's.
- On the iPhone it goes to the home screen from Safari, like ninho. A home-screen app keeps its own cookies, so each app
  probably asks who you are once (to be seen on the phone, df-8j22x.19).
- On Android it becomes a second installed app once the first version is good in the browser (df-8j22x.30).

### The screens

Phone only; no PC layout.

| Screen | Shows |
| --- | --- |
| Hoje | overdue, reminders, to-dos, then the hours of the day |
| Semana | seven days on top with colour marks, the tapped day's list below |
| Mês | the month's grid with the marks, the tapped day's list below |
| Sem data | to-dos with no day, to drag to one of the next seven |

- Marks: filled is a compromisso, outlined an afazer, a dot a lembrete.
- "+" on every screen asks title, type and when; the rest is under "Mais opções".
- The filter is Todos, Meus or the other person. Seen through the other, the hours come first (when they are busy), then the
  to-dos; reminders fold into one line.
- The person shows as an initial, never by colour: the colour is the tag's.
- Each person chooses whether the app opens in Hoje, Semana or Mês; the phone keeps it.

### Without a network

The first version shows what the phone already had and turns off creating and changing (df-8j22x.29). The queue comes later.

### Google, last

Events only, pulled, with the read-only scope: nothing is ever created or changed there (df-8j22x.31, df-8j22x.32). An
event comes in as a compromisso with Google's mark, or as a lembrete when it lasts whole days and is marked free. Only what Google does not
have can be changed here, the tag and the hiding, and both survive the next pull; any other change is 409.

## Owners

- The module owns the `calendario_*` tables, `/api/calendario` and `ninho/telas/src/calendario/`, and nothing else.
- Google owns what came from it; the app owns the rest.
- ninho shows nothing of the calendar for now. How it will is not decided.

## Check

To be written with each piece, by the bead that builds it:

- `tests/ninho/test_calendario.py`: the three types, periods, overdue, undo, and the property that no route gives the
  other person the title or the id of a hidden item.
- `tests/ninho/test_calendario_repeticao.py`: expanding a range equals joining its days one by one; "este e os
  próximos" changes nothing before it; undo gives the same series back.
- `tests/ninho/test_rotas_protegidas.py` and `test_modulos_amarrados.py` cover it as a module; the second one lets this module
  be out of the ninho's bottom bar, because its screens are in another shell.
- `ninho/telas/e2e/calendario.spec.ts`: the screens in a real browser at phone size.

## Left to the implementer

Names of columns and of files inside the module, how the exceptions are stored, how long `calendario_operacoes` keeps a
change, and how the hour grid is drawn. No calendar library: the prototype needed none.

## Decision

Lucas, 2026-12-21, each in its bead:

- What an item is, with no deadline and no "plano" (a folder of items; it can come later): df-8j22x.9.
- Both see everything; a switch hides an item completely: df-8j22x.10. No password or PIN guards it: the login stays the name
  alone, and the house trusts each person to use their own. Entering as the other shows what they hid; that is accepted.
- Phone only; each person chooses the opening screen; notifications are out for now (df-xf9nv): df-8j22x.11.
- Overdue and repetition: df-8j22x.12.
- One tag per item with a colour; steps; no lists, projects or priority: df-8j22x.13.
- The four screens and navigation modelled on well-known apps (Google Calendar, Fantastical, Things, Todoist): df-8j22x.14.
- The shell, what works without a network, and Google last: df-8j22x.15.

The session's choices, open to change when building shows better: RRULE expanded on the server, the `op_id` behind
undo, the second page in the same build, and steps that start over at each repetition (ask Lucas in df-8j22x.27).

## Order of construction

1. One item end to end, in use on the phones: df-8j22x.16, .17, .18, .19.
2. Done and overdue (.20), editing and hiding (.21), Semana and Mês (.22), Sem data (.23).
3. Tags (.24), repetition (.25, .26), steps (.27), search and settings (.28).
4. Without a network (.29), Android (.30), and Google at the end (.31, .32).
