---
topic: "ninho.db"
read_when: "When changing, backing up or inspecting the app database of ninho: people, sessions, the list, the wishlist and the calendar"
code:
  - ninho/servidor/banco.py
status: pronto
---

# ninho.db

The app database of ninho: one SQLite file named by `NINHO_BANCO`, holding what people typed,
the finance edits included (`docs/architecture-v2/server-modules.md`). It is not in the repository and cannot be
rebuilt.

## What it holds, what it does not

| Tables | Owner |
| --- | --- |
| `pessoas`, `sessoes` | [núcleo](casa.ninho.servidor.md) (`ninho/servidor/pessoas.py::_TABELA`, `ninho/servidor/sessoes.py::_TABELA`) |
| `lista_listas`, `lista_itens`, `lista_operacoes` | [lista](casa.ninho.lista.md) (`ninho/lista/itens.py::_TABELA_LISTAS`, `::_TABELA`, `::_OPERACOES`) |
| `desejos_desejos`, `desejos_anotacoes`, `desejos_presentes`, `desejos_listas`, `desejos_operacoes` | [desejos](casa.ninho.desejos.md) (`ninho/desejos/desejos.py::_TABELAS`, `::_TABELA_LISTAS`, `::_OPERACOES`) |
| `calendario_itens`, `calendario_feitos`, `calendario_excecoes`, `calendario_etiquetas`, `calendario_operacoes` | calendar (`ninho/calendario/itens.py::_TABELAS`, `ninho/calendario/etiquetas.py::TABELA`, `ninho/calendario/operacoes.py::TABELA`; `docs/architecture-v2/calendar.md`) |
| `financas_extratos_enviados`, `financas_divisoes` | [finanças](casa.ninho.financasNinho.md) (`ninho/financas/extratos.py::_TABELA`, `ninho/financas/divisoes.py::_TABELA`); not edits, the pipeline reads neither |

- The finance edits are tables of this file too, each named `financas_<table>` (df-oh8va); the
  server and the pipeline find it by the workspace's `banco_app` connection
  (df-8x0m.23.14.10, df-mqlg5.1; `docs/architecture-v2/edits.md`, "Where the edits are").

## Rules and invariants

- Each module creates its own tables on first use and touches no other module's tables
  (`docs/architecture-v2/server-modules.md`, "What crosses").
- The server creates the file, never its folder: a path whose folder does not exist, or that names a
  folder, is a 503 (`ninho/servidor/banco.py::caminho`), and so is a file that is not SQLite
  (`ninho/servidor/dependencias.py::conexao`). A wrong file name in an existing folder creates a new
  empty database (`ninho/servidor/banco.py::aberto`): its `pessoas` table starts empty, so the screen has nobody to offer at "Quem é você?".
- Only the server and `python -m ninho pessoas` write to it, on the same machine
  (`ninho/servidor/banco.py:1-4`).
- There is no password (df-szrn9): a file from when there was one loses the column of its hashes
  the first time it is opened (`ninho/servidor/pessoas.py::_tabela`). A session token is never
  stored, only its SHA-256 (`ninho/servidor/sessoes.py::_hash`).

## How to run and test

Set `NINHO_BANCO=<a folder that exists>/ninho.db` (`docs/commands.md`, "ninho house server").
The `banco` fixture (`tests/ninho/conftest.py::banco`) gives each test its own file with the fake
people ana and beto; `test_pessoas.py` opens its own (`tests/ninho/test_pessoas.py::arquivo`) and `test_esqueleto.py` one in the skeleton's folder (`tests/ninho/test_esqueleto.py::esqueleto`).

## Known traps

- In prod it is `<WIN>\ninho-dados\ninho.db`, outside the workspace (`docs/commands.md, "Updating prod"`).
  Read it there only read-only, or not at all: it cannot be rebuilt.
- The weekly job `backup` zips it, found as `../../ninho-dados/ninho.db` from the workspace
  (the `banco_app` entry of `ninho/financas/pipeline/connections/connections.yaml::connections`); how it copies it and what a
  missing file does: [backup](casa.pipeline.backupDados.md). No copy off this disk yet: it waits until v2 is stable (Lucas, 2026-12-01; df-8x0m.19).

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Núcleo, lista, desejos, calendário → here | `docs/architecture-v2/server-modules.md` (Tables) |
| CLI de pessoas → here, without the server | `docs/architecture-v2/people-and-visibility.md` |
| Backup job → here (read) | none written; `backup_dados.py::origem` |

## Target

Same file as the box `casaAlvo.bancoAppAlvo` (contract `docs/architecture-v2/edits.md`), which already holds
the finance edits. What is left is outside it: the copy off this disk (df-8x0m.19) and the seed, which leaves
the pipeline (df-8x0m.23.77).
