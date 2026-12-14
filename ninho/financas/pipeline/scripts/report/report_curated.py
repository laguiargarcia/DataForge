# report_curated.py — task `report` (df-cns etapa 1): os números e listas do Resumo v3, gravados no
# curated para o app ler. Flat, top-to-bottom. Cada tabela é derivada e regravada inteira.
# Lê: fact_transaction, fact_transaction_classified (task classify), fact_fatura_mes,
#     fact_balance_snapshot, fact_investment_position, dim_investment, dim_account, conferencia_saldo (o saldo
#     calculado de uma conta cujo saldo o banco contradiz, df-27rx1).
# Por pessoa (df-8x0m.23.6.8.6): cada tabela soma por (mês, pessoa), um bloco por dono (report_lib.por_pessoa);
# as linhas de conta sem dono formam o bloco de pessoa nula, fora das somas de qualquer pessoa.
import argparse
from pathlib import Path

import polars as pl

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.relatorio.cartao_listas import itens_proxima_fatura, parcelas_ativas, ultimo_mes
from ninho.financas.relatorio.report_lib import (
    cartao_per_month, extend_liquidity_v3, investimentos_per_month, investimentos_por_holding, liquidity_per_month,
    por_pessoa,
)
from ninho.financas.relatorio.saude import saude_por_categoria, saude_por_mes

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # curated
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

fact = read_delta_table(args.source, "fact_transaction")
classificada = read_delta_table(args.source, "fact_transaction_classified")
fatura = read_delta_table(args.source, "fact_fatura_mes")
snap = read_delta_table(args.source, "fact_balance_snapshot")
positions = read_delta_table(args.source, "fact_investment_position")
holdings = read_delta_table(args.source, "dim_investment")
conferencia = read_delta_table(args.source, "conferencia_saldo")

# O dono de cada conta (dim_account, que o reclassificar refaz antes desta task) vai aos saldos, às faturas e
# aos lançamentos: os três somam com o mesmo dono mesmo quando o fact_transaction ainda traz o de antes de um
# Aplicar (df-8x0m.23.6.8.17). A classificada traz o dono com que foi classificada; a posição, o do investimento.
donos = account_owners(read_delta_table(args.source, "dim_account"))
fact, snap, fatura = (with_owner(df, donos) for df in (fact, snap, fatura))

# Cartão, investimentos e liquidez, cada um só com as linhas da pessoa.
cartao = por_pessoa(cartao_per_month, snap, fatura, fact)
# A correção do usuário vale também no fluxo de investimento (df-cns.8): só as linhas corrigidas.
corrigidas = classificada.filter(pl.col("corrigida")).select("id", "subcategoria")
invest = por_pessoa(lambda f, p, h: investimentos_per_month(f, p, corrigidas, h), fact, positions, holdings)
liquidez = por_pessoa(lambda s, f, cf, c, i: extend_liquidity_v3(liquidity_per_month(s, f, cf), c, i),
                      snap, fact, conferencia, cartao, invest)

# O que antes só existia no workbook. As listas são do último mês do cartão de cada pessoa; a categoria de uma
# parcela vem da classificada inteira, pelo id.
saidas = {
    "report_saude": por_pessoa(saude_por_mes, classificada),
    "report_saude_categoria": por_pessoa(saude_por_categoria, classificada),
    "report_parcelas": por_pessoa(lambda c, f, fa: parcelas_ativas(f, classificada, fa, ultimo_mes(c)),
                                  cartao, fact, fatura),
    "report_fatura_itens": por_pessoa(lambda c, cl, fa: itens_proxima_fatura(cl, fa, ultimo_mes(c)),
                                      cartao, classificada, fatura),
    "report_liquidity": liquidez,
    "report_cartao": cartao,
    "report_investimentos": invest,
    # Cada holding com o valor de hoje e se entra no Investido (df-jppv.4): a tela Investimentos do ninho.
    "report_investimentos_holdings": investimentos_por_holding(fact, positions, holdings, corrigidas),
}
for tabela, df in saidas.items():
    write_delta_overwrite(args.target, tabela, df)

print(" | ".join(f"{t}: {df.height}" for t, df in saidas.items()) + f" | último mês: {ultimo_mes(cartao)}")
