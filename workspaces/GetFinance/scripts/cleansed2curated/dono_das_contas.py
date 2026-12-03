import argparse
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

# The tables an "apply" does not rebuild but that carry their account's owner (df-8x0m.23.6.8.17):
# fact_transaction, which only the daily job writes, and the three of the bank statement, which the daily
# job and the extrato job write. dim_account, rebuilt by the task before, has the owner of today, null for
# an account nobody owns: it goes onto every row of that account. Only the rows whose owner changes are
# written, so an apply that changes no owner writes no version and no file. A row of an account dim_account
# does not have keeps the owner it had; a table that does not exist yet is left alone.
TABLES = ["fact_transaction", "extrato", "extrato_saldos", "extrato_arquivos"]

owners = read_delta_table(args.target, "dim_account").select("account_uuid", OWNER)
for table in TABLES:
    update_delta_columns(args.target, table, owners, ["account_uuid"])

print(f"dono_das_contas: {owners.height} conta(s), {owners[OWNER].null_count()} sem dono, em {len(TABLES)} tabelas")
