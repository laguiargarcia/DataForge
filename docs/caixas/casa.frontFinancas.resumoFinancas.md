---
topic: "Resumo do mês"
read_when: "Working on the C4 box casaHoje.frontFinancasHoje.resumoFinancasHoje or the code it covers"
code:
  - workspaces/GetFinance/apps/financas/src/resumo.ts
status: esboço
gerado: sha256-595d9606a079c83a542e322f8a312f47021cb79c146047ecb43a0c513370f498
---

# Resumo do mês

Sketch (`status: esboço`), written by `python3 scripts/arquitetura/docs.py esbocar` from the C4 model (`arquitetura/`). Write the real doc over it and set `status: pronto`.

| Element | Kind | Technology |
| --- | --- | --- |
| `casaHoje.frontFinancasHoje.resumoFinancasHoje` | componente | TypeScript |

`casaHoje.frontFinancasHoje.resumoFinancasHoje`: Funções puras: escolhe as linhas do mês nas tabelas do report e as transações de cada categoria, e formata valores e meses; as regras estão no pipeline

Code: `workspaces/GetFinance/apps/financas/src/resumo.ts`.
