# backup_dados.py — task `backup` (DataForge df-sgyf): copia o que não tem reposição para um zip
# datado fora do repo. Só data/raw (o Pluggy devolve pouco histórico), o banco do app da casa (a conexão
# banco_app, fora do workspace: pessoas, lista, desejos e as edições de finanças; df-8x0m.23.20.11, df-mqlg5.1)
# e a pasta da conexão extratos (os PDFs do banco, df-z4fh.5; ninho-dados/extratos) não se refazem; cleansed
# se reconstrói do raw, menos cleansed.holding_identities (a identidade de cada holding, df-jppv.1), que vai
# no zip (df-jppv.9); curated é recriado a cada run. A pasta de extratos e a tabela de identidades (lago de
# antes da df-jppv.1) podem não existir ainda: o zip vai sem elas. Sem raw ou sem o banco do app o job falha.
# Flat, top-to-bottom. --destino é relativo à pasta de estado do workspace (DATAFORGE_WORKSPACE_STATE; sem ela,
# a raiz do workspace), como as conexões; vale igual no WSL e no Windows.
import argparse
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--destino", required=True)        # pasta dos zips, relativa à pasta de estado
parser.add_argument("--manter", type=int, required=True)  # quantos zips mais novos ficam
args = parser.parse_args()
if args.manter < 1:
    raise SystemExit("--manter precisa ser pelo menos 1")

raw = _connection_root("raw")
extratos = _connection_root("extratos")
identidades = _connection_root("cleansed") / "holding_identities"
if not raw.is_dir():
    raise SystemExit(f"raw não encontrado: {raw}")
ninho = _connection_root("banco_app").resolve()
if not ninho.is_file():
    raise SystemExit(f"o banco do app não foi encontrado: {ninho}")   # sqlite3.connect criaria um banco vazio

destino = (_state_root() / args.destino).resolve()
destino.mkdir(parents=True, exist_ok=True)
nome = f"getfinance-{datetime.now(timezone.utc):%Y-%m-%dT%H%M%S-%fZ}.zip"   # UTC: ordena igual em qualquer máquina
parcial = destino / f"{nome}.parcial"

with tempfile.TemporaryDirectory() as tmp:
    # Cópia consistente mesmo com o app escrevendo: a API de backup do sqlite, não um copy do arquivo.
    origem = sqlite3.connect(f"file:{ninho.as_posix()}?mode=ro", uri=True)
    copia_do_banco = Path(tmp) / ninho.name
    copia = sqlite3.connect(copia_do_banco)
    origem.backup(copia)
    copia.close()
    origem.close()

    # Sem o temporário de uma escrita de partição que morreu no meio (df-ahua.10.5): não é dado.
    arquivos_raw = sorted(f for f in raw.rglob("*") if f.is_file() and f.name != RAW_PARTITION_TEMP)
    arquivos_extratos = sorted(f for f in extratos.rglob("*") if f.is_file()) if extratos.is_dir() else []
    # A pasta Delta inteira (parquets e _delta_log): a tabela é pequena e só cresce por MERGE.
    arquivos_identidades = sorted(f for f in identidades.rglob("*") if f.is_file()) if identidades.is_dir() else []
    with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as z:
        for f in arquivos_raw:
            z.write(f, (Path("raw") / f.relative_to(raw)).as_posix())
        z.write(copia_do_banco, ninho.name)
        for f in arquivos_extratos:
            z.write(f, (Path("extratos") / f.relative_to(extratos)).as_posix())
        for f in arquivos_identidades:
            z.write(f, (Path("cleansed") / "holding_identities" / f.relative_to(identidades)).as_posix())

with zipfile.ZipFile(parcial) as z:
    corrompido = z.testzip()
if corrompido is not None:
    parcial.unlink()
    raise SystemExit(f"zip corrompido em {corrompido}; nada foi gravado")
parcial.replace(destino / nome)   # o zip só aparece com o nome final quando está completo

antigos = sorted(destino.glob("getfinance-*.zip"))[:-args.manter]
for velho in antigos:
    velho.unlink()

tamanho_mb = (destino / nome).stat().st_size / 1_000_000
print(f"backup: {destino / nome} ({len(arquivos_raw)} arquivos de raw + {ninho.name} + "
      f"{len(arquivos_extratos)} extrato(s) + {'holding_identities' if arquivos_identidades else 'sem holding_identities'}, "
      f"{tamanho_mb:.1f} MB)"
      f" | {len(antigos)} antigo(s) apagado(s), ficam {args.manter}")
