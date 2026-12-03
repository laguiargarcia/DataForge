# carga_inicial_edicao.py — semeia o banco das tabelas editáveis (df-cns etapa 1). Uma vez por
# workspace. Grava cada tabela só se estiver vazia: rodar de novo depois de editar não muda nada.
# Uso: python scripts/report/carga_inicial_edicao.py --dicionario <csv> --mapeamento <csv> [--donos <csv>]
#   (caminhos relativos partem da raiz do workspace)
#   dicionario: colunas subcategoria,categoria,Tipo · mapeamento: colunas padrao,subcategoria
#   donos (df-8x0m.23.6.8.4): colunas account_uuid,pessoa; o dono de cada conta (contas_donos), gravado só
#   se nenhuma conta tem dono ainda. O finance_demo marca assim as contas sintéticas com uma pessoa de teste.
import argparse
import sys
from contextlib import closing
from pathlib import Path

import polars as pl

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
sys.path.insert(0, str(Path(__file__).parent))
from edicao import abrir, carga_inicial, dono_ou_provisorio, ler_donos, marcar_sem_dono

parser = argparse.ArgumentParser()
parser.add_argument("--dicionario", required=True)
parser.add_argument("--mapeamento", required=True)
parser.add_argument("--donos", default=None)
args = parser.parse_args()



def _caminho(arquivo: str) -> Path:
    # Relativo à raiz do workspace (a task do job roda com o diretório de quem chamou o dataforge).
    p = Path(arquivo)
    return p if p.is_absolute() else _workspace_root() / p


dicionario = pl.read_csv(_caminho(args.dicionario), encoding="utf8", infer_schema_length=0)
mapeamento = pl.read_csv(_caminho(args.mapeamento), encoding="utf8", infer_schema_length=0)
donos = (pl.read_csv(_caminho(args.donos), encoding="utf8", infer_schema_length=0) if args.donos
         else pl.DataFrame(schema={"account_uuid": pl.String, "pessoa": pl.String}))

with closing(abrir(_connection_root("edicao"))) as conn:   # fecha também quando a carga falha
    n_dic, n_map = carga_inicial(conn, dono_ou_provisorio(conn), dicionario, mapeamento)
    n_donos = 0 if ler_donos(conn) else sum(
        marcar_sem_dono(conn, contas["account_uuid"].to_list(), pessoa)
        for (pessoa,), contas in donos.group_by("pessoa", maintain_order=True))


def _msg(n):
    return f"{n} inseridas" if n else "já tinha conteúdo, nada alterado"


print(f"categorias: {_msg(n_dic)} | mapeamento: {_msg(n_map)} | contas que ganharam dono: {n_donos}")
