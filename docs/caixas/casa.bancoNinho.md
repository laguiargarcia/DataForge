---
topic: "ninho.db"
read_when: "When changing, backing up or inspecting the app database of ninho: people, sessions, the list and the wishlist"
code:
  - ninho/servidor/banco.py
status: pronto
---

# ninho.db

The app database of ninho: one SQLite file named by `NINHO_BANCO`, holding what people typed that
is not finance (`docs/architecture-v2/server-modules.md`). It is not in the repository and cannot be
rebuilt.

## What it holds, what it does not

| Tables | Owner |
| --- | --- |
| `pessoas`, `sessoes` | [núcleo](casa.ninho.servidor.md) (`ninho/servidor/pessoas.py:36-43`, `sessoes.py:19-26`) |
| `lista_itens` | [lista](casa.ninho.lista.md) (`ninho/lista/itens.py:9-17`) |
| `desejos_desejos`, `desejos_anotacoes`, `desejos_presentes` | [desejos](casa.ninho.desejos.md) (`ninho/desejos/desejos.py:26-46`) |

- Not the finance edits: those stay in the workspace's `data/edicao.db` until the workspace moves
  to `ninho/financas` (df-8x0m.23.14; `docs/architecture-v2/edits.md`).

## Rules and invariants

- Each module creates its own tables on first use and touches no other module's tables
  (`docs/architecture-v2/server-modules.md`, "What crosses").
- The server creates the file, never its folder: a path whose folder does not exist is a 503
  (`ninho/servidor/banco.py:1-8`, `20-26`). A wrong file name in an existing folder creates a new
  empty database (`banco.py:34`): its `pessoas` table starts empty, so nobody can log in.
- Only the server and `python -m ninho pessoas` write to it, on the same machine
  (`ninho/servidor/banco.py:1-4`).
- A password is never stored, only its scrypt hash; a session token never, only its SHA-256
  (`pessoas.py:1-9`, `sessoes.py:1-9`).

## How to run and test

Set `NINHO_BANCO=<a folder that exists>/ninho.db` (`docs/commands.md`, "ninho house server").
The `banco` fixture of `tests/ninho/conftest.py:89-97` gives each test its own file with the fake
people ana and beto; `test_pessoas.py` opens its own (`tests/ninho/test_pessoas.py:24-32`) and `test_esqueleto.py` one in the skeleton's folder (`tests/ninho/test_esqueleto.py:7`).

## Known traps

- In prod it is `<WIN>\ninho-dados\ninho.db`, outside the workspace (`docs/commands.md, "Updating prod"`).
  Read it there only read-only, or not at all: it cannot be rebuilt.
- The weekly job `backup` copies it with SQLite's backup API, found as `../../ninho-dados/ninho.db`
  from the workspace (`workspaces/GetFinance/jobs/backup/job.yaml:6-14`,
  `workspaces/GetFinance/scripts/backup/backup_dados.py:33-46`); a missing file is left out of the zip,
  not an error, and the output line says `sem ninho.db` (`backup_dados.py:6`, `34`, `43`, `74-75`). No copy off this disk yet (df-8x0m.23.9).

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Núcleo, lista, desejos → here | `docs/architecture-v2/server-modules.md` (Tables) |
| CLI de pessoas → here, without the server | `docs/architecture-v2/people-and-visibility.md` |
| Backup job → here (read) | none written; `backup_dados.py:41-46` |

## Target

Becomes part of the one app database (box `bancoAppAlvo`, doc `docs/architecture-v2/edits.md`),
together with the finance edits (df-8x0m.23.14).
