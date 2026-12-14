# cleansed2curated_extrato.py — task `extrato` (df-z4fh.5, df-5exw.8): o extrato do banco que transform_extrato
# leu dos PDFs (cleansed.extrato, cleansed.extrato_saldos e cleansed.extrato_arquivos, pelo id de conta do Pluggy)
# vira curated.extrato, curated.extrato_saldos e curated.extrato_arquivos, pelo account_uuid e com o dono da conta,
# como as outras tabelas do curated. Flat, top-to-bottom.
# Lê as três tabelas do cleansed e curated.dim_account (que leva do id do Pluggy ao account_uuid e dá o dono, nulo
# para conta sem dono; df-8x0m.23.6.8.4); só grava as três do curated (inteiras). Sem as tabelas do cleansed (a
# leitura nunca gravou, por falta do pypdf) não grava nada.
import argparse
from pathlib import Path

import polars as pl

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # cleansed
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

if not delta_table_exists(args.source, "extrato"):
    print("extrato: o cleansed não tem o extrato (a leitura dos PDFs nunca gravou): nada gravado")
    raise SystemExit(0)

dim_account = read_delta_table(args.target, "dim_account")
contas_uuid = dim_account.select(pl.col("pluggy_account_id").alias("account_id"), "account_uuid")
donos = account_owners(dim_account)
extrato, dias, por_arquivo = (with_owner(read_delta_table(args.source, tabela).join(contas_uuid, on="account_id",
                                                                                     how="left"), donos)
                              for tabela in ("extrato", "extrato_saldos", "extrato_arquivos"))
extrato = extrato.select(EXTRATO_COLUMNS)
dias = dias.select(EXTRATO_SALDOS_COLUMNS)
por_arquivo = por_arquivo.select(EXTRATO_ARQUIVOS_COLUMNS)

validate(extrato, "curated.extrato", EXTRATO_RULES, ["dia", "ordem"])
validate(dias, "curated.extrato_saldos", EXTRATO_SALDOS_RULES, ["dia"])
validate(por_arquivo, "curated.extrato_arquivos", EXTRATO_ARQUIVOS_RULES, ["arquivo", "account_uuid"])
write_delta_overwrite(args.target, "extrato", extrato)
write_delta_overwrite(args.target, "extrato_saldos", dias)
write_delta_overwrite(args.target, "extrato_arquivos", por_arquivo)

print(f"extrato: {por_arquivo.height} arquivo(s), {extrato.height} lançamentos e {dias.height} saldos do dia no curated")
