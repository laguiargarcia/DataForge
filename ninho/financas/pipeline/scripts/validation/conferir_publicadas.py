# conferir_publicadas.py — task `conferir_publicadas` (df-8x0m.23.45.2). Flat, top-to-bottom.
# The last check of each job that writes a published table: compares every published table of the
# `target` connection (curated) with its declared schema (ninho/financas/publicadas/__init__.py) and exits 1 naming
# each difference, so the run ends `failed` (published-tables.md, "Check"). Every job that runs it rebuilds
# every published table (finance_daily, finance_demo, refazer; df-5exw.13).
import argparse
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.publicadas import PUBLICADAS, conferir

parser = argparse.ArgumentParser()
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

diferencas = conferir(_connection_root(args.target))
for linha in diferencas:
    print(linha)

if diferencas:
    print(f"conferir_publicadas: {len(diferencas)} diferença(s) entre o lago e o esquema declarado")
    raise SystemExit(1)

print(f"conferir_publicadas: as {len(PUBLICADAS)} tabelas publicadas conferem com o esquema declarado")
