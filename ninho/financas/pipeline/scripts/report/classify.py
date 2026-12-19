# classify.py — task `classify` (df-cns etapa 1): aplica o roteamento de categorias do Resumo v3 a
# cada transação viva, com o dicionário, o mapeamento e as correções do banco de edição (a de qualquer id do
# grupo do lançamento vale para o vivo, curated.vivo_do_id). Flat,
# top-to-bottom. Lê curated.fact_transaction + as edições (a conexão banco_app; com o dono de cada conta, df-8x0m.23.6.8.4).
# Por pessoa (df-8x0m.23.6.8.5): a transação de uma conta usa as edições do dono dela; a de conta sem
# dono, as de ninguém (só a regra do ETL e o padrão do lado). Grava curated.fact_transaction_classified
# (inteira, com a coluna pessoa) e curated.edicao_aplicada (uma linha por pessoa: a versão das edições
# dela que esta classificação usou, que a tela compara com a versão atual para avisar edição ainda não
# recalculada; df-cns.8).
import argparse
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.regras.classificacao import SUB_SEM_CATEGORIA, classificar, no_vivo
from ninho.financas.regras.edicao import (abrir_leitura, exigir_categorias, ler_correcoes, ler_dicionario, ler_mapeamento,
                                          ler_versoes, retrato)
from ninho.financas.regras.itens import donos_das_contas

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # curated
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

fact = read_delta_table(args.source, "fact_transaction")
# A correção de qualquer id do grupo vale para o vivo dele (df-5exw.6). O Aplicar que roda antes da primeira
# rodada diária com esta tabela segue sem grupos: cada correção vale só para o seu id, como antes.
vivo_do_id = (read_delta_table(args.source, "vivo_do_id") if delta_table_exists(args.source, "vivo_do_id")
              else pl.DataFrame(schema={"id": pl.String, "vivo": pl.String, "primeira_coleta": pl.String}))
# A versão de cada pessoa que o dim_accounts leu, o primeiro leitor das edições na rodada (df-5exw.13). Sem a
# tabela (o classify rodado sozinho), vale a versão que este passo lê.
lida = (dict(read_delta_table(args.source, "edicao_lida").iter_rows()) if delta_table_exists(args.source, "edicao_lida")
        else None)
# O item que trouxe cada conta: a conta sem marca de dono é da pessoa que conectou o item (df-qrc49.5). Sem a
# tabela (o classify rodado sozinho), só a marca dá dono.
item_da_conta = (dict(read_delta_table(args.source, "dim_account").select("account_uuid", "pluggy_item_id").iter_rows())
                 if delta_table_exists(args.source, "dim_account") else {})
# Fecha também quando a leitura falha. Tudo no mesmo retrato do banco, os donos das contas também: a
# versão que este passo grava como aplicada cobre a marca de dono que ele carimbou (o Aplicar não refaz o
# fact_transaction, que tem a da rodada diária).
with closing(abrir_leitura(_connection_root("banco_app"))) as conn, retrato(conn):
    exigir_categorias(conn)
    fact = with_owner(fact, donos_das_contas(conn, item_da_conta))
    edicoes = {pessoa: (ler_dicionario(conn, pessoa), ler_mapeamento(conn, pessoa), no_vivo(ler_correcoes(conn, pessoa), vivo_do_id))
               for pessoa in [None, *fact[OWNER].drop_nulls().unique().sort()]}
    versoes = ler_versoes(conn)

classificada = per_owner(fact, lambda pessoa, linhas: classificar(linhas, *edicoes[pessoa]))
# Checagens antes da escrita (ADR 0004): uma linha por transação viva (sem netting_applied), nem
# perdida nem repetida (df-ahua.22).
validate(classificada, "curated.fact_transaction_classified", FACT_TRANSACTION_CLASSIFIED_RULES)
validate(layer_totals(fact.filter(~pl.col("netting_applied").fill_null(False)), classificada, ["id"]),
         "curated.fact_transaction_classified vs fact_transaction", ROWS_CARRIED_RULES)
write_delta_overwrite(args.target, "fact_transaction_classified", classificada)
# Depois da classificação: se ela falhar, a versão aplicada fica a de antes e a tela segue avisando. Uma
# linha por pessoa que tem conta ou já editou; a tabela de antes das pessoas (uma linha só) é trocada. A de
# cada pessoa é a menor entre a lida aqui e a do dim_accounts: uma edição salva no meio da rodada fica pendente.
aplicada = {pessoa: 0 for pessoa in edicoes if pessoa is not None} | {
    pessoa: versao if lida is None else min(versao, lida.get(pessoa, 0)) for pessoa, versao in versoes.items()}
write_delta_overwrite(args.target, "edicao_aplicada", pl.DataFrame(
    {"pessoa": list(aplicada), "versao": list(aplicada.values()), "aplicada_em": [datetime.now(UTC)] * len(aplicada)},
    schema={"pessoa": pl.String, "versao": pl.Int64, "aplicada_em": pl.Datetime("us", "UTC")},
).sort("pessoa", nulls_last=False))

sem_categoria = classificada.filter(pl.col("subcategoria") == SUB_SEM_CATEGORIA).height
print(f"fact_transaction_classified: {classificada.height} linhas ({sem_categoria} sem categoria, "
      f"{classificada[OWNER].null_count()} sem dono) | pessoas {len(aplicada)} | correções "
      f"{classificada['corrigida'].sum()}")
