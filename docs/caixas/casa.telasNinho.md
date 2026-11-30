---
topic: "Telas do ninho / App no celular"
read_when: "When changing anything a person sees in the ninho on the phone (login, Compras, Desejos, Finanças), its build in ninho/telas/dist, or the ninho visual identity"
code:
  - ninho/identidade
  - ninho/telas
status: pronto
---

# Telas do ninho / App no celular

## What it does, and what not

- One React + TypeScript + Vite + Tailwind front, sized for an iPhone, in `ninho/telas`. The ninho
  server hands out its committed build `ninho/telas/dist` at `/` (`ninho/servidor/app.py:41`,
  `vite.config.ts:5-11` builds with `base: './'`).
- Its parts are the boxes below: [Casca](casa.telasNinho.casca.md) (page, login, bar),
  [Comum às telas](casa.telasNinho.comumTelas.md) (request, read/re-read, Logo) and one screen per
  module: [Compras](casa.telasNinho.listaTelas.md), [Desejos](casa.telasNinho.desejosTelas.md),
  [Finanças](casa.telasNinho.financasTelas.md).
- Every screen follows the visual identity in `ninho/identidade/README.md` (logo, colours, fonts,
  what is still open); its colours live as Tailwind tokens in `ninho/telas/src/index.css:13-30`.
- It holds no data: every screen reads the server and needs the network (`src/dados.ts:3-6`;
  offline is the target, below).

## Rules and invariants

- The committed `dist/` must be the build of `src/`: CI job `telas-ninho` fails otherwise
  (`.github/workflows/ci.yml:194-224`). Run `npm run build` and commit `dist/` with any `src/` change.
- Tailwind scans only `src/`, never the committed `dist/` (`src/index.css:7-8`).
- Brand blue is never text; text uses the derived dark tones (`ninho/identidade/README.md`, "Text
  needs a darker colour").

## How to run and test

The commands (`npm ci`, `npm test`, `npm run build`, `npm run test:e2e`, `npm run dev`) and what the
browser test needs are in [commands.md, "The ninho screen"](../commands.md). Unit tests sit next to
the code (`src/**/*.test.ts`); the browser tests are `e2e/entrar.spec.ts` and `e2e/tela.spec.ts`,
local only, against `scripts/dev/esqueleto.py` (`playwright.config.ts:52-56`).

## Known traps

- The browser test runs Chromium with the iPhone size; WebKit needs system libraries this machine
  lacks (`playwright.config.ts:5-7`).
- A new front makes Sonar fail on new-code coverage: `bd memories sonar-front-novo-cobertura-e-e2e`.
- What a screen reads is done only after the prod server served it (df-p0pu).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| ninho server → telas (serves `dist` at `/`) | [server-modules](../architecture-v2/server-modules.md) |
| telas → ninho server (`/api/entrar`, `/api/sair`, `/api/eu`, `/api/pessoas`) | [people-and-visibility](../architecture-v2/people-and-visibility.md), "The session" |
| telas → modules (`/api/lista`, `/api/desejos`, `/api/financas`) | each module's box doc, linked from the screen docs |

Target (`casaAlvo.appCelularAlvo`): the same front opened as an app from the home screen, with a
[local copy and queue](casa.appCelular.copiaLocal.md) and an [agenda screen](casa.appCelular.agendaTelas.md);
how it works offline is the open decision df-8x0m.23.8.
