---
topic: "Telas do ninho / App no celular"
read_when: "When changing anything a person sees in the ninho on the phone (Quem é você?, Compras, Desejos, Finanças), its build (ninho/telas/dist, not versioned), or the ninho visual identity"
code:
  - ninho/celular
  - ninho/identidade
  - ninho/telas
status: pronto
---

# Telas do ninho / App no celular

## What it does, and what not

- One React + TypeScript + Vite + Tailwind front, sized for an iPhone, in `ninho/telas`. The ninho
  server hands out its build `ninho/telas/dist` (`ninho/servidor/app.py::tela`). `vite.config.ts` builds two pages, with
  `base: './'`: ninho's at `/` and the calendar's at `/calendario/`, an app with a shell of its own
  ([calendar.md](../architecture-v2/calendar.md), "The shell").
- Its parts are the boxes below: [Casca](casa.telasNinho.casca.md) (page, "Quem é você?", bar, Ajustes),
  [Comum às telas](casa.telasNinho.comumTelas.md) (request, read/re-read, Logo and the gear of the header),
  [Cópia local e fila](casa.appCelular.copiaLocal.md) (what a screen read, kept on the device per person, and the queue of changes made without a network; Compras and Desejos use both, Finanças the copy) and one screen per
  module: [Compras](casa.telasNinho.listaTelas.md), [Desejos](casa.telasNinho.desejosTelas.md) (both parts of "Listas" in the bar),
  [Finanças](casa.telasNinho.financasTelas.md). The admin's control panel, with the last backup and the last deploy, is part
  of the shell; whose each account is belongs to the Bancos part of Finanças. The calendar's folder,
  `src/calendario`, has its shell, the filter by person, the screens Hoje, Semana, Mês and Sem data, which create, edit, delete, hide, mark, reschedule, tag and undo, and the client of its routes ([calendar](../architecture-v2/calendar.md)).
- On Android the same screens open inside a Capacitor shell, `ninho/celular` (df-8x0m.23.8.3; why
  Capacitor: [mobile-client](../architecture-v2/mobile-client.md), "Decision"). The shell carries no
  screen of the app: its own start page (`www/`) asks once for the ninho address on the private
  network, keeps it on the phone (`localStorage`, `ninho/celular/www/casca.js::normalizarEndereco` accepts only an
  `https://<machine>.<tailnet>.ts.net` origin), waits until `/api/eu` answers below 500 (a 502 is
  `tailscale serve` with the server stopped, as during a deploy; the probe goes through the native
  `CapacitorHttp`, which reads the status) and then loads the server's page, so each deploy reaches the phone with no new APK and the session is the browser's.
  Without a network (df-4x4ht.19): the address that answered is kept as the one that already opened on this phone
  (`ninho.abriu` in `localStorage`), and from then on a start with no answer for 4 s (`::ligar`, time for Tailscale
  to come up) loads the address anyway, for the screens' service worker to serve what it kept (the service worker
  is df-4x4ht.5; that it serves inside the WebView is checked on her phone, df-4x4ht.17). When the address does not
  load, with nothing kept or an error status from the server, Capacitor shows the shell's own `www/erro.html`
  (`server.errorPath` in `ninho/celular/capacitor.config.json`; that page gets no plugin), whose "Tentar de novo"
  goes back to the start page; the start page then forgets that the address opened (`ninho/celular/www/casca.js::iniciar`) and waits for an
  answer as before, with the Tailscale help. An address that never answered on this phone always waits. On
  open and on each return to the app, `MainActivity.onStart` asks the Tailscale app to connect
  (`Tailscale.java`: the `com.tailscale.ipn.CONNECT_VPN` activity, the broadcast as fallback); the
  start page also offers the system's VPN screen, where she turns on Android's always-on VPN for
  Tailscale once (`ninho/celular/android/app/src/main/java/app/ninho/casa/RedePlugin.java`). The iPhone keeps opening the screens in Safari.
- Every screen follows the visual identity in `ninho/identidade/README.md` (logo, colours, fonts,
  what is still open); where its colours and fonts live in the code: [the shell](casa.telasNinho.casca.md), "Page".
- The files of the build are kept on the phone by a service worker, so both pages open without a network
  (df-4x4ht.5; how, the new-version notice and the traps: [local copy](casa.appCelular.copiaLocal.md)). It keeps
  no data.
- Compras works without a network (df-4x4ht.11, df-4x4ht.12, [its doc](casa.telasNinho.listaTelas.md)): the index and a list
  open from the [local copy](casa.appCelular.copiaLocal.md), and the changes to the lists and to the items wait in the queue.
  Desejos too (df-4x4ht.13, df-4x4ht.14, [its doc](casa.telasNinho.desejosTelas.md)): its index and a list open from
  the copy and the changes to a wishlist, to a wish and to the gift wait in the queue (df-4x4ht.18: the gift without
  showing done). Finanças shows the copy of each part already opened on the device (df-4x4ht.15, [its doc](casa.telasNinho.financasTelas.md));
  its edits and the apply need the network. What else stays on the device: who logged in last and a leave that did not reach
  the server ([the shell](casa.telasNinho.casca.md), "Who is in, without a network"), and the run id of an apply,
  in `localStorage` (`src/financas/Transacoes.tsx::Transacoes`). When the server does not answer, the corner of every
  screen's header says "Sem rede" (df-4x4ht.4: [local copy](casa.appCelular.copiaLocal.md)).

## Rules and invariants

- `dist/` is not versioned (df-n8ac.56.2): the deploy and the CI job `telas-ninho`
  build it on the spot, with the node of `.node-version` (22, the one installed in WSL; moved by hand);
  `windows-smoke` takes `telas-ninho`'s build (artifact `telas-dist`), because prod's screens are
  built on Linux too: `deploy.sh` builds in WSL. No two source files may differ only in case, or the
  build breaks on a disk that ignores case (`tests/test_ci_telas_build.py`, df-n8ac.56.8).
  `scripts/dev/new-worktree.sh` runs `npm ci` and `npm run build` in `ninho/telas` of each new
  worktree (df-hn86j): without `dist/` the server answers 404 at `/`. `telas-ninho` checks the build with `scripts/ci_telas_build.py` (`--installed` for a wheel's):
  both pages (the ninho's and the calendar's) are there, each asks only for files the build holds and its icons are `icone-64.png` and `icone-180.png`.
- The WebView of the shell opens only the saved server: the start page hands it to
  `RedePlugin.java` (`permitir`, `shouldOverrideLoad`) before loading it, and any other link opens in
  the phone's browser. There is no `allowNavigation` in `capacitor.config.json` on purpose: Capacitor
  would expose its bridge to those origins, and WebView origin rules take no `*.*.ts.net`; so the
  server's pages get no bridge, only the shell's own page does. Its APK is built by the CI job `apk-ninho`, never on this machine, and
  signed with one fixed key so each new APK installs over the last ([commands.md, "The Android
  shell"](../commands.md)); `ninho/celular` asks for Node 24 (the Capacitor CLI), not the 22 of
  `ninho/telas`.
- Tailwind scans only `src/`, never the built `dist/` (`src/index.css:7-8`).
- Brand blue is never text; text uses the derived dark tones (`ninho/identidade/README.md`, "Text
  needs a darker colour").

## How to run and test

The commands (`npm ci`, `npm test`, `npm run build`, `npm run test:e2e`, `npm run dev`) and what the
browser test needs are in [commands.md, "The ninho screen"](../commands.md). Unit tests sit next to
the code (`src/**/*.test.ts`; a component test is a `.test.tsx` that renders it with Testing Library in
jsdom against a fake `fetch`, e.g. `src/financas/Transacoes.test.tsx`); the browser tests are every `e2e/*.spec.ts`, against `scripts/dev/esqueleto.py` (`playwright.config.ts`, its `webServer`),
locally and in CI job `e2e-telas`, which also fails on a skipped test (df-t9lt) and, on a PR, runs
the tests the PR changed again and again (`e2e/mudados.mjs`, df-dht4f; commands.md has how).

## Known traps

- The browser test runs Chromium with the iPhone size; WebKit needs system libraries this machine
  lacks (`playwright.config.ts::navegador`).
- The browser tests run with service workers blocked, except `e2e/semrede*.spec.ts`
  (why: [local copy](casa.appCelular.copiaLocal.md), "Known traps").
- A new front makes Sonar fail on new-code coverage: `bd memories sonar-front-novo-cobertura-e-e2e`.
- What a screen reads is done only after the prod server served it (df-p0pu).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| owner, other person → telas (use it on the phone; `arquitetura/componentes-telas.c4::donoHoje->cascaHoje`, `::outraHoje->cascaHoje`) | none |
| telas → ninho (downloads the build, calls `/api` over HTTPS on Tailscale and sends the queue of changes; `arquitetura/hoje.c4::telasNinhoHoje->ninhoHoje`) | [people-and-visibility](../architecture-v2/people-and-visibility.md), "The session"; each screen doc names its route's contract |
| telas → modules (`/api/lista`, `/api/desejos`, `/api/calendario`); `/api/financas` goes to the server core | each module's box doc, linked from the screen docs |

Target (`casaAlvo.appCelularAlvo`): the same front opened as an app from the home screen; the server
reads and serves the build (`arquitetura/componentes-alvo.c4::nucleoAlvo->appCelularAlvo`) and the app reads and sends the
queue of changes (`arquitetura/alvo.c4::appCelularAlvo->servidorAlvo`), as today, with the
[local copy and queue](casa.appCelular.copiaLocal.md) that df-4x4ht built to the contract of
[mobile-client](../architecture-v2/mobile-client.md). The Android shell becomes a pure Kotlin app later (df-8x0m.23.8.2).
