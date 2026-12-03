# conferir_publicadas.py — task `conferir_publicadas` (df-8x0m.23.45.2). Flat, top-to-bottom.
# The last check of each job that writes a published table: compares the published tables of the
# `target` connection (curated) with their declared schema (report/publicadas.py) and exits 1 naming
# each difference, so the run ends `failed` (published-tables.md, "Check"). `tabelas` (comma-separated)
# limits it to the tables the job rebuilds: a table another job writes is checked by that job, so a
# difference it will fix does not fail this one. Without `tabelas`, every published table.
import argparse
import sys
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
sys.path.insert(0, str(Path(__file__).parent.parent / "report"))
from publicadas import PUBLICADAS, conferir

parser = argparse.ArgumentParser()
parser.add_argument("--target", required=True)   # curated
parser.add_argument("--tabelas", default=",".join(PUBLICADAS))
args = parser.parse_args()

tabelas = args.tabelas.split(",")
fora_da_lista = sorted(set(tabelas) - set(PUBLICADAS))
if fora_da_lista:
    raise SystemExit(f"conferir_publicadas: fora da lista de publicadas: {', '.join(fora_da_lista)}")

# Each line of conferir starts with its table: "tabela: ..." or "tabela.coluna: ...".
diferencas = [linha for linha in conferir(_connection_root(args.target))
              if linha.split(":")[0].split(".")[0] in tabelas]
for linha in diferencas:
    print(linha)

if diferencas:
    print(f"conferir_publicadas: {len(diferencas)} diferença(s) entre o lago e o esquema declarado")
    raise SystemExit(1)

print(f"conferir_publicadas: as {len(tabelas)} tabelas publicadas conferem com o esquema declarado")
