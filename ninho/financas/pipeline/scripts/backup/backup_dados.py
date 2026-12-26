# backup_dados.py — task `backup` (DataForge df-sgyf): copia o que não tem reposição para um zip
# datado fora do repo. Só data/raw (o Pluggy devolve pouco histórico), o banco do app da casa (a conexão
# banco_app, fora do workspace: pessoas, lista, desejos e as edições de finanças; df-8x0m.23.20.11, df-mqlg5.1)
# e a pasta da conexão extratos (os PDFs do banco, df-z4fh.5; ninho-dados/extratos) não se refazem; cleansed
# se reconstrói do raw e curated é recriado a cada run, menos as duas tabelas de tabelas_delta: a identidade de
# cada holding (df-jppv.9) e o histórico de posições dos investimentos, que só acumula (df-rd0i0). A pasta de
# extratos e essas tabelas podem não existir ainda: o zip vai sem elas. Sem raw ou sem o banco do app o job falha.
# Flat, top-to-bottom. --destino é relativo à pasta de estado do workspace (DATAFORGE_WORKSPACE_STATE; sem ela,
# a raiz do workspace), como as conexões; vale igual no WSL e no Windows.
import argparse
import filecmp
import re
import sqlite3
import tempfile
import zipfile
import zlib
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--destino", required=True)        # pasta dos zips, relativa à pasta de estado
parser.add_argument("--manter", type=int, required=True)  # de quantas semanas (as mais novas com zip) fica cópia
args = parser.parse_args()
if args.manter < 1:
    raise SystemExit("--manter precisa ser pelo menos 1")

raw = _connection_root("raw")
extratos = _connection_root("extratos")
tabelas_delta = {
    "cleansed/holding_identities": _connection_root("cleansed") / "holding_identities",
    "curated/fact_investment_position": _connection_root("curated") / "fact_investment_position",
}
if not raw.is_dir():
    raise SystemExit(f"raw não encontrado: {raw}")
ninho = _connection_root("banco_app").resolve()
if not ninho.is_file():
    raise SystemExit(f"o banco do app não foi encontrado: {ninho}")   # sqlite3.connect criaria um banco vazio

destino = (_state_root() / args.destino).resolve()
destino.mkdir(parents=True, exist_ok=True)
nome = f"getfinance-{datetime.now(timezone.utc):%Y-%m-%dT%H%M%S-%fZ}.zip"   # UTC: ordena igual em qualquer máquina
parcial = destino / f"{nome}.parcial"

# Qualquer saída antes do rename, prevista ou não (disco cheio, origem sumida), não deixa .parcial para trás.
try:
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
        # A pasta Delta inteira (parquets e _delta_log): são pequenas, e a trava de execução do workspace não deixa
        # outro job escrever nelas durante a cópia.
        arquivos_delta = {f"{no_zip}/{f.relative_to(pasta).as_posix()}": f for no_zip, pasta in tabelas_delta.items()
                          for f in sorted(pasta.rglob("*")) if f.is_file()}
        # Nome dentro do zip -> arquivo de origem: o zip é escrito e conferido pelo mesmo mapa.
        conteudo = {(Path("raw") / f.relative_to(raw)).as_posix(): f for f in arquivos_raw}
        conteudo[ninho.name] = copia_do_banco
        conteudo |= {(Path("extratos") / f.relative_to(extratos)).as_posix(): f for f in arquivos_extratos}
        conteudo |= arquivos_delta
        with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as z:
            for no_zip, f in conteudo.items():
                z.write(f, no_zip)

        # Conferência da cópia (df-x53m1): restaura o zip numa pasta temporária, nunca sobre o dado real, e
        # compara cada arquivo com a origem; o banco restaurado ainda passa pelo integrity_check.
        restaurado = Path(tmp) / "restauracao"
        problemas = []
        try:
            with zipfile.ZipFile(parcial) as z:
                z.extractall(restaurado)   # lê cada entrada inteira e confere o CRC dela
        except (zipfile.BadZipFile, zlib.error) as erro:
            problemas.append(f"o zip não se restaura ({erro})")
        else:
            problemas += [f"{no_zip} não volta igual à origem" for no_zip, f in conteudo.items()
                          if not (restaurado / no_zip).is_file() or not filecmp.cmp(restaurado / no_zip, f, shallow=False)]
            try:
                with closing(sqlite3.connect(f"file:{(restaurado / ninho.name).as_posix()}?mode=ro", uri=True)) as banco:
                    integridade = [linha for (linha,) in banco.execute("PRAGMA integrity_check")]
            except sqlite3.DatabaseError as erro:
                integridade = [str(erro)]
            if integridade != ["ok"]:
                problemas.append(f"{ninho.name} restaurado falha no integrity_check: {'; '.join(integridade[:5])}")

    if problemas:
        raise SystemExit(f"conferência da cópia falhou, nada foi gravado; {len(problemas)} problema(s): {'; '.join(problemas[:5])}")
    parcial.replace(destino / nome)   # o zip só aparece com o nome final quando está completo
finally:
    parcial.unlink(missing_ok=True)

# De cada semana fechada fica só o último zip, para uma rodada à mão não empurrar para fora o de outra semana
# (df-x6b87). Na semana do zip de agora ficam todos: o tirado antes de mexer no raw não some na rodada seguinte.
# Só entra o nome que este script escreve: uma cópia renomeada fica.
zips = sorted(z for z in destino.iterdir() if re.fullmatch(r"getfinance-\d{4}-\d\d-\d\dT\d{6}-\d{6}Z\.zip", z.name))
semana = {z: date.fromisoformat(z.name[11:21]).isocalendar()[:2] for z in zips}
ultimo = {semana[z]: z for z in zips}
semanas = sorted(ultimo)[-args.manter:]
antigos = [z for z in zips if semana[z] != semana[destino / nome] and z not in [ultimo[s] for s in semanas]]
for velho in antigos:
    velho.unlink()

tabelas = " + ".join(pasta.name if pasta.is_dir() else f"sem {pasta.name}" for pasta in tabelas_delta.values())
tamanho_mb = (destino / nome).stat().st_size / 1_000_000
print(f"backup: {destino / nome} ({len(arquivos_raw)} arquivos de raw + {ninho.name} + "
      f"{len(arquivos_extratos)} extrato(s) + {tabelas}, "
      f"{tamanho_mb:.1f} MB)"
      f" | conferência ok: restaurado numa pasta temporária, {len(conteudo)} arquivo(s) iguais à origem, "
      f"integrity_check do {ninho.name} ok | {len(antigos)} antigo(s) apagado(s), ficam {len(zips) - len(antigos)} "
      f"de até {args.manter} semana(s)")
