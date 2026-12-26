---
topic: Calendar contract (ninho_calendario, the house's calendar and task app; what an item is, its data, its routes, its own shell)
read_when: Building or changing anything of the calendar (the module calendario, /api/calendario, the /calendario/ screens), asking how an item, a repetition, a tag or a hidden item works, or bringing Google Calendar in
related_issues: [df-8j22x, df-8j22x.7, df-8j22x.9, df-8j22x.10, df-8j22x.11, df-8j22x.12, df-8j22x.13, df-8j22x.14, df-8j22x.15]
code:
  - ninho/calendario
  - ninho/telas/calendario
  - ninho/telas/public/calendario
  - ninho/telas/src/calendario
status: pronto
---

# Calendar contract: ninho_calendario

A starting plan, not a frozen spec (see `README.md`). `ninho_calendario` is one phone app that does
what Google Calendar and Google Tasks do in two: the hours of the day and what is left to do, on the
same screen. It is a module of the house server like the others ([server-modules.md](server-modules.md))
with a shell of its own. Built so far: the server creates an item and answers the days and the stamp (df-8j22x.16), marks an afazer done
and undoes (df-8j22x.20), changes and deletes an item and hides it from the other (df-8j22x.21), and keeps the tags (df-8j22x.24); the front has the shell (df-8j22x.17) and the screen Hoje, which shows a day, creates an item
(df-8j22x.18), marks, reschedules an overdue one and undoes (df-8j22x.20), edits, deletes and hides, with the filter by person on every screen (df-8j22x.21), the screens Semana and Mês (df-8j22x.22) and Sem data (df-8j22x.23), and the tags with their colours (df-8j22x.24).
The server also keeps and expands what repeats (df-8j22x.25); no screen makes one yet (df-8j22x.26).
What each route takes and answers today: `docs/commands.md`, "The calendar". The rest is in the children of df-8j22x.

The screens were approved by Lucas as a prototype with invented data:
[calendar-prototype.html](calendar-prototype.html) (open the file in a browser). It is the reference
for looks and gestures while the screens are built, and is deleted with the last of them (df-8j22x.28).
Where it and this contract differ, the contract wins.

## What crosses

### An item

One record with a type. Two questions give the type: does it take up time, and does it have to be done?

| Type (`ninho/calendario/itens.py::TIPOS`) | Takes up time | Has a done box | When |
| --- | --- | --- | --- |
| `compromisso` | yes | no, it passes by itself | a start and an end time, the end on the same day or a later one, or whole days with neither |
| `afazer` | no | yes | a day, a period, or no date at all |
| `lembrete` | no | no, it only informs | a day or a period |

- **There is no deadline field.** "Until Friday" is a period that ends on Friday. An afazer of a period
  shows in Hoje on every day of it, discreet, highlighted on the last one, and leaves when done.
- An afazer not done by its last day is **overdue**: it stays in Hoje, under Atrasados, until someone
  marks, moves or deletes it. Its date never changes by itself. A compromisso and a lembrete are never overdue.
- An afazer that is **done** shows on the day it was done (its first day, when it was done before it) and, when it is of a single
  day, also on that day: one of yesterday done today is in both (`ninho/calendario/itens.py::_periodos`). The other days of a period no longer show it. One with no date shows on the day it was done, and in Sem data only until that day ends. The day it was done is the day in the house.
- An item belongs to one person or to both. Both see and change everything, except what is hidden.
- **Hidden:** the person who hides an item is the only one who sees it. For the other it does not
  exist: no route returns it, not even as "busy", its id answers 404, and the other's stamp does not move with it.
  Only an item that is one's own alone can be hidden (422 otherwise). Whoever sees an item may also make it their own and hide it, as they may delete it (Lucas, df-8j22x.38). The server does the hiding; a screen never receives an item it must not show.
- An item has at most one tag and takes the tag's colour. Tags belong to the house: anyone makes, renames, recolours
  or deletes one, among the six colours of `ninho/telas/src/listas.tsx::CORES`. A tag's name is seen by
  both even when every item on it is hidden. Deleting a tag leaves its items without a colour; undoing the deletion gives it back to them.
- An afazer may have steps: a text and a box, with no date and no owner.
- Every item keeps where it came from (`origem`, `id_externo`) from the first version, so Google comes in
  without a migration.

### Repetition

- The rule is stored as an RRULE text (every N days, weeks on chosen days, months or years, with an
  optional last day), and the server expands it (`ninho/calendario/repeticao.py`, with `python-dateutil`); the phone only receives the days asked for.
  The field is `repete`. The server writes the rule its own way (`ninho/calendario/repeticao.py::valida`): N goes from 1 to 99, a series starts and ends between 1900 and 2199,
  one by weeks starts on the first chosen day from `de` on, and an occurrence lasts less than 42 days.
- A day that a month does not have becomes the month's last: rent on the 31st falls on 30 April, a
  29 February on the 28th. A plain `BYMONTHDAY=31` skips the month, so for a day above 28 the rule lists every day
  from 28 to it and takes the last: `BYMONTHDAY=28,29,30;BYSETPOS=-1` for the 30th, one more for the 31st, and
  `BYMONTH=2;BYMONTHDAY=28,29;BYSETPOS=-1` for a yearly 29 February.
- Weeks start on Sunday (`WKST=SU`), which matters for "every 2 weeks".
- An occurrence is named by the day the rule gives it, the day it starts. Done marks, steps and exceptions (the days that are not in the series) hang on that day.
- Changing or deleting an occurrence asks for the reach. **Só este**: the occurrence leaves the series and,
  when changed, becomes an item of its own. **Este e os próximos**: the series ends the day before and a new one starts there.
  **Todos**: the series itself changes. No reach deletes a done mark; one on a day the changed rule no longer gives stops showing.
  A series left with no occurrence is deleted.
- A new day for an occurrence, with the last two reaches, takes the others along (`ninho/calendario/repeticao.py::movida`), and the one touched is on the day asked for: by days, all move as many;
  by weeks, only that day of the week changes, and the others go along when it goes to another week; by months or years, all go to the new day of
  the month. The last one stays the last, and what had left the series does not come back. A new rule sent in the same change is followed as it is.
- An overdue series shows once: only its last occurrence before today counts, and none when the series has one today, done or
  not, or when a later one, up to today, left the series. So marking, changing or deleting one never brings up an older one.
- **Depois de feito** (afazer only, 1 to 999 days, the field `depois_de_feito`) is not a rule: marking it done moves the item to that day plus N days. The mark
  hangs on the day it was done, and the item shows there too. Only the last mark can be taken away, and the item goes back to its day.

### Time

Days are plain dates and times are local times of the item's zone (`America/Sao_Paulo` unless
Google says another). A compromisso with hours starts on its first day at the start time and ends on its last day at the
end time, which must come after: a dinner from 20:00 to 00:30 ends the day after. With no last day sent it ends on the
day it starts. It shows on every day it touches; one that ends at 00:00 does not touch that last day.

The server says what "today" is; the phone never does the time-zone arithmetic.

### Tables

In the app database, with the module's prefix, created on first use:

| Table | Holds |
| --- | --- |
| `calendario_itens` | the item: type, title, days, times, zone, owner, who hid it, tag, repetition, origin and external id |
| `calendario_feitos` | an occurrence marked done, when and by whom |
| `calendario_excecoes` | a day of the rule that is not in the series: an occurrence that left it, or where it was cut |
| `calendario_passos`, `calendario_passos_feitos` | the steps of an afazer, and which are done in each occurrence |
| `calendario_etiquetas` | the tags: name and colour |
| `calendario_operacoes` | what each change replaced, by its `op_id` |
| `calendario_google` | each person's authorization and how far the last pull got (with Google, df-8j22x.31) |

### Routes

Under `/api/calendario/`, behind the session and the module `calendario`:

- `GET /dias?de&ate`: for each day (at most 42, a month's grid), its items already expanded and in order; the
  overdue ones (`atrasados`, the one that waits longest first) only when today is among the days; and what day today is. The three dated screens read only this.
- `GET /sem-data`: the afazeres with no date, the oldest first, to do and done today; and what day today is.
- `GET /busca?q`, `GET /etiquetas`, `GET /carimbo` (changes when something the person
  sees changes: an open screen re-reads on it, so what one phone makes shows on the other).
- `POST /itens`, `PATCH` and `DELETE /itens/{id}` (with the reach and the occurrence when it repeats),
  `PUT` and `DELETE /itens/{id}/feito`, and the routes of steps and tags.
- **Every write takes or makes an `op_id`** and answers it. The same one sent twice is applied once, and
  `POST /desfazer` with it puts the rows back as they were, or answers 409 when they changed since. This is the
  same `op_id` the queue without a network needs ([mobile-client.md](mobile-client.md)).
- `PATCH` changes only the fields it is sent, and the item that results has to be valid as a new one would; `de` without `ate` is that
  one day. A hidden item given to someone else is 422 unless the same change shows it. `de` null takes the
  date out, only of an afazer. The mark of an afazer hangs on its first day; of one with no date, on none (`ocorrencia` null).
- `POST /etiquetas`, `PATCH` and `DELETE /etiquetas/{id}` (`ninho/calendario/etiquetas.py`) take an `op_id` as an item does, and the same
  `POST /desfazer` undoes them. An item only gets a tag that is there (422). Every read answers none for a tag that is gone.

### Undo

How a change is kept and undone (`ninho/calendario/operacoes.py`). The server can undo any change; the screens offer it only for a deletion (df-8j22x.52):

- Two changes to the same item: the last to reach the server wins. Undoing is the exception, because it brings back an older state:
  it never goes over a newer change, of either person. It answers 409, touches nothing, and the screen says so.
- What counts as changed since: for a mark, that same mark, or the item now on another day or no longer an afazer; for a creation, an edit or a deletion, the item,
  all its marks and what left its series, and the same of the item a change to part of a series made. So undoing a creation or an edit is refused once the other person has marked the item.
- An afazer already done changes neither day nor type (409), only the rest: the mark hangs on its day, and the other person may have just made it. Deleting takes the mark along, and undoing brings both
  back. A mark sent for a day the item no longer has is 409 too: the screen that sent it was showing the old day.
- For a tag, only the tag itself counts: not the items that have it. Deleting one does not write in its items, so that no undo of an item is
  refused because of it and nothing is written in an item hidden from who deletes; the id stays there and reads as none, also through an
  edit of the item that does not touch the tag, so the tag is back in it when the deletion is undone.
- Marking one already done keeps who marked it first and when. The answer says it changed nothing (`mudou` false), the same each time
  that `op_id` is sent, and the screen says it was already so.
- An `op_id` belongs to who made the change: the other person gets 404 for it. With another change it is 409. The `op_id` of a
  creation is the item's id, and so is that of a change to "só este" or "este e os próximos", which makes a new item.
- Sent again after it was undone, a change is not applied again; undoing twice undoes once.
- An item hidden after the other person changed it is 404 for that person, for undoing and for sending the change again too. A
  deletion sent again is the exception: it answers its `op_id` whatever became of the item, so it says nothing about it.
- A change is kept for 30 days (`operacoes.py::GUARDADA`); an older one can no longer be undone.

### The shell

- Another address, `/calendario/`, on the same server, with its own page, name and icon. It is a second page of the
  same build (`ninho/telas`), so the login, the request to the server, the colours and the shared pieces are the same
  code, not copies. `ninho/telas/src/calendario/` holds the rest: `Casca.tsx::Casca` is the bar of the four screens (`::ABAS`) and
  the button with the initial of who is in, which every screen puts in its header (`Cabecalho.tsx::Cabecalho`): it opens a sheet with
  Trocar de pessoa (`Casca.tsx::Conta`). Who is in and "Quem é você?" come from `ninho/telas/src/sessao.tsx::useSessao`. When the session ends, by itself or by Trocar de pessoa, whoever enters next starts in Hoje. Someone without the module sees a notice and Trocar de pessoa.
- The filter (`Filtro.tsx::Filtro`) is under the title of every screen, with one choice for all of them: Todos, Meus and each other
  person of the house. It is kept while the app is open and goes back to Todos when the session ends.
- The page is `ninho/telas/calendario/index.html`, with its icons and manifest in `ninho/telas/public/calendario/` (how the
  icon is made: `ninho/identidade/README.md`, "Logo"). `/calendario` answers a redirect to `/calendario/` (`ninho/servidor/app.py::tela`).
- The phone's back goes from another screen to Hoje, and from Hoje leaves the app, by the ninho's rule
  ([Casca](../caixas/casa.telasNinho.casca.md), "The phone's back"; `ninho/telas/src/voltar.ts::useCasca`).
- The ninho's bottom bar does not have the module, and the calendar does not show the ninho's.
- On the iPhone it goes to the home screen from Safari, like ninho. Opened from there, it did not ask
  who you are again (seen by Lucas on the iPhone, df-8j22x.19).
- On Android it becomes a second installed app once the first version is good in the browser (df-8j22x.30).

### The screens

Phone only; no PC layout.

| Screen | Shows |
| --- | --- |
| Hoje | overdue, reminders, to-dos, then the hours of the day |
| Semana | seven days on top with colour marks, the tapped day's list below |
| Mês | the month's grid with the marks, the tapped day's list below |
| Sem data | to-dos with no day, to drag to one of the next seven |

Hoje, Semana and Mês are one component with one chosen day (`ninho/telas/src/calendario/TelasComData.tsx::TelasComData`, what differs in
`::VISTAS`): the day tapped in Mês is the one Semana and Hoje open on, and the Hoje button of the header goes back to today.

Semana (`Semana.tsx::Semana`) and Mês (`Mes.tsx::Mes`) as built:

- Each day is a button with its number and up to four marks (`Marcas.tsx::DiaComMarcas`), on the chosen day over a light ground, where their colours show; a done afazer has none, and the filter holds for
  the marks too. A day not read yet is dimmed and says so to a screen reader; it does not pass for a free one. Below is the tapped day in the same groups as in Hoje (`Dia.tsx::UmDia`), with the hours as rows, not the strip.
- Weeks start on Sunday. The seven days of Semana stay in view, in the header, while the list scrolls. The grid of Mês has whole weeks (`dias.ts::gradeDoMes`), four to
  six, with the days of the months beside it in grey; six weeks are the 42 days `GET /dias` answers at most, so Mês reads nothing beyond them.
- The arrows and the finger, also over the days, change the week, on the same weekday, or the month, on its day 1, or on today in today's month.

Hoje as built:

- One day at a time, moved by the arrows or by sliding the finger. It reads a week to each side of it (Semana too), and again when the stamp
  changes, when the page comes back to view and at midnight (`ninho/telas/src/dados.ts::useDados`), then every half a minute while the
  server's today is not the phone's. The phone's date only guesses which days to ask for first: what today is comes in the answer. A
  day of another year says its year (`dias.ts::curto`, `::diaLongo`). The now line does use the phone's clock (`dias.ts::doAparelho`).
- Order: Atrasados, reminders, A fazer, Horários, Feitos. In Horários the compromissos that take the whole day come first, as rows, also one with
  hours that began before the day and ends after it. Below them, the strip of the hours (`Horas.tsx::Horas`), drawn only when
  something has hours that day: those that overlap go side by side (`::faixa`), and one that passes midnight takes in each day only
  the part that is of that day. Tapping an empty hour creates a compromisso that starts there.
- Atrasados shows only today, each with the day it was for ("era para ontem") and Remarcar; on its own past day the same afazer is
  under A fazer. Feitos is collapsed at the end, with how many there are, and closes again when the day changes.
- An afazer has a circle (`Linha.tsx::Linha`). A tap fills it at once, before the answer; the row stays a moment and then goes to
  Feitos, where the same circle takes the mark away. A second tap while the change is on its way does nothing. If it fails, or no answer comes
  within `api.ts::ESPERA`, the circle goes back and a message under the title says which one and why (`marcar.ts::useMarcar`). It stays, whatever other
  notice comes, until the person closes it or taps that circle again. An undo that fails is said there too.
- When the row that has the focus leaves, the focus goes to the circle now in its place, or the last of that list, or the title of
  Feitos (`foco.ts::useFocoQueFica`). A tap that left no focus on the row moves none.
- Remarcar opens a sheet (`Remarcar.tsx::Remarcar`): Hoje, Amanhã, the next Monday (not on a Sunday, when it is Amanhã) and another
  day, never one that passed; or Sem data, which takes the date out. It takes the item to that one day, also when it was of a period.
  The same day tapped again after no answer is the same change; after another day it is a new one. The notice says the day the server
  answered.
- Every change that got its answer ends in a notice above the "+" (`ninho/telas/src/desfazer.tsx::useDesfazer`). Only the one of a deletion has Desfazer (decided by Lucas, df-8j22x.52): creating, marking,
  Remarcar, dragging and editing just say what changed; what was a mistake is put right by unmarking, editing or deleting the item. A deletion whose answer was lost has no Desfazer once the sheet is closed (accepted by Lucas, df-8j22x.39). An undo that got no
  answer is offered again; one the server refused is not.
- "+" opens the sheet (`Criar.tsx::Criar`, the form `Formulario.tsx::Formulario` in `Folha.tsx::Folha`): title, type and when, with no shortcut to a day (Lucas took them out in use, df-8j22x.36). The keyboard comes up with
  it, so the sheet starts in its place instead of sliding up: with the field still off the screen, the iPhone pushes everything up (df-8j22x.35). "Dia inteiro" swaps the hours of a
  compromisso for De and Até, which a lembrete always has, and an afazer unless "Sem data" is on. Moving the start hour moves the end with it and keeps
  the duration (`Formulario.tsx::comInicio`). An end hour that is not after the start is on the next day: the
  sheet says so and sends that day as `ate` (`Formulario.tsx::itemDe`), because the server does not guess it. "Mais opções" says
  whose it is (Meu, the other, Nós dois), only when it is Meu whether to hide it, and the tag; an item starts as of the person in the filter,
  else of who creates it. The id is made on the phone, one for
  each content: sending the same item again after a lost answer saves it once.
- A tap on an item opens its sheet to read only (`Ver.tsx::Ver`): title, type, when, whose, hidden, tag, done, and the button Editar (Lucas asked
  for it in use, df-8j22x.46). Editar turns the same sheet into the form filled in, with "Mais opções" open, Salvar and Apagar (`Editar.tsx::Editar`). Salvar sends only the group
  the person touched (the title; type and when; whose and hidden; the tag), so what the other changed meanwhile in the rest stays; with nothing touched
  it only closes. After Apagar, Desfazer brings the item back as it was when deleted. The same content sent again after no answer is the same change (`mandados.ts::useMandados`). A compromisso with hours of
  several days, which the sheet cannot make, keeps its length when moved. A hidden item has a crossed-out eye in its row.
- The tags are chosen, created, changed and deleted in the same form (`Etiquetas.tsx::Etiquetas`): a tap chooses one, another takes it off, and
  "Editar etiqueta" is for the chosen one. What is done to a tag counts at once, without waiting for the item, and is said in
  the sheet, with Desfazer only for a deleted tag, because the notice of the screen is behind it; it goes when the sheet closes. Only what changed in the tag is sent, as in the item. An item whose tag
  the other person deleted meanwhile is saved without one.
- With the other person in the filter: Horários de <name> first, then Atrasados, A fazer, the reminders in one collapsed line, and Feitos.
- While the item is being sent nothing closes the sheet or changes it, the phone's back included, so what was typed is not lost and a
  failure is seen; after `api.ts::ESPERA` with no answer the sheet says so, and the person can send it again.

Sem data as built (`ninho/telas/src/calendario/SemData.tsx::SemData`):

- The next seven days, today first, stay in the header with their marks; below, the afazeres with no date, then Feitos, those done today.
- Each one to do has two short lines at the end of its row. The finger takes it by them to one of the seven days
  (`ninho/telas/src/calendario/puxar.tsx::usePuxar`): the day under the finger is filled, and letting go moves the item there; let go elsewhere, nothing changes. It leaves
  the list before the answer and stays out until a reading that has it on the day (`ninho/telas/src/calendario/levar.ts::useLevar`);
  when the change fails it comes back, with a message under the title. Taken to the same day again after an answer was lost, it is the same change.
- Who does not drag taps the item, then Editar: "Sem data" off asks for the day.
- A tap on one of the seven days opens Hoje on it (the chosen day is the shell's, `ninho/telas/src/calendario/Casca.tsx::Casca`).
- "+" here starts as an afazer with no date.

In every screen:

- Marks: filled is a compromisso, outlined an afazer, a dot a lembrete.
- The tag's light colour fills (the block in the strip, the circle of a done afazer, the chosen tag); its dark tone draws what is thin (the
  marks, the bar, the dot, the circle). Without a tag they are neutral. The tones: `ninho/identidade/README.md`, "List colours".
- "+" on every screen asks title, type and when; the rest is under "Mais opções".
- The filter, on every screen, is Todos, Meus or the other person; an item of both shows in all three. Seen through the other, the hours come first (when they are busy), then the
  to-dos; reminders fold into one line.
- The person shows as an initial, never by colour: the colour is the tag's.
- Each person chooses whether the app opens in Hoje, Semana or Mês; the phone keeps it.

### Without a network

The first version shows what the phone already had and turns off creating and changing (df-8j22x.29). The queue comes later.

### Google, last

Events only, pulled, with the read-only scope: nothing is ever created or changed there (df-8j22x.31, df-8j22x.32). An
event comes in as a compromisso with Google's mark. The server pulls when a screen asks and the last pull is some minutes old. Only what Google does not
have can be changed here, the tag and the hiding, and both survive the next pull; any other change is 409.

## Owners

- The module owns the `calendario_*` tables, `/api/calendario` and `ninho/telas/src/calendario/`, and nothing else.
- Google owns what came from it; the app owns the rest.
- ninho shows nothing of the calendar for now. How it will is not decided.

## Check

Written with each piece, by the bead that builds it:

- `tests/ninho/test_calendario.py`: the three types, periods, the whole day, the house's today, overdue, done, a new day, no date, editing, deleting, undo (also against the other
  person's change and at the same time), the hidden item and the tags; as properties, undoing gives back the rows exactly (the tags too), nothing done to a hidden item
  reaches the other person, no route answers the other person its title or id, and an afazer not done is always on today's screen from its first day on.
- `tests/ninho/test_calendario_repeticao.py`: the rules, the three reaches, overdue and "depois de feito"; as properties, expanding a range equals joining its days one by one, "este e os
  próximos" changes nothing before it, an occurrence taken to another day is on it, and undo gives the same series back.
- `tests/ninho/test_rotas_protegidas.py` and `test_modulos_amarrados.py` cover it as a module; the second one lets this module
  be out of the ninho's bottom bar, because its screens are in another shell.
- `ninho/telas/e2e/calendario.spec.ts`: the screens in a real browser at phone size (the shell, Hoje, Semana, Mês and Sem data: creating the three
  types, the day tapped in Mês and its marks, the finger over the week and the month, both at 320 px, the other phone, several days, past midnight, the finger, the sheet, marking, undoing, rescheduling an overdue one, dragging one with no date to a day, editing, deleting, a tag's colour in the day and in the month, and what one hides not showing on the other phone). The tests beside the code in
  `ninho/telas/src/calendario/` cover the day arithmetic, the strip and each piece against a fake server (`servidorFalso.ts`).

## Left to the implementer

Names of columns and of files inside the module, how the exceptions are stored, and how the hour grid is drawn. No calendar library: the prototype needed none.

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

The session's choices, not Lucas's, open to change when building shows better: RRULE expanded on the server, the `op_id`
behind undo, the second page in the same build, only one's own item can be hidden, a day the month lacks becomes its last,
"só este" makes the changed occurrence an item of its own, a series with an occurrence today shows no overdue one, tags
are changed by anyone, and steps start over at each repetition (ask Lucas in df-8j22x.27). To ask in df-8j22x.31: whether a
whole-day event marked free in Google (a birthday, a holiday) should come in as a lembrete.

## Order of construction

1. One item end to end, in use on the phones: df-8j22x.16, .17, .18, .19.
2. In this order: done and overdue (.20), editing, hiding and the filter (.21), Semana and Mês (.22), Sem data (.23).
3. Tags (.24), repetition (.25, .26), steps (.27), search and settings (.28).
4. Without a network (.29, after the common part that df-4x4ht splits), Android (.30), and Google at the end (.31, .32).
