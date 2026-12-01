---
topic: Operations contract (how the ninho server stays on, how a deploy stops and starts it, how dev and prod differ, who is told when the pipeline fails)
read_when: Changing how the ninho server starts on the prod machine, what a deploy does to a running server, where a backup is written, or how a failed job or a data warning reaches a person; building the automatic deploy
related_issues: [df-8x0m.23.9, df-8x0m.23.66, df-8x0m.23.67, df-8x0m.23.68, df-8x0m.23.58, df-8x0m.19, df-hsey, df-ahua.3.2, df-8x0m.23]
code:
  - scripts/prod
status: pronto
---

# Operations contract: the prod machine ↔ what runs on it

A starting plan, not a frozen spec (see `README.md`). Decided by Lucas on 2026-12-01
(df-8x0m.23.9); the `## Decision

Lucas, 2026-12-01:

- **The server starts with the machine, by the Task Scheduler**, and comes back by itself after a
  crash ("ok"; df-8x0m.23.66). He registers the task once at a real Windows console if it needs
  his credentials.
- **The deploy stops and starts the server by itself** ("sim"), with about a minute down, a smoke
  test and a rollback (df-8x0m.23.67). The automatic deploy comes after it (df-8x0m.23.58).
- **No third environment** ("isso"): dev on synthetic data, new screens tried on prod.
- **No backup off the disk for now**: "backup so quando tudo tiver estavel e funcionando". The
  weekly zip on the same disk stays; the copy elsewhere is asked again when v2 is stable
  (df-8x0m.19).
- **A notice inside the app is enough** ("ok"): the pipeline writes it (df-hsey), the finance
  screen shows it (df-8x0m.23.68); no message leaves the house.
