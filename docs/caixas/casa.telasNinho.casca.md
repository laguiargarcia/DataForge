---
topic: "Casca"
read_when: "When changing the 'Quem é você?' entry screen, who-is-in, the bottom bar, the Ajustes page and what is in it, the Trocar de pessoa button, the ?tela= address, the Listas module that joins Compras and Desejos, the admin's control panel, what the phone's back undoes, or adding a module screen"
code:
  - ninho/telas/index.html
  - ninho/telas/public
  - ninho/telas/src/admin
  - ninho/telas/src/Ajustes.tsx
  - ninho/telas/src/App.tsx
  - ninho/telas/src/Aviso.tsx
  - ninho/telas/src/Entrar.tsx
  - ninho/telas/src/eu.ts
  - ninho/telas/src/index.css
  - ninho/telas/src/TelaDeListas.tsx
  - ninho/telas/src/main.tsx
  - ninho/telas/src/sessao.tsx
status: pronto
---

# Casca

## What it does, and what not

- **Page.** `index.html` (cream `theme-color`, the two icons of `public/`) loads `main.tsx`, which
  mounts `App` with `index.css` and, beside it, the new-version notice that registers the service worker and shows over the header
  (`src/guarda/Versao.tsx::Versao`, of the [local copy](casa.appCelular.copiaLocal.md)) (`index.html:1-16`, `src/main.tsx:1-12`). The colours and fonts in
  `src/index.css:13-30` are those of `ninho/identidade/README.md`, its surface tones `faixa`, `linha`
  and `ativa` included (`src/index.css:22-24`; df-f1x0); titles fall back to a system
  serif until Migra is licensed (`src/index.css:28-29`).
- **Who is in.** Before mounting any screen the shell asks `GET /api/eu`; a 401 means nobody, and
  "Quem é você?" shows (`src/eu.ts::lerEuOuNinguem`, `src/sessao.tsx::useSessao`, `::SemNinguem`). The calendar's shell, another
  page of the same build ([calendar.md](../architecture-v2/calendar.md), "The shell"), uses the same two.
- **Who is in, without a network** (df-4x4ht.6). Every answer of `/api/eu` is kept on the device (the record of the
  [local copy](casa.appCelular.copiaLocal.md), `src/guarda/copia.ts::lembrarQuemEntrou`), a new name included, and the shell shows that person's screens only after
  it is kept: a page closed right after and opened without a network would come in as whoever the device remembered
  before, with that person's copies. The wait has its own deadline (`src/sessao.tsx`, `PRAZO_DE_LEMBRAR`): a device whose
  storage never answers still opens with a network. The question goes out
  with a deadline of 4 s (`src/eu.ts`, `PRAZO`, the same the Android shell waits). When the server does not answer
  (no network, the deadline, a 5xx), who logged in last on this device stays in, with their modules; with nobody
  remembered the shell says "Entrar no ninho pede rede" with "Tentar de novo" (after a 5xx, that the ninho answered
  with an error: the network is fine). When the network returns (`online`) or
  the app comes back to the front, and the last question had no answer, the shell asks again without showing a wait:
  an answer replaces who is in, a 401 leads to "Quem é você?", and no answer changes nothing. When the answer is
  another person (another page of this browser changed person: the cookie is one for all), the shell asks once more
  showing the wait, as in any change of person, so the module screens of who was in are unmounted (the chosen
  module and the open Ajustes stay, as after a 401). While the shell shows a wait (the first question, "Tentar de
  novo") no silent question goes out: that one decides, and when it ends without an answer after the network
  returned in the meantime, one silent question follows. A 401 of
  any request and Trocar de pessoa erase who the device remembers.
- **The queue of who is in** (df-4x4ht.4). With somebody in, the shell turns the sending of that person's queue on
  and off when they leave (`src/guarda/rede.ts::useEnvio`), counts how many of their changes wait and gives it to
  the screens for the "no network" notice in each header's corner (`::useEsperam`, `::Esperam`), and mounts the
  changes the server refused over the page (`src/guarda/Recusadas.tsx::Recusadas`). What each does:
  [local copy](casa.appCelular.copiaLocal.md) (`src/App.tsx::App`).
- **Quem é você?** (df-szrn9: no password, the house's private network is the door). `Entrar` reads
  the people of the house (`GET /api/pessoas`, open without a session) and shows one button per
  person; one touch opens that person's session, which the device keeps in its cookie. Two quick
  touches make one request. It has its own notices for no network, for an empty house and for a name
  nobody has any more, which reads the people again (`src/Entrar.tsx::Entrar`).
  `entrar` calls `fetch` directly, not `pedir`: a 401 there is a name nobody has, not a lost session
  (`src/eu.ts::entrar`).
- **Modules.** `MODULOS` lists the screens; only the person's modules show and mount
  (`src/App.tsx::MODULOS`, `::App`, `src/eu.ts::permitidos`). A person with none sees a notice and Trocar de pessoa
  (`src/App.tsx::App`).
- **Ajustes** (df-kzeez, approved by Lucas on 2026-12-14). What is not daily use leaves the bar and the
  parts of Finanças for one page: a gear (`aria-label` "Ajustes") in the corner of every module's header,
  beside the logo, opens it (`src/Canto.tsx::Canto`, given `abrir` by the shell through
  `::AjustesDaCasca`). It covers the screen and the bar and has three sections
  (`src/Ajustes.tsx::Ajustes`): **Finanças** (Categorias, Conferência, Extratos, Bancos, O que mudou, for whoever has the
  module; `::PARTES_DOS_AJUSTES`; and, for the admin only, "Ver as finanças de", the selector of whose finances
  the Finanças screen shows, df-hncv6: [Finanças](casa.telasNinho.financasTelas.md), "De quem"), **Casa** (the Painel, admin only) and **Conta** (the name of who is in, in a field they change themselves, `src/Ajustes.tsx::Nome`: Salvar lights up with a different name, the server's refusal stays under the field, and the new name is the shell's at once, `src/eu.ts::trocarNome`; and Trocar de pessoa).
  An entry opens its page with "‹ Ajustes" above its title instead of the parts' row, and with the logo but
  no gear in the corner, since that button already leads to them (`src/Canto.tsx::TituloDosAjustes`, df-fjyxz); that button and the phone's back take the person to the start
  screen with the Ajustes open over it (`src/App.tsx::App`, `voltarAosAjustes`). The Painel of an admin
  with no modules is the start screen itself and has no way back to the Ajustes. The Ajustes close with
  their Voltar or the phone's back, back to the screen they opened over, at the scroll it had.
  A screen can flag an entry that needs attention (df-fjyxz): `alertar(parte, sim)` of `src/Canto.tsx::AjustesDaCasca` keeps the
  set `alertas` in the shell (emptied at each login and Sair); while it is not empty the gear has a small red dot
  (`src/Canto.tsx::Bolinha`) and the description "Há o que conferir nos Ajustes.", and the flagged entry has the same
  dot beside its name and its own description (`src/Ajustes.tsx::PARTES_DOS_AJUSTES`, `alerta`). Two entries flag, both
  from Finanças ([Finanças](casa.telasNinho.financasTelas.md)): the Conferência (the accumulated difference) and the
  Bancos (a bank connection of the person that stopped updating, df-qrc49.9).
- **Admin's control panel** (df-8x0m.23.6.8.9). The `Painel` (`?tela=admin`) is `soAdmin` in
  `MODULOS`: it mounts for whoever `/api/eu` says has the admin mark, with or without modules, never
  for anyone else (`src/eu.ts::permitidos`). It is not on the bar: it opens from the Casa section of the
  Ajustes, or from the address. `src/admin/Painel.tsx::Painel` shows the last backup and the last deploy
  (below). Whose each account is left the panel for the Bancos part of Finanças (df-qrc49.11:
  [Finanças](casa.telasNinho.financasTelas.md), "Bancos").
- **Backup and deploy, at the top of the panel** (df-fghwr). `src/admin/Saude.tsx` reads
  `GET /api/admin/saude` and shows the last backup and the last deploy that went through, by day and time
  ("Último backup em 13/12 às 10:02, 12,3 MB."; prod behind main: "desde 14/12 às 08:10"; df-xca50).
  A pending item stays highlighted until a success clears it (`src/admin/saudeLogica.ts::linhaBackup`,
  `::linhaDeploy`): a backup that failed, none recorded, or the last good one more than `DIAS_SEM_BACKUP`
  (8) days old (weekly on Sunday, plus a day); a deploy that failed and is not tried again, or prod behind
  main for more than `HORAS_SEM_DEPLOY` (2) hours, the limit of `scripts/prod/deploy_status.py`. Without
  `deploy.json` (a dev clone) nothing is asked of the deploy. Nothing is sent outside the house.
- **Trocar de pessoa**, in the Conta section of the Ajustes: it ends this device's session and leads to "Quem é você?". Two taps (the second within 4 s, `src/DoisToques.tsx::DoisToques`, [Comum às telas](casa.telasNinho.comumTelas.md)),
  then the page leaves at once, with or without the server's answer (`src/sessao.tsx::useSessao`), and drops the screen, the month and
  the open Ajustes of who left (`src/App.tsx::App`, `encerrar`). Without an answer the session is still alive on the
  server and the cookie still holds, so the leave stays pending on the device (`localStorage`, `ninho.saida-pendente`)
  and is sent before the next question of who is in (`src/eu.ts::sair`, `::lerEuOuNinguem`): who left without a
  network does not come back in when it returns. While it is pending nobody is in on this device, whatever the device
  still remembers (`src/sessao.tsx`, `lembrado`): the page closed right after leaving may not have dropped the
  remembered person. Entering as someone clears it (`src/eu.ts::entrar`).
- It does not read any module's data; each screen does.

## Rules and invariants

- Every screen stays mounted and hidden; it gets `aberta`, `escolhida` (it is the module of the bar, even with
  the Ajustes on top; Finanças goes back to the Resumo of today when it stops being, df-0pqkt) and `eu`
  (`src/App.tsx::Modulo`, `::App`).
- `?tela=` is the shell's only part of the address, written through `src/voltar.ts::mudarEndereco`; a module the person lacks falls to the first
  one they have (`src/App.tsx::App`, `src/eu.ts::telaAberta`). One address is read once and removed: `?itemId=`, with which a bank's login
  comes back on a phone (df-qrc49.10). The shell then opens Finanças on its Bancos part, which registers the connection
  ([Tela de finanças](casa.telasNinho.financasTelas.md), Bancos).
- Each session opened or ended calls `sessaoMudou`, so a late 401 of the old session does not log out the
  new one ([Comum às telas](casa.telasNinho.comumTelas.md)).
- A new module is one entry in `MODULOS` (`src/App.tsx::MODULOS`). An entry may join several server modules (`de`):
  the person sees it when she has any of them (`src/eu.ts::permitidos`).
- **Listas** (df-75a62, `src/TelaDeListas.tsx::TelaDeListas`) joins the server modules `lista` and `desejos` in one
  item of the bar: each is a part, "Compras" ([Compras](casa.telasNinho.listaTelas.md)) and "Desejos"
  ([Desejos](casa.telasNinho.desejosTelas.md)), in a row of parts under the title, as in Finanças, and the person sees
  only the parts of the modules she has (with one, no row). Both stay mounted, only the open one shows. `?tipo=` keeps
  the part (absent: the first she has), outside the history. Switching parts, by the row or by sliding the finger
  sideways, is the shared one of [Comum às telas](casa.telasNinho.comumTelas.md), "The parts of a screen".
- The bottom bar holds only the modules that are not `soAdmin` (df-kzeez): Finanças and
  Listas fit without scrolling from the 320 px iPhone up (pills of `px-3`). It slides
  (df-8x0m.23.76): each module item has at least its natural width and a fixed 16 px label; nothing
  shrinks to fit. While the items fit they share the spare width, so a person with one or two modules
  sees them spread as before. When they do not fit, the list of modules scrolls
  sideways by touch, with its scrollbar hidden and a fade (a mask, `src/index.css::.barra-deslizante`)
  on each edge that hides items, only on that edge.
- The bar brings an item fully into view, clear of the fade, when its screen opens, when it gets the
  keyboard focus and when the bar's width changes (a rotation): smoothly, unless the person asks for
  reduced motion. It scrolls the list itself, never the page (`src/App.tsx::trazer`,
  `::ListaDeslizante`, `::useBordas`).
- A scrolling list clips what passes its box, so the focus ring of the bar's items is drawn inside
  the button (`src/index.css::.barra-deslizante`).
- Not checked on WebKit here (only Chromium is installed): the mask during momentum scrolling and the
  hidden scroll indicator on iOS Safari are checked on a real phone.

## The phone's back (decision df-c0vna)

Lucas chose the Material pattern on 2026-12-14. The Android back button and the iPhone's back
gesture (in the installed app) undo what the person opened, one level at a time, and only then leave
the app (built in df-ezrzv, `src/voltar.ts`).

- **Modules.** Back from any module other than the first one the person has returns to that first
  one (the start screen); back from the start screen leaves the app. Switching modules does not pile
  up: going through three modules and pressing back once lands on the start screen, not on the
  previous module.
- **Inside a module, what has its own on-screen Voltar or Fechar closes with back**, before the
  module itself goes back: an open list returns to its index (the Listas index; the same for a
  Compras list and its index), an open wish closes, an open editor closes (a list's edit, a
  transaction or category row being corrected, an investment nickname), and a detail with its Voltar
  returns to the list it came from (a category of Resumo, an interval of Conferência). The Ajustes are a
  layer of the module they opened over (`src/voltar.ts::useVoltar` with its third argument); what opens
  from them (a part of Finanças, the Painel) is a layer that goes back to them, even when the address
  opened it directly.
- **What does not enter the history:** the parts of Finanças and the month. They are not in the address
  either (df-ys7ut: Finanças always opens on the Resumo of today's month), so back never steps through months or tabs.
- **How.** The history holds at most one entry above the page's own, a guard, while there is something
  to undo (a module other than the start one, or a layer open in the module on screen). Back takes the
  guard away; `popstate` undoes one step (the last layer of the module on screen, else the start
  module) and puts the guard back if something is left; with nothing left the shell drops the guard
  itself, so the next back leaves (`src/voltar.ts::sincronizar`, `::aoVoltar`). Each screen marks
  its layers with `useVoltar`, under the module the shell gives it (`::ModuloDaTela`, `src/App.tsx::App`);
  every address change goes through `src/voltar.ts::mudarEndereco`, which keeps the guard where it is.
- **The address still opens straight to the place.** `?tela=` opened
  directly opens the right screen; one press of back from there goes to the start screen
  (or leaves it, when it is the start screen) once the person has touched the page. Before the first
  touch back leaves: Chrome skips history entries a page adds before any touch, so the guard waits
  for it (`src/voltar.ts::tocou`).
- Options turned down: every change in the history (back would walk through months and tabs) and
  leaving it as it is (back leaves the app from anywhere).

## How to run and test

Commands: [commands.md, "The ninho screen"](../commands.md). Tests: `src/eu.test.ts`, `src/sessao.test.tsx` (the session with and without a network, over a fake server and a fake IndexedDB), `e2e/semrede.spec.ts` (in a browser with the service worker: the shell opens without a network with who logged in last, and who left without one does not come back in when it returns; the notice and a refused change),
`src/admin/saudeLogica.test.ts` (unit), `e2e/painel.spec.ts` (nobody else sees the panel, the admin with no module, the backup and deploy lines),
`e2e/entrar.spec.ts` ("Quem é você?", Trocar de pessoa through the Ajustes, session ended on the server, the sliding bar at the iPhone widths), `e2e/voltar.spec.ts` (the phone's back with `page.goBack()`, the Ajustes and what they open), the bar tests of
`e2e/tela.spec.ts` ("a barra embaixo abre a Lista…", "quem só tem a lista vê a barra…" and "deslizar o dedo de lado…") and the logo
and icons test "a página servida mostra o logo do ninho e tem os ícones da identidade".

## Known traps

- Every file of the build, the page and both icons included, opens without a session: "Quem é você?"
  is in it and Safari fetches the home-screen icon without cookies (`ninho/servidor/app.py::tela`,
  tested in `tests/ninho/test_telas.py::test_a_tela_abre_sem_login`). History: df-8x0m.23.29, from the old login.
- The entry screen first replaced the browser's login box, which was slow and saved nothing in the
  iPhone app (df-8x0m.23.31.5), with a name and password form; that form left with the password (df-szrn9).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Casca → ninho server (`/`, `/api/entrar`, `/api/sair`, `/api/eu`) | [people-and-visibility](../architecture-v2/people-and-visibility.md), "The session" |
| Casca (the panel) → ninho server (`/api/admin/saude`) | none; `ninho/servidor/saude.py` |
| Casca → Comum às telas (request, 401, Logo, the gear's context) | none; TS import |
| Casca → Compras, Desejos (both inside Listas), Finanças (mounts them) | none; TS import |
| Desejos → Casca (the `Eu` type) | none; TS import |
| The owner and the other person → Casca: open the page on the phone (`arquitetura/componentes-telas.c4::donoHoje->cascaHoje`, `::outraHoje->cascaHoje`) | [people-and-visibility](../architecture-v2/people-and-visibility.md) |

Target (`cascaAlvo`): knowing who is in and opening screens without network is df-4x4ht.
