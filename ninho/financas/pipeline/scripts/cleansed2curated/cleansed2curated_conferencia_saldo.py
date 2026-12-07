# cleansed2curated_conferencia_saldo.py — task `conferencia_saldo` (df-z4fh.1): a conferência pelo saldo.
# Flat, top-to-bottom. Lê raw/accounts e raw/transactions (todas as partições, só leitura) e
# cleansed.transactions, e as divergências explicadas das edições, onde estiverem (`onde`: o banco do app ou data/edicao.db; df-y26v); grava
# curated.conferencia_saldo (inteira), uma linha por conta BANK e intervalo entre dois snapshots. Só mede: não
# altera lançamento nenhum. A regra está em ninho/financas/conferencias/conferencia_saldo.py. Roda no finance_daily e no
# reclassificar (o Aplicar do app, depois de marcar um intervalo como explicado).
import argparse
import glob as _glob
from pathlib import Path

import polars as pl

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.conferencias.conferencia_saldo import EM_ABERTO, ESTADOS, NAO_FECHA, TOLERANCIA, aplicar_explicacoes, conferencia_saldo
from ninho.financas.regras.edicao import abrir_leitura, ler_explicacoes, onde, retrato

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # raw (accounts and transactions, every partition)
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

src_root = _connection_root(args.source)
accounts = read_raw(sorted(_glob.glob(str(src_root / "accounts" / "ingestion_date=*" / "data.parquet"))))
# The balances of an account Pluggy re-created under a new id are balances of the current id, the
# one dim_account and cleansed.transactions have (df-plnmm).
accounts = to_current_account(accounts, "id", current_account_ids(accounts))
# raw/transactions only gives each transaction its time of day (cleansed keeps the day): three columns.
raw_files = sorted(_glob.glob(str(src_root / "transactions" / "ingestion_date=*" / "data.parquet")))
raw_transactions = pl.concat([pl.read_parquet(f, columns=["id", "date", "ingested_at"]) for f in raw_files])
# The transactions are cleansed's, the set the report sums; dim_account names each account.
transactions = read_delta_table("cleansed", "transactions")
dim_account = read_delta_table(args.target, "dim_account")
# The owner of each interval is its account's, from dim_account (df-8x0m.23.6.8.4), and only the owner's
# explanations count on it (df-8x0m.23.6.8.5); an account nobody owns has nobody's (none, once the edits
# database has people).
conferencia = with_owner(
    conferencia_saldo(accounts, transactions, raw_transactions)
    .join(dim_account.select(pl.col("pluggy_account_id").alias("account_id"), "account_uuid"),
          on="account_id", how="left"),
    account_owners(dim_account),
)
conn = abrir_leitura(onde(_connection_root("banco_app"), _connection_root("edicao")))
try:
    with retrato(conn):
        explicacoes = {pessoa: ler_explicacoes(conn, pessoa)
                       for pessoa in [None, *conferencia[OWNER].drop_nulls().unique().sort()]}
finally:
    conn.close()
conferencia = per_owner(
    conferencia, lambda pessoa, intervalos: aplicar_explicacoes(intervalos, explicacoes[pessoa]),
).select(CONFERENCIA_SALDO_COLUMNS)

validate(conferencia, "curated.conferencia_saldo", CONFERENCIA_SALDO_RULES + [new_balance_break_rule()],
         "ate")
write_delta_overwrite(args.target, "conferencia_saldo", conferencia)

# Counts, and dates and states of the newest intervals: never an amount or an account, since the log may be
# shared (validate). The amounts are in the table.
por_estado = dict(conferencia["estado"].value_counts().iter_rows())
print(f"conferencia_saldo: {conferencia.height} intervalos (tolerância {TOLERANCIA:.2f}): "
      + ", ".join(f"{e} {por_estado.get(e, 0)}" for e in ESTADOS))
recentes = (conferencia.filter(pl.col("ate").rank("ordinal", descending=True).over("account_uuid") <= BALANCE_WARN_RANK)
            .filter(pl.col("estado").is_in([NAO_FECHA, EM_ABERTO])).sort("ate"))
for r in recentes.iter_rows(named=True):
    print(f"conferencia_saldo: entre os 3 mais novos, {r['de']:%Y-%m-%d %H:%M} -> {r['ate']:%Y-%m-%d %H:%M}"
          f" não fecha ({r['estado']})")
