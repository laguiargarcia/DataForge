---
topic: "Telas do ninho / App no celular"
read_when: "When changing anything a person sees in the ninho on the phone (login, Compras, Desejos, Agenda, Finanças), its build (ninho/telas/dist, not versioned), or the ninho visual identity"
code:
  - ninho/identidade
  - ninho/telas
status: pronto
---

# Telas do ninho / App no celular

## What it does, and what not

- One React + TypeScript + Vite + Tailwind front, sized for an iPhone, in `ninho/telas`. The ninho
  server hands out its build `ninho/telas/dist` at `/` (`ninho/servidor/app.py::tela`;
  `vite.config.ts:8` builds with `base: './'`).
- Its parts are the boxes below: [Casca](casa.telasNinho.casca.md) (page, login, bar),
  [Comum às telas](casa.telasNinho.comumTelas.md) (request, read/re-read, Logo) and one screen per
  module: [Compras](casa.telasNinho.listaTelas.md), [Desejos](casa.telasNinho.desejosTelas.md),
  [Agenda](casa.telasNinho.agendaTelas.md), [Finanças](casa.telasNinho.financasTelas.md). The admin's control panel, which says whose each
  account is, is part of the shell.
- Every screen follows the visual identity in `ninho/identidade/README.md` (logo, colours, fonts,
  what is still open); where its colours and fonts live in the code: [the shell](casa.telasNinho.casca.md), "Page".
- It keeps no local copy of the data: the screens read the server and need the network (Lista, Desejos and
  Agenda: `src/dados.ts:3-6`; offline is the target, below). Only the chosen Desejos part and the
  run id of an apply stay on the device, in `localStorage` (`src/desejos/api.ts::lerParteGuardada`, `::guardarParte`,
  `src/financas/Transacoes.tsx::Transacoes`).

## Rules and invariants

- `dist/` is not versioned (df-n8ac.56.2): the deploy and the CI job `telas-ninho`
  build it on the spot, with the node of `.node-version` (22, the one installed in WSL; moved by hand);
  `windows-smoke` takes `telas-ninho`'s build (artifact `telas-dist`), because prod's screens are
  built on Linux too: `deploy.sh` builds in WSL. No two source files may differ only in case, or the
  build breaks on a disk that ignores case (`tests/test_ci_telas_build.py`, df-n8ac.56.8).
  A dev worktree has no `dist/` until someone runs `npm ci && npm run build` in `ninho/telas`; without
  it the server answers 404 at `/`. `telas-ninho` checks the build with `scripts/ci_telas_build.py` (`--installed` for a wheel's):
  the page asks only for files the build holds and its icons are `icone-64.png` and `icone-180.png`.
- Tailwind scans only `src/`, never the built `dist/` (`src/index.css:7-8`).
- Brand blue is never text; text uses the derived dark tones (`ninho/identidade/README.md`, "Text
  needs a darker colour").

## How to run and test

The commands (`npm ci`, `npm test`, `npm run build`, `npm run test:e2e`, `npm run dev`) and what the
browser test needs are in [commands.md, "The ninho screen"](../commands.md). Unit tests sit next to
the code (`src/**/*.test.ts`; a component test is a `.test.tsx` that renders it with Testing Library in
jsdom against a fake `fetch`, e.g. `src/financas/Transacoes.test.tsx`); the browser tests are `e2e/entrar.spec.ts`, `e2e/painel.spec.ts`, `e2e/tela.spec.ts` and `e2e/agenda.spec.ts`,
local only, against `scripts/dev/esqueleto.py` (`playwright.config.ts:51-53`).

## Known traps

- The browser test runs Chromium with the iPhone size; WebKit needs system libraries this machine
  lacks (`playwright.config.ts::navegador`).
- A new front makes Sonar fail on new-code coverage: `bd memories sonar-front-novo-cobertura-e-e2e`.
- What a screen reads is done only after the prod server served it (df-p0pu).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| owner, other person → telas (use it on the phone; `arquitetura/componentes-telas.c4::donoHoje->cascaHoje`, `::outraHoje->cascaHoje`) | none |
| telas → ninho (downloads the build, calls `/api` over HTTPS on Tailscale; `arquitetura/hoje.c4::telasNinhoHoje->ninhoHoje`) | [people-and-visibility](../architecture-v2/people-and-visibility.md), "The session"; each screen doc names its route's contract |
| telas → modules (`/api/lista`, `/api/desejos`, `/api/agenda`); `/api/financas` goes to the server core | each module's box doc, linked from the screen docs |

Target (`casaAlvo.appCelularAlvo`): the same front opened as an app from the home screen; the server
reads and serves the build (`arquitetura/componentes-alvo.c4::nucleoAlvo->appCelularAlvo`) and the app reads and sends the
queue of changes (`arquitetura/alvo.c4::appCelularAlvo->servidorAlvo`); with a
[local copy and queue](casa.appCelular.copiaLocal.md) that the [agenda screen](casa.telasNinho.agendaTelas.md) will read too;
how it works offline is the open decision df-8x0m.23.8.
