# carga_inicial_edicao.py — semeia o banco das tabelas editáveis (df-cns etapa 1). Uma vez por
# workspace. Grava cada tabela só se estiver vazia: rodar de novo depois de editar não muda nada.
# Uso: python scripts/report/carga_inicial_edicao.py --dicionario <csv> --mapeamento <csv> [--donos <csv>]
#   (caminhos relativos partem da raiz do workspace)
#   dicionario: colunas subcategoria,categoria,Tipo · mapeamento: colunas padrao,subcategoria
#   donos (df-8x0m.23.6.8.4): colunas account_uuid,pessoa; o dono de cada conta (contas_donos), gravado só
#   se nenhuma conta tem dono ainda, sem subir versão. O finance_demo dá assim as contas sintéticas ao dono
#   provisório, o mesmo do dicionário, e o ninho adota os dois juntos (df-8x0m.23.6.8.5).
import argparse
from contextlib import closing
from pathlib import Path

import polars as pl

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.regras.edicao import abrir, carga_inicial, dono_ou_provisorio, semear_donos

parser = argparse.ArgumentParser()
parser.add_argument("--dicionario", required=True)
parser.add_argument("--mapeamento", required=True)
parser.add_argument("--donos", default=None)
args = parser.parse_args()



def _caminho(arquivo: str) -> Path:
    # Relativo à pasta do código do workspace, não à de estado: os CSVs são config versionada (a task
    # do job roda com o diretório de quem chamou o dataforge).
    p = Path(arquivo)
    return p if p.is_absolute() else _workspace_root() / p


dicionario = pl.read_csv(_caminho(args.dicionario), encoding="utf8", infer_schema_length=0)
mapeamento = pl.read_csv(_caminho(args.mapeamento), encoding="utf8", infer_schema_length=0)
donos = (pl.read_csv(_caminho(args.donos), encoding="utf8", infer_schema_length=0) if args.donos
         else pl.DataFrame(schema={"account_uuid": pl.String, "pessoa": pl.String}))

with closing(abrir(_connection_root("banco_app"))) as conn:   # fecha também quando a carga falha
    n_dic, n_map = carga_inicial(conn, dono_ou_provisorio(conn), dicionario, mapeamento)
    n_donos = semear_donos(conn, dict(donos.select("account_uuid", "pessoa").iter_rows()))


def _msg(n):
    return f"{n} inseridas" if n else "já tinha conteúdo, nada alterado"


print(f"categorias: {_msg(n_dic)} | mapeamento: {_msg(n_map)} | contas que ganharam dono: {n_donos}")
