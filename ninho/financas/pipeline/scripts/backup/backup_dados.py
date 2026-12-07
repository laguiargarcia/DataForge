# backup_dados.py — task `backup` (DataForge df-sgyf): copia o que não tem reposição para um zip
# datado fora do repo. Só data/raw (o Pluggy devolve pouco histórico), data/edicao.db (categorias e
# regras editadas) e a pasta da conexão extratos (os PDFs do banco, df-z4fh.5; ninho-dados/extratos) não se refazem; cleansed se reconstrói do
# raw, menos cleansed.holding_identities (a identidade de cada holding, df-jppv.1), que vai no zip
# (df-jppv.9); curated é recriado a cada run. A pasta de extratos e a tabela de identidades (lago de
# antes da df-jppv.1) podem não existir ainda: o zip vai sem elas.
# A conexão banco_app (df-8x0m.23.20.11) é o banco do app da casa (pessoas, lista, desejos), que também não se
# refaz e mora fora do workspace; onde ele não existe (dev) o zip vai sem ele e a saída diz. As edições
# estão num dos dois bancos (`onde`, df-8x0m.23.14.10): o que as tem é exigido, o outro vai se existir (df-our8y).
# Flat, top-to-bottom. --destino é relativo à raiz do workspace (vale igual no WSL e no Windows).
import argparse
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.regras.edicao import onde

parser = argparse.ArgumentParser()
parser.add_argument("--destino", required=True)        # pasta dos zips, relativa ao workspace
parser.add_argument("--manter", type=int, required=True)  # quantos zips mais novos ficam
args = parser.parse_args()
if args.manter < 1:
    raise SystemExit("--manter precisa ser pelo menos 1")

raw = _connection_root("raw")
edicao = _connection_root("edicao")
extratos = _connection_root("extratos")
identidades = _connection_root("cleansed") / "holding_identities"
if not raw.is_dir():
    raise SystemExit(f"raw não encontrado: {raw}")
ninho = _connection_root("banco_app").resolve()
tem_ninho = ninho.is_file()
edicoes = onde(ninho, edicao)
if not edicoes.is_file():
    raise SystemExit(f"as edições não foram encontradas: {edicoes}")   # sqlite3.connect criaria um banco vazio

destino = (_workspace_root() / args.destino).resolve()
destino.mkdir(parents=True, exist_ok=True)
nome = f"getfinance-{datetime.now(timezone.utc):%Y-%m-%dT%H%M%S-%fZ}.zip"   # UTC: ordena igual em qualquer máquina
parcial = destino / f"{nome}.parcial"

with tempfile.TemporaryDirectory() as tmp:
    # Cópia consistente mesmo com o app escrevendo: a API de backup do sqlite, não um copy do arquivo.
    bancos = ({"edicao.db": edicao} if edicao.is_file() else {}) | ({"ninho.db": ninho} if tem_ninho else {})
    for nome_no_zip, banco in bancos.items():
        origem = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)
        copia = sqlite3.connect(Path(tmp) / nome_no_zip)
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
        for nome_no_zip in bancos:
            z.write(Path(tmp) / nome_no_zip, nome_no_zip)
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
print(f"backup: {destino / nome} ({len(arquivos_raw)} arquivos de raw + {'edicao.db' if 'edicao.db' in bancos else 'sem edicao.db'} + "
      f"{len(arquivos_extratos)} extrato(s) + {'holding_identities' if arquivos_identidades else 'sem holding_identities'} + "
      f"{'ninho.db' if tem_ninho else 'sem ninho.db'}, as edições em {'ninho.db' if edicoes == ninho else 'edicao.db'}, {tamanho_mb:.1f} MB)"
      f" | {len(antigos)} antigo(s) apagado(s), ficam {args.manter}")
