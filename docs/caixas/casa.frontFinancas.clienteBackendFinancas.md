---
topic: "Cliente do backend e edição"
read_when: "When changing how the Finanças front calls its backend, or the texts of a rule's effect and the pending strip"
code:
  - workspaces/GetFinance/apps/financas/src/edicao.ts
status: pronto
---

# Cliente do backend e edição

`src/edicao.ts`: the HTTP client of the [backend's routes](casa.financas.rotasFinancas.md) and the
texts that go with it.

## What it does, and what not

- `pedir(metodo, caminho, corpo)`: `fetch` of `api/<caminho>`, relative to the page; a non-2xx becomes
  `ErroEdicao` with the backend's `detail` and the status; 204 answers `undefined` (`src/edicao.ts:36`, `:49-56`).
- The calls: `lerEdicao`, categories, rules (answers the effect), corrections, explanations,
  `aplicar`, `andamento` (`src/edicao.ts:58-89`).
- Texts: a rule's effect (`textoEfeito`, `:97`), the pending strip (`textoFaixa`, `:118-129`) and the
  next strip state from a run (`faseDoAndamento`, `:131-135`).
- It does not decide what is valid: the backend refuses.

## Rules and invariants

- A typed value becomes one path segment: `encodeURIComponent` plus `.` → `%2E`, so `.`/`..` never
  route elsewhere (`src/edicao.ts:38-40`).
- A `Blob` goes raw with its own Content-Type (the PDF); anything else goes as JSON (`src/edicao.ts:42-47`).

## How to run and test

`npm test` (`src/edicao.test.ts`), in the app folder.

## Known traps

- The relative `api/` only works under a page URL ending in `/` (`src/edicao.ts:34-35`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Casca, Telas, Extratos, Transações → Cliente | none; TS import |
| Cliente → API: the proxy `/apps/<ws>/financas/api` | [workspace-layout.md](../workspace-layout.md), "Writing a backend" |
