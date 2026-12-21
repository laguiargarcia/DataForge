"""contas.py — o que identifica uma conta do Pluggy além do id: o tipo e os 4 últimos dígitos do número, as duas
últimas partes do `account_uuid` que o pipeline publica (`<instituição>-<tipo>-<4 dígitos>`, dim_account).

O id muda quando o banco é conectado de novo depois de apagado; isto não. Os dígitos são um valor real: nunca vão
para mensagem de erro nem para log.
"""
import re


def ultimos4(numero: str | None) -> str:
    """Os 4 últimos dígitos de `numero`, sem o que não é dígito ('00012345-6' -> '3456'); vazio sem dígitos."""
    return re.sub(r"\D", "", str(numero or ""))[-4:]


def segmento_da_conta(transfer_number: str | None) -> str | None:
    """O número da conta no transferNumber (a última parte: '001/0001/00012345-6' -> '00012345-6'), de onde saem os
    dígitos de uma conta BANK que vem sem `number`."""
    return str(transfer_number).split("/")[-1].strip() if transfer_number else None


def tipo(account_type: str | None, subtype: str | None) -> str:
    """'credit' para CREDIT; para BANK, 'savings' ou 'checking', pelo subtype."""
    if account_type == "CREDIT":
        return "credit"
    return "savings" if "SAVING" in (subtype or "").upper() else "checking"


def final(conta: dict) -> str | None:
    """'<tipo>-<4 dígitos>' de uma conta como o Pluggy a responde; None sem dígitos. Um campo fora do formato conta
    como ausente."""
    banco, subtype = conta.get("bankData"), conta.get("subtype")
    transfer_number = banco.get("transferNumber") if isinstance(banco, dict) else None
    digitos = ultimos4(conta.get("number") or segmento_da_conta(transfer_number))
    if not digitos:
        return None
    if not isinstance(subtype, str):
        subtype = None
    return f"{tipo(conta.get('type'), subtype)}-{digitos}"


def final_do_uuid(account_uuid: str) -> str | None:
    """O mesmo `final`, de um `account_uuid` publicado; None sem dígitos."""
    achado = re.search(r"(checking|savings|credit)-\d{1,4}$", account_uuid)
    return achado.group(0) if achado else None
