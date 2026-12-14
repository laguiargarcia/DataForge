"""Extrato do banco em PDF (df-z4fh.5): o texto das páginas vira lançamentos e saldos do dia; a task
transform_extrato grava cleansed.extrato, cleansed.extrato_saldos e cleansed.extrato_arquivos a partir da pasta da
conexão extratos, pelo id de conta do Pluggy, e a task extrato as passa ao curated com o dono (df-5exw.8).

A leitura pura (ninho/financas/conferencias/extrato.py) sobre texto no layout do PDF do banco, e a task rodada como
processo num workspace de mentira, com PDFs feitos aqui. Dados falsos: nenhum nome, conta, descrição ou
valor vem do extrato real.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import types
import zlib
from datetime import date, datetime, timedelta
from typing import NamedTuple

import polars as pl
import pypdf
import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from dataforge.tasks.python_handler import OUTPUT_ENCODING
from tests import _delta_util

from ninho.financas.conferencias.extrato import (CABECALHO_COLUNAS, COLUNAS, COLUNAS_SALDOS, LANCAMENTOS, SALDOS, LayoutDesconhecido,
                                                 contas_do_extrato, juntar, ler, ler_ofx, periodo)

BANK = "p-bank-1"


def _cabecalho(emitido="05/06/2026 10:00:00", agencia="0001", conta="1234567-8"):
    # A primeira página até a linha que abre a lista, com um lançamento futuro que não conta.
    return "\n".join([
        "FULANO DE TAL",
        f"CPF: 000.000.000-00 agência: {agencia} conta: {conta}",
        "Saldo em conta", "R$ 100,00",
        "Extrato conta corrente",
        f"Período de visualização: 01/06/2026 até 05/06/2026 Emitido em: {emitido}",
        "Lançamentos futuros", "Saídas futuras", CABECALHO_COLUNAS,
        "30/06/2026 SAÍDA SEGURO FICTICIO -8,70",
        "Lançamentos", CABECALHO_COLUNAS,
    ])


RODAPE = "\n".join(["Posição consolidada", "Descrição Valor", "Saldo R$ 999,99",
                    "01/07/2026 NADA DEPOIS DAQUI CONTA -1,00"])


def _lista(*linhas, emitido="05/06/2026 10:00:00"):
    # Um arquivo de uma página: cabeçalho, as linhas da lista (do mais novo para o mais velho) e o fechamento.
    return [_cabecalho(emitido) + "\n" + "\n".join(linhas) + "\n" + RODAPE]


# Arquivo A: 31/05 (saldo anterior) a 05/06, do mais novo para o mais velho; 05/06 ainda sem saldo.
A = [_cabecalho() + "\n" + "\n".join([
    "05/06/2026 COMPRA DÉBITO PADARIA FICTICIA -10,00",
    "04/06/2026 1.240,00",
    "04/06/2026 PIX RECEBIDO CICLANO FICTICIO 250,00",
    "04/06/2026 COMPRA DÉBITO MERCADO FICTICIO -10,00",
    "02/06/2026 1.000,00",
    "02/06/2026 PAGAMENTO DE PIX QR",
    "CODE",
    "LOJA FICTICIA -50,00",
    "31/05/2026 1.050,00",
]) + "\n" + RODAPE]

# Arquivo B, emitido depois: 04/06 (saldo anterior, sem lançamentos) a 08/06; o sábado 06/06 não tem saldo.
B = [_cabecalho(emitido="08/06/2026 09:00:00") + "\n" + "\n".join([
    "08/06/2026 1.195,00",
    "08/06/2026 COMPRA DÉBITO FARMACIA FICTICIA -30,00",
    "06/06/2026 COMPRA DÉBITO BAR FICTICIO -5,00",
    "05/06/2026 1.230,00",
    "05/06/2026 COMPRA DÉBITO PADARIA FICTICIA -10,00",
    "04/06/2026 1.240,00",
]) + "\n" + RODAPE]


def _d(texto):
    return date.fromisoformat(texto)


def _lancamentos(lido):
    return lido.lancamentos.select("dia", "descricao", "valor").rows()


def _origem(lido, arquivo, account=BANK):
    return {"arquivo": pl.lit(arquivo), "emitido_em": pl.lit(lido.emitido_em), "account_id": pl.lit(account)}


def _quadros(*arquivos):
    # (lançamentos, saldos) de todos os arquivos, como a task monta para juntar().
    lidos = [(nome, ler(paginas)) for nome, paginas in arquivos]
    return (pl.concat([lido.lancamentos.with_columns(**_origem(lido, nome)) for nome, lido in lidos]),
            pl.concat([lido.saldos.with_columns(**_origem(lido, nome)) for nome, lido in lidos]))


def _juntar(*arquivos):
    return juntar(*_quadros(*arquivos))


# --- a leitura ------------------------------------------------------------------------------------

def test_cabecalho_da_agencia_conta_e_emissao():
    lido = ler(A)
    assert (lido.agencia, lido.conta, lido.emitido_em) == ("0001", "12345678", datetime(2026, 6, 5, 10, 0, 0))


def test_lancamento_de_debito_e_de_credito():
    lido = ler(A)
    assert (_d("2026-06-04"), "PIX RECEBIDO CICLANO FICTICIO", 250.0) in _lancamentos(lido)
    assert (_d("2026-06-04"), "COMPRA DÉBITO MERCADO FICTICIO", -10.0) in _lancamentos(lido)


def test_valor_com_milhar_e_saldo_negativo():
    lido = ler(_lista("03/06/2026 -1.234,56", "03/06/2026 TED RECEBIDA FICTICIA 12.345,67"))
    assert _lancamentos(lido) == [(_d("2026-06-03"), "TED RECEBIDA FICTICIA", 12345.67)]
    assert lido.saldos.rows() == [(_d("2026-06-03"), -1234.56)]


def test_linha_de_saldo_do_dia():
    assert ler(A).saldos.rows() == [(_d("2026-06-04"), 1240.0), (_d("2026-06-02"), 1000.0),
                                    (_d("2026-05-31"), 1050.0)]


def test_descricao_quebrada_em_linhas_e_valor_sozinho_na_linha():
    lido = ler(_lista("03/06/2026 COMPRA DÉBITO LOJA *EXEMPLO", "AJUDA.EXEMPLO.COM", "-12,30",
                      "02/06/2026 PAGAMENTO DE PIX QR", "CODE", "LOJA FICTICIA -50,00"))
    assert _lancamentos(lido) == [(_d("2026-06-03"), "COMPRA DÉBITO LOJA *EXEMPLO AJUDA.EXEMPLO.COM", -12.3),
                                  (_d("2026-06-02"), "PAGAMENTO DE PIX QR CODE LOJA FICTICIA", -50.0)]


def test_quebra_de_pagina_no_meio_de_um_lancamento():
    # A descrição começa no fim de uma página; a página seguinte repete os títulos e traz o resto e o valor.
    paginas = [_cabecalho() + "\n03/06/2026 COMPRA DÉBITO LOJA\n02/06/2026 1.000,00\n02/06/2026 PAGAMENTO DE PIX QR",
               CABECALHO_COLUNAS + "\nCODE\nLOJA FICTICIA -50,00\n01/06/2026 1.050,00\n" + RODAPE]
    with pytest.raises(LayoutDesconhecido):
        ler(paginas)   # 03/06 ficou sem valor antes do saldo de 02/06
    paginas[0] = paginas[0].replace("03/06/2026 COMPRA DÉBITO LOJA\n", "03/06/2026 COMPRA DÉBITO LOJA -1,00\n")
    lido = ler(paginas)
    assert _lancamentos(lido)[1] == (_d("2026-06-02"), "PAGAMENTO DE PIX QR CODE LOJA FICTICIA", -50.0)
    assert lido.saldos.height == 2
    assert lido.ignoradas == 0


def test_linha_que_nao_e_lancamento_e_ignorada_e_contada():
    lido = ler(_lista("UM TITULO NO MEIO", "03/06/2026 COMPRA DÉBITO LOJA -1,00", "", "OUTRO TITULO"))
    assert lido.ignoradas == 2
    assert _lancamentos(lido) == [(_d("2026-06-03"), "COMPRA DÉBITO LOJA", -1.0)]


def test_lancamentos_futuros_e_o_que_vem_depois_da_posicao_consolidada_ficam_de_fora():
    lido = ler(A)
    descricoes = lido.lancamentos["descricao"].to_list()
    assert not any("SEGURO" in d or "NADA DEPOIS" in d for d in descricoes)
    assert lido.lancamentos.height == 4


def test_ordem_dentro_do_dia():
    lido = ler(A)
    assert lido.lancamentos.filter(pl.col("dia") == _d("2026-06-04"))["ordem"].to_list() == [1, 2]
    assert lido.lancamentos.schema == pl.Schema(LANCAMENTOS)
    assert lido.saldos.schema == pl.Schema(SALDOS)


@pytest.mark.parametrize("paginas", [
    [],
    ["FULANO DE TAL\nExtrato conta corrente\nLançamentos\n03/06/2026 COMPRA -1,00"],   # sem agência e conta
    [_cabecalho().replace("\nLançamentos\n", "\nOutra Coisa\n")],                       # sem a linha da lista
    [_cabecalho() + "\n03/06/2026 COMPRA DÉBITO SEM VALOR"],                             # termina sem valor
    [_cabecalho() + "\n03/06/2026 COMPRA DÉBITO SEM VALOR\n03/06/2026 OUTRA COMPRA -1,00"],
    [_cabecalho() + "\n03/06/2026 COMPRA DÉBITO 12345,67"],                              # valor fora do formato
    [_cabecalho() + "\n03/06/2026 COMPRA DÉBITO LOJA -1,00"],                            # cortado: sem o fechamento
], ids=["sem-paginas", "sem-cabecalho", "sem-lista", "fim-sem-valor", "outro-lancamento-sem-valor",
        "valor-sem-milhar", "sem-fechamento"])
def test_layout_desconhecido_para_em_vez_de_gravar_errado(paginas):
    with pytest.raises(LayoutDesconhecido):
        ler(paginas)


def test_data_impossivel_para_e_diz_qual():
    paginas = _lista("31/02/2026 COMPRA DÉBITO LOJA -1,00")
    with pytest.raises(LayoutDesconhecido, match="data impossível 31/02/2026"):
        ler(paginas)


# --- a conta --------------------------------------------------------------------------------------

def _contas(*rows):
    return pl.DataFrame(list(rows), schema={"id": pl.String, "type": pl.String, "number": pl.String,
                                            "transfer_number": pl.String}, orient="row")


def test_conta_casa_pela_agencia_e_conta_sem_zeros_nem_separadores():
    contas = _contas((BANK, "BANK", "0001234567-8", "901/0001/0001234567-8"),
                     ("p-bank-2", "BANK", "00099999-9", "901/0001/00099999-9"),
                     ("p-card-1", "CREDIT", "0001234567-8", "901/0001/0001234567-8"))
    assert contas_do_extrato(ler(A), contas) == [BANK]


def test_conta_casa_pelo_number_e_por_agencia_conta_sem_banco():
    assert contas_do_extrato(ler(A), _contas((BANK, "BANK", "1234567-8", "0001/9999999-0"))) == [BANK]
    assert contas_do_extrato(ler(A), _contas((BANK, "BANK", None, "0001/1234567-8"))) == [BANK]


def test_conta_nao_casa_com_outra_agencia_ou_sem_transfer_number():
    assert contas_do_extrato(ler(A), _contas((BANK, "BANK", "1234567-8", "901/0002/1234567-8"))) == []
    assert contas_do_extrato(ler(A), _contas((BANK, "BANK", "1234567-8", None))) == []


# --- juntar e conferir ----------------------------------------------------------------------------

def test_um_arquivo_todos_os_dias_fecham_e_o_primeiro_nao_tem_anterior():
    extrato, dias = _juntar(("a.pdf", A))
    assert extrato.schema == pl.Schema(COLUNAS)
    assert dias.schema == pl.Schema(COLUNAS_SALDOS)
    assert dias.select("dia", "saldo_anterior", "soma_lancamentos", "n_lancamentos", "diferenca", "fecha").rows() == [
        (_d("2026-05-31"), None, 0.0, 0, None, None),
        (_d("2026-06-02"), 1050.0, -50.0, 1, 0.0, True),
        (_d("2026-06-04"), 1000.0, 240.0, 2, 0.0, True),
    ]
    # O dia sem saldo (05/06, ainda aberto) fica no extrato com saldo_do_dia nulo.
    assert extrato.filter(pl.col("dia") == _d("2026-06-05"))["saldo_do_dia"].to_list() == [None]
    assert extrato.filter(pl.col("dia") == _d("2026-06-04"))["saldo_do_dia"].to_list() == [1240.0, 1240.0]


def test_dia_cujo_saldo_nao_fecha_e_relatado():
    errado = [A[0].replace("04/06/2026 1.240,00", "04/06/2026 1.234,00")]
    _, dias = _juntar(("a.pdf", errado))
    linha = dias.filter(pl.col("dia") == _d("2026-06-04")).row(0, named=True)
    assert (linha["diferenca"], linha["fecha"]) == (6.0, False)
    assert dias.filter(~pl.col("fecha")).height == 1   # o nulo do primeiro saldo não conta


def test_lancamento_de_fim_de_semana_conta_no_proximo_dia_com_saldo():
    _, dias = _juntar(("b.pdf", B))
    linha = dias.filter(pl.col("dia") == _d("2026-06-08")).row(0, named=True)
    assert (linha["n_lancamentos"], linha["soma_lancamentos"], linha["fecha"]) == (2, -35.0, True)


def test_dois_arquivos_que_se_sobrepoem_nao_duplicam():
    extrato, dias = _juntar(("a.pdf", A), ("b.pdf", B))
    # 04/06 vem de A (B só traz o saldo dele, como saldo anterior); 05/06 (um lançamento em cada) vem de B, o
    # emitido mais tarde. O saldo de 04/06, igual nos dois, vem de A, o arquivo dos lançamentos do dia.
    assert extrato.select("dia", "arquivo").rows() == [
        (_d("2026-06-02"), "a.pdf"), (_d("2026-06-04"), "a.pdf"), (_d("2026-06-04"), "a.pdf"),
        (_d("2026-06-05"), "b.pdf"), (_d("2026-06-06"), "b.pdf"), (_d("2026-06-08"), "b.pdf")]
    assert dias.select("dia", "arquivo").rows() == [
        (_d("2026-05-31"), "a.pdf"), (_d("2026-06-02"), "a.pdf"), (_d("2026-06-04"), "a.pdf"),
        (_d("2026-06-05"), "b.pdf"), (_d("2026-06-08"), "b.pdf")]
    assert dias["fecha"].to_list() == [None, True, True, True, True]
    assert not dias["divergente"].any()


def test_saldo_de_abertura_de_um_arquivo_nao_apaga_os_lancamentos_do_outro():
    # O caso do revisor: A termina num sábado com dois lançamentos sem saldo; B abre com o saldo desse sábado
    # (o saldo anterior do seu período), sem lançamentos dele. Os lançamentos vêm de A, o saldo de B.
    a = _lista("06/06/2026 COMPRA DÉBITO BAR FICTICIO -5,00", "06/06/2026 COMPRA DÉBITO BANCA FICTICIA -15,00",
               "05/06/2026 1.000,00", emitido="06/06/2026 23:00:00")
    b = _lista("08/06/2026 970,00", "08/06/2026 COMPRA DÉBITO FARMACIA FICTICIA -10,00", "06/06/2026 980,00",
               emitido="09/06/2026 09:00:00")
    extrato, dias = _juntar(("a.pdf", a), ("b.pdf", b))
    sabado = extrato.filter(pl.col("dia") == _d("2026-06-06"))
    assert sabado.select("arquivo", "valor", "saldo_do_dia").rows() == [("a.pdf", -5.0, 980.0), ("a.pdf", -15.0, 980.0)]
    assert dias.select("dia", "arquivo", "n_lancamentos", "fecha").rows() == [
        (_d("2026-06-05"), "a.pdf", 0, None), (_d("2026-06-06"), "b.pdf", 2, True),
        (_d("2026-06-08"), "b.pdf", 1, True)]


def test_dois_lancamentos_iguais_no_mesmo_dia_ficam_dois_na_sobreposicao():
    linhas = ("03/06/2026 980,00", "03/06/2026 COMPRA DÉBITO CAFE FICTICIO -10,00",
              "03/06/2026 COMPRA DÉBITO CAFE FICTICIO -10,00", "02/06/2026 1.000,00")
    extrato, dias = _juntar(("a.pdf", _lista(*linhas)), ("b.pdf", _lista(*linhas, emitido="07/06/2026 10:00:00")))
    assert extrato.select("dia", "ordem", "valor", "arquivo").rows() == [
        (_d("2026-06-03"), 1, -10.0, "b.pdf"), (_d("2026-06-03"), 2, -10.0, "b.pdf")]
    assert dias["fecha"].to_list() == [None, True]


def test_saldos_diferentes_no_mesmo_dia_ficam_com_o_do_arquivo_dos_lancamentos_e_o_dia_e_marcado():
    # B, emitido depois, traz 04/06 só como saldo anterior, e diferente: fica o de A, que tem os lançamentos.
    outro = [B[0].replace("04/06/2026 1.240,00", "04/06/2026 1.239,00")]
    _, dias = _juntar(("a.pdf", A), ("b.pdf", outro))
    assert dias.select("dia", "arquivo", "saldo_do_dia", "divergente").rows() == [
        (_d("2026-05-31"), "a.pdf", 1050.0, False), (_d("2026-06-02"), "a.pdf", 1000.0, False),
        (_d("2026-06-04"), "a.pdf", 1240.0, True), (_d("2026-06-05"), "b.pdf", 1230.0, False),
        (_d("2026-06-08"), "b.pdf", 1195.0, False)]
    assert dias.filter(pl.col("dia") == _d("2026-06-04"))["fecha"].to_list() == [True]


def test_saldos_diferentes_num_dia_sem_lancamentos_ficam_com_o_emitido_mais_tarde():
    a = _lista("03/06/2026 1.000,00", emitido="05/06/2026 10:00:00")
    b = _lista("03/06/2026 999,00", emitido="06/06/2026 10:00:00")
    _, dias = _juntar(("z-velho.pdf", a), ("a-novo.pdf", b))
    assert dias.select("arquivo", "saldo_do_dia", "divergente").rows() == [("a-novo.pdf", 999.0, True)]


def test_arquivo_mais_novo_vence_o_mais_velho_com_mais_lancamentos_no_dia():
    # O banco tirou um lançamento de 04/06 depois de emitir o velho: o novo traz um só, e é ele que fica.
    novo = [A[0].replace("05/06/2026 10:00:00", "06/06/2026 10:00:00")
            .replace("04/06/2026 COMPRA DÉBITO MERCADO FICTICIO -10,00\n", "")]
    extrato, _ = _juntar(("velho.pdf", A), ("novo.pdf", novo))
    assert extrato.filter(pl.col("dia") == _d("2026-06-04")).select("arquivo", "descricao").rows() == [
        ("novo.pdf", "PIX RECEBIDO CICLANO FICTICIO")]


def test_o_mesmo_arquivo_duas_vezes_com_nomes_diferentes_nao_duplica():
    extrato, dias = _juntar(("a.pdf", A), ("copia-de-a.pdf", A))
    assert extrato.height == 4
    assert dias.height == 3
    assert set(extrato["arquivo"]) == {"copia-de-a.pdf"}   # empate: o nome maior, sempre o mesmo


def test_dia_igual_em_dois_arquivos_fica_com_o_emitido_mais_tarde():
    novo = [A[0].replace("05/06/2026 10:00:00", "06/06/2026 10:00:00").replace("MERCADO FICTICIO", "MERCADO NOVO")]
    extrato, _ = _juntar(("z-velho.pdf", A), ("a-novo.pdf", novo))
    assert "COMPRA DÉBITO MERCADO NOVO" in extrato["descricao"].to_list()
    assert "COMPRA DÉBITO MERCADO FICTICIO" not in extrato["descricao"].to_list()


def test_contas_diferentes_nao_se_misturam():
    lido = ler(A)
    lanc = pl.concat([lido.lancamentos.with_columns(**_origem(lido, "a.pdf")),
                      lido.lancamentos.with_columns(**_origem(lido, "outra.pdf", "p-bank-2"))])
    sald = pl.concat([lido.saldos.with_columns(**_origem(lido, "a.pdf")),
                      lido.saldos.with_columns(**_origem(lido, "outra.pdf", "p-bank-2"))])
    extrato, dias = juntar(lanc, sald)
    assert extrato.group_by("account_id").len().sort("account_id").rows() == [(BANK, 4), ("p-bank-2", 4)]
    assert dias.filter(pl.col("fecha").is_not_null())["fecha"].all()


def test_sem_arquivo_nenhum_as_tabelas_saem_vazias_e_tipadas():
    vazio = {"arquivo": pl.String, "emitido_em": pl.Datetime("us"), "account_id": pl.String}
    extrato, dias = juntar(pl.DataFrame(schema={**vazio, **LANCAMENTOS}), pl.DataFrame(schema={**vazio, **SALDOS}))
    assert (extrato.height, dias.height) == (0, 0)
    assert extrato.schema == pl.Schema(COLUNAS)
    assert dias.schema == pl.Schema(COLUNAS_SALDOS)


# --- o upload pelo app (df-7xk9.2) ----------------------------------------------------------------

def test_periodo_vai_do_saldo_anterior_ao_ultimo_lancamento():
    assert periodo(ler(A)) == (_d("2026-05-31"), _d("2026-06-05"))
    assert periodo(ler(_lista("03/06/2026 100,00"))) == (_d("2026-06-03"), _d("2026-06-03"))


def test_periodo_de_extrato_sem_lancamento_nem_saldo_para():
    vazio = ler(_lista())
    with pytest.raises(LayoutDesconhecido, match="sem lançamentos nem saldos"):
        periodo(vazio)


# --- a task ---------------------------------------------------------------------------------------

def _texto_pdf(texto):
    return texto.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("cp1252")


def _pdf(paginas):
    """Um PDF de texto puro, uma linha de texto por linha da página (Helvetica, WinAnsi)."""
    objetos = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    folhas = []
    for texto in paginas:
        conteudo = b"BT /F1 8 Tf 10 TL 30 800 Td " + b" ".join(
            b"(" + _texto_pdf(linha) + b") Tj T*" for linha in texto.splitlines()) + b" ET"
        objetos.append(b"<< /Length %d >>\nstream\n" % len(conteudo) + conteudo + b"\nendstream")
        objetos.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >>"
                       b" /Contents %d 0 R >>" % len(objetos))
        folhas.append(len(objetos))
    objetos[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % f for f in folhas), len(folhas))
    saida, posicoes = bytearray(b"%PDF-1.4\n"), []
    for numero, corpo in enumerate(objetos, start=1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n" % numero + corpo + b"\nendobj\n"
    xref = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    saida += b"".join(b"%010d 00000 n \n" % p for p in posicoes)
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, xref)
    return bytes(saida)


def _workspace(tmp_path, extratos=None, transfer_number="901/0001/0001234567-8", dono=None, contas=True):
    """`dono`: the owner dim_account gives the BANK account (pessoa; df-8x0m.23.6.8.4). `contas=False` leaves
    cleansed.accounts for the test to build."""
    ws = tmp_path / "ws"
    data = ws / "data"
    if contas:
        _delta_util.seed(data, "cleansed", "accounts", pl.DataFrame(
            {"id": [BANK, "p-card-1"], "type": ["BANK", "CREDIT"], "number": ["0001234567-8", "1234"],
             "transfer_number": [transfer_number, None]}))
    _delta_util.seed(data, "curated", "dim_account", pl.DataFrame(
        {"pluggy_account_id": [BANK, "p-card-1"], "account_uuid": ["banco-checking-3456", "banco-credit-1234"],
         "pessoa": [dono, None]}, schema_overrides={"pessoa": pl.String}))
    if extratos is not None:
        (data / "extratos").mkdir()
        for nome, paginas in extratos.items():
            (data / "extratos" / nome).write_bytes(_pdf(paginas))
    return ws


class _Saida(NamedTuple):
    returncode: int
    stdout: str
    stderr: str


def _saida(ns, capsys):
    # O código de saída e o que o script imprimiu, como um processo: um SystemExit com texto sai 1 com o texto
    # no stderr.
    saida = capsys.readouterr()
    codigo = getattr(ns.get("_system_exit"), "code", None)
    if isinstance(codigo, str):
        return _Saida(1, saida.out, saida.err + codigo + "\n")
    return _Saida(codigo or 0, saida.out, saida.err)


@pytest.fixture
def rodar(capsys, monkeypatch):
    """Roda a leitura (transform_extrato) no processo do teste (a cobertura vê o script), com `pypdf` no lugar
    do pacote: o real, um de mentira ou None (o import falha)."""
    def _rodar(ws, pypdf=pypdf):
        monkeypatch.setitem(sys.modules, "pypdf", pypdf)  # noqa: DF007 -- troca a biblioteca de terceiro e não código do produto
        return _saida(_delta_util.run_script("raw2cleansed", "raw2cleansed_extrato",
                                             ["--source", "extratos", "--target", "cleansed"], ws / "data"), capsys)
    return _rodar


@pytest.fixture
def curar(capsys):
    """Roda a task extrato do curated (cleansed.extrato* com o account_uuid e o dono) no processo do teste."""
    def _curar(ws):
        return _saida(_delta_util.run_script("cleansed2curated", "cleansed2curated_extrato",
                                             ["--source", "cleansed", "--target", "curated"], ws / "data"), capsys)
    return _curar


def _rodar_processo(ws):
    # Só este roda a task como processo, porque o que ele confere não existe no processo do teste: o
    # ambiente que o engine dá à task na prod (dataforge/tasks/python_handler.py), com PYTHONIOENCODING=utf-8,
    # em que o script imprime em UTF-8 e o engine lê de volta em UTF-8, qualquer que seja o locale.
    for arquivo in ("raw2cleansed/raw2cleansed_extrato.py", "functions/functions.py"):
        (ws / "scripts" / arquivo).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_delta_util.SCRIPTS / arquivo, ws / "scripts" / arquivo)
    (ws / "connections").mkdir()
    shutil.copy(_delta_util.ROOT / "connections" / "connections.yaml", ws / "connections" / "connections.yaml")
    # A conexão de verdade aponta para fora do workspace (../../ninho-dados/extratos, df-qut6.1): os PDFs vão
    # para onde ela resolve, que com o workspace em <tmp>/workspaces/GetFinance cai dentro do tmp.
    conexoes = yaml.safe_load((ws / "connections" / "connections.yaml").read_text(encoding="utf-8"))
    pasta = (ws / conexoes["connections"]["extratos"]["path"]).resolve()
    assert pasta.is_relative_to(ws.parent.parent.resolve())
    pasta.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(ws / "data" / "extratos", pasta)
    return subprocess.run(
        [sys.executable, str(ws / "scripts" / "raw2cleansed" / "raw2cleansed_extrato.py"),
         "--source", "extratos", "--target", "cleansed"],
        capture_output=True, encoding=OUTPUT_ENCODING, cwd=ws, check=False,
        env={**os.environ, "PYTHONIOENCODING": OUTPUT_ENCODING})


def _cifrado(paginas):
    escritor = pypdf.PdfWriter(clone_from=io.BytesIO(_pdf(paginas)))
    escritor.encrypt(user_password="senha-ficticia", algorithm="RC4-128")
    saida = io.BytesIO()
    escritor.write(saida)
    return saida.getvalue()


TABELAS = ("extrato", "extrato_saldos", "extrato_arquivos")


def _tabela(ws, nome, camada="cleansed"):
    return _delta_util.read(ws / "data", camada, nome)


def _achados(ws, verificacao):
    return json.loads((ws / "data" / "validation" / f"{verificacao}.json").read_text())["findings"]


def test_o_pdf_feito_aqui_tem_o_texto_que_o_banco_poe():
    paginas = [p.extract_text() for p in pypdf.PdfReader(io.BytesIO(_pdf(A + B))).pages]
    assert [linha.strip() for linha in paginas[1].splitlines()] == B[0].splitlines()


def test_task_no_processo_do_engine_imprime_em_utf8(tmp_path):
    ws = _workspace(tmp_path / "workspaces", {"a.pdf": A})
    result = _rodar_processo(ws)
    assert result.returncode == 0, result.stderr
    assert "extrato: 1 arquivo(s) lido(s), 4 lançamentos, 3 saldos do dia, 0 dia(s) que não fecham" in result.stdout


def test_task_grava_extrato_saldos_e_arquivos_no_cleansed_pelo_id_de_conta_do_pluggy(tmp_path, rodar):
    ws = _workspace(tmp_path, {"a.pdf": A, "b.PDF": B})
    (ws / "data" / "extratos" / "leia-me.txt").write_text("não é PDF", encoding="utf-8")
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    extrato, dias, arquivos = (_tabela(ws, t) for t in TABELAS)
    assert extrato.columns == list(COLUNAS)
    assert dias.columns == list(COLUNAS_SALDOS)
    assert set(extrato["account_id"]) == set(dias["account_id"]) == {BANK}
    assert (extrato.height, dias.height) == (6, 5)
    assert arquivos.select("arquivo", "account_id", "n_lancamentos", "n_saldos", "linhas_ignoradas").rows() == [
        ("a.pdf", BANK, 4, 3, 0), ("b.PDF", BANK, 3, 3, 0)]
    assert "extrato: 2 arquivo(s) lido(s), 6 lançamentos, 5 saldos do dia, 0 dia(s) que não fecham" in result.stdout
    for verificacao in ("raw.extratos", "cleansed.extrato", "cleansed.extrato_saldos", "cleansed.extrato_arquivos"):
        assert _achados(ws, verificacao) == []
    assert not (ws / "data" / "curated" / "extrato").exists()   # o curated é da task extrato


def _conta_bank_no_raw(raw, conta_id, item, dia):
    # Uma partição de raw/accounts com a conta BANK do extrato sob `conta_id`, como o Pluggy a entrega.
    pasta = raw / "accounts" / f"ingestion_date={dia}"
    pasta.mkdir(parents=True)
    pl.DataFrame({"id": [conta_id], "itemId": [item], "type": ["BANK"], "subtype": ["CHECKING_ACCOUNT"],
                  "name": ["Conta"], "balance": ["10.0"], "currencyCode": ["BRL"], "number": ["0001234567-8"],
                  "bankData": ["{'transferNumber': '901/0001/0001234567-8'}"], "ingested_at": [dia]}
                 ).write_parquet(pasta / "data.parquet")


def test_conta_recriada_no_pluggy_continua_achando_exatamente_uma_conta(tmp_path, rodar):
    # df-plnmm: a conta apagada e recriada no Pluggy volta com outro id; cleansed.accounts fica com uma linha,
    # a do id atual, e o PDF casa com ela.
    ws = _workspace(tmp_path, {"a.pdf": A}, contas=False)
    _conta_bank_no_raw(ws / "data" / "raw", "p-bank-velho", "item-velho", "2026-06-01")
    _conta_bank_no_raw(ws / "data" / "raw", "p-bank-novo", "item-novo", "2026-06-02")
    _delta_util.run_script("raw2cleansed", "raw2cleansed_accounts", ["--source", "raw", "--target", "cleansed"],
                           ws / "data")
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert "AVISO" not in result.stdout
    assert set(_tabela(ws, "extrato")["account_id"]) == {"p-bank-novo"}
    assert _tabela(ws, "extrato_arquivos")["account_id"].to_list() == ["p-bank-novo"]


@pytest.mark.parametrize("dono", ["pessoa-ana", None])
def test_o_curated_leva_o_account_uuid_e_o_dono_pelo_dim_account_sem_perder_linha(tmp_path, rodar, curar, dono):
    ws = _workspace(tmp_path, {"a.pdf": A, "b.PDF": B}, dono=dono)
    assert rodar(ws).returncode == 0
    result = curar(ws)
    assert result.returncode == 0, result.stderr
    extrato, dias, arquivos = (_tabela(ws, t, "curated") for t in TABELAS)
    assert extrato.columns == ["arquivo", "account_uuid", "pessoa", "dia", "ordem", "descricao", "valor",
                               "saldo_do_dia"]
    assert [t.height for t in (extrato, dias, arquivos)] == [6, 5, 2]
    for tabela in (extrato, dias, arquivos):
        assert tabela["account_uuid"].to_list() == ["banco-checking-3456"] * tabela.height
        assert tabela["pessoa"].to_list() == [dono] * tabela.height
    assert extrato.drop("account_uuid", "pessoa").equals(_tabela(ws, "extrato").drop("account_id"))
    for tabela in TABELAS:
        assert _achados(ws, f"curated.{tabela}") == []


def test_o_curated_sem_o_extrato_no_cleansed_nao_grava_nada(tmp_path, curar):
    ws = _workspace(tmp_path)
    result = curar(ws)
    assert result.returncode == 0, result.stderr
    assert "nada gravado" in result.stdout
    assert not (ws / "data" / "curated" / "extrato").exists()


def test_task_imprime_e_grava_as_linhas_ignoradas_sem_achado(tmp_path, rodar):
    ws = _workspace(tmp_path, {"a.pdf": [A[0].replace("02/06/2026 1.000,00", "UM TITULO NO MEIO\n02/06/2026 1.000,00")]})
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert ("extrato: arquivo 1 de 1 (2026-05-31 a 2026-06-05): 4 lançamentos, 3 saldos, 1 linha(s) ignorada(s)"
            in result.stdout)
    assert "a.pdf" not in result.stdout
    assert _tabela(ws, "extrato_arquivos")["linhas_ignoradas"].to_list() == [1]
    assert _achados(ws, "cleansed.extrato_arquivos") == []


def test_task_imprime_os_dias_que_nao_fecham_sem_valores(tmp_path, rodar):
    ws = _workspace(tmp_path, {"a.pdf": [A[0].replace("04/06/2026 1.240,00", "04/06/2026 1.234,00")]})
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert "1 dia(s) que não fecham 2026-06-04" in result.stdout
    assert not any(v in result.stdout for v in ("1.234", "1234", "FICTICIA", BANK, "12345"))


@pytest.mark.parametrize("extratos", [None, {}], ids=["pasta-ausente", "pasta-vazia"])
@pytest.mark.parametrize("sem_pypdf", [False, True], ids=["com-pypdf", "sem-pypdf"])
def test_pasta_vazia_ou_ausente_grava_tabelas_vazias_e_nao_falha(tmp_path, rodar, extratos, sem_pypdf):
    ws = _workspace(tmp_path, extratos)
    result = rodar(ws, None if sem_pypdf else pypdf)
    assert result.returncode == 0, result.stderr
    for tabela in TABELAS:
        assert _tabela(ws, tabela).height == 0
    assert "extrato: 0 arquivo(s) lido(s), 0 lançamentos, 0 saldos do dia, 0 dia(s) que não fecham" in result.stdout
    assert "AVISO" not in result.stdout
    assert (ws / "data" / "extratos").exists() == (extratos is not None)   # a task só lê a pasta


def test_pdf_na_pasta_sem_pypdf_avisa_nao_mexe_nas_tabelas_e_nao_falha(tmp_path, rodar):
    # O que o extrato provou não volta numa rodada sem a biblioteca (df-5exw.8).
    ws = _workspace(tmp_path, {"a.pdf": A})
    assert rodar(ws).returncode == 0
    antes = {tabela: _tabela(ws, tabela) for tabela in TABELAS}
    assert antes["extrato"].height == 4
    result = rodar(ws, None)
    assert result.returncode == 0, result.stderr
    assert "AVISO: 1 PDF(s) na pasta, mas a biblioteca pypdf não está instalada" in result.stdout
    for tabela, quadro in antes.items():
        assert _tabela(ws, tabela).equals(quadro), tabela


def test_pdf_na_pasta_sem_pypdf_e_sem_tabelas_nao_grava_nada(tmp_path, rodar):
    ws = _workspace(tmp_path, {"a.pdf": A})
    result = rodar(ws, None)
    assert result.returncode == 0, result.stderr
    assert not (ws / "data" / "cleansed" / "extrato").exists()


_ERROS = {"OSError": OSError, "KeyError": KeyError, "NotImplementedError": NotImplementedError,
          "zlib.error": zlib.error, "RuntimeError": RuntimeError}


class _PaginaDeMentira:
    def __init__(self, texto):
        self.texto = texto

    def extract_text(self):
        return self.texto


class _LeitorDeMentira:
    # Lê o arquivo como texto (as páginas separadas por \f); quando o texto é o nome de um erro, levanta esse
    # erro com o caminho do arquivo na mensagem.
    def __init__(self, caminho):
        texto = caminho.read_text(encoding="utf-8")
        if texto in _ERROS:
            raise _ERROS[texto](f"falha de mentira em {caminho}")
        self.pages = [_PaginaDeMentira(p) for p in texto.split("\f")]


def _pypdf_de_mentira():
    modulo = types.ModuleType("pypdf")
    modulo.PdfReader = _LeitorDeMentira
    return modulo


def _motivos(stdout):
    # {"arquivo N de M": motivo} do aviso dos arquivos ruins.
    aviso = next(linha for linha in stdout.splitlines() if "ficaram de fora: " in linha)
    return dict(parte.split(": ", 1) for parte in aviso.split("ficaram de fora: ", 1)[1].strip().split("; "))


@pytest.mark.parametrize("erro", ["OSError", "KeyError", "NotImplementedError", "zlib.error", "RuntimeError"])
def test_qualquer_erro_lendo_um_pdf_isola_o_arquivo_e_avisa_sem_falhar(tmp_path, rodar, erro):
    ws = _workspace(tmp_path, {})
    (ws / "data" / "extratos" / "a.pdf").write_text("\f".join(A), encoding="utf-8")
    (ws / "data" / "extratos" / "conta-ficticia-99.pdf").write_text(erro, encoding="utf-8")
    result = rodar(ws, _pypdf_de_mentira())
    assert result.returncode == 0, result.stderr
    assert "extrato: AVISO: 1 arquivo(s) ruim(ns) ficaram de fora: arquivo 2 de 2: não deu para ler: " in result.stdout
    assert erro.split(".")[-1] in _motivos(result.stdout)["arquivo 2 de 2"]
    assert "conta-ficticia-99" not in result.stderr + result.stdout
    assert _tabela(ws, "extrato_arquivos")["arquivo"].to_list() == ["a.pdf"]


def test_arquivos_ruins_ficam_de_fora_com_um_aviso_e_os_bons_sao_gravados(tmp_path, rodar):
    ws = _workspace(tmp_path, {"a.pdf": A, "cortado.pdf": [A[0].replace(RODAPE, "")],
                               "data-ruim.pdf": [A[0].replace("02/06/2026 1.000,00", "31/02/2026 1.000,00")],
                               "outra-conta.pdf": [A[0].replace("conta: 1234567-8", "conta: 9999999-0")]})
    (ws / "data" / "extratos" / "quebrado.pdf").write_bytes(b"isto nao e um pdf")
    (ws / "data" / "extratos" / "cifrado.pdf").write_bytes(_cifrado(A))
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert "extrato: AVISO: 5 arquivo(s) ruim(ns) ficaram de fora" in result.stdout
    # Pela ordem do nome: a, cifrado, cortado, data-ruim, outra-conta, quebrado.
    motivos = _motivos(result.stdout)
    assert list(motivos) == [f"arquivo {posicao} de 6" for posicao in range(2, 7)]
    for posicao, motivo in ((2, "não deu para ler"), (3, "que fecha a lista"), (4, "data impossível 31/02/2026"),
                            (5, "casam com 0 contas BANK"), (6, "não deu para ler")):
        assert motivo in motivos[f"arquivo {posicao} de 6"], posicao
    for nome in ("cifrado.pdf", "cortado.pdf", "data-ruim.pdf", "outra-conta.pdf", "quebrado.pdf"):
        assert nome not in result.stderr + result.stdout, nome
    assert set(_tabela(ws, "extrato")["arquivo"]) == {"a.pdf"}
    assert _tabela(ws, "extrato_arquivos")["arquivo"].to_list() == ["a.pdf"]
    assert "extrato: 1 arquivo(s) lido(s), 4 lançamentos" in result.stdout
    # O aviso que chega à tela (data_warnings): um achado com a posição de cada arquivo, nunca o nome.
    (achado,) = _achados(ws, "raw.extratos")
    assert (achado["count"], achado["keys"]) == (5, [f"arquivo {posicao} de 6" for posicao in range(2, 7)])


def _estragar(ws, nome):
    (ws / "data" / "extratos" / nome).write_bytes(b"isto nao e um pdf")


def test_pdf_lido_que_passa_a_falhar_mantem_o_que_ganhou_e_o_dia_inteiro(tmp_path, rodar, curar):
    # b.pdf (emitido depois de a.pdf) ganhou 05/06, 06/06 e 08/06; ruim na segunda rodada, ele continua com esses
    # dias inteiros (lançamentos e saldo): a.pdf, mais velho, não fica com a metade de 05/06 (df-5exw.8.1).
    ws = _workspace(tmp_path, {"a.pdf": A, "b.pdf": B})
    assert rodar(ws).returncode == 0
    antes = {tabela: _tabela(ws, tabela) for tabela in TABELAS}
    _estragar(ws, "b.pdf")
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert ("extrato: AVISO: 1 desses arquivo(s) ruim(ns) já tinham sido lidos e mantêm as linhas da rodada "
            "anterior, nos dias em que são os emitidos mais tarde: arquivo 2 de 2") in result.stdout
    assert "extrato: 1 arquivo(s) lido(s), 6 lançamentos" in result.stdout
    assert "b.pdf" not in result.stdout
    for tabela in TABELAS:
        assert _tabela(ws, tabela).equals(antes[tabela]), tabela
    assert _tabela(ws, "extrato").filter(pl.col("dia") == _d("2026-06-05"))["arquivo"].to_list() == ["b.pdf"]
    (achado,) = _achados(ws, "raw.extratos")
    assert achado["keys"] == ["arquivo 2 de 2"]
    assert curar(ws).returncode == 0
    assert _tabela(ws, "extrato", "curated")["account_uuid"].null_count() == 0


def test_pdf_bom_mais_novo_ganha_o_dia_de_um_mantido_com_lancamentos_e_saldo(tmp_path, rodar):
    # c.pdf, emitido depois de b.pdf e com outro saldo em 08/06, chega quando b.pdf fica ruim: os dias que os dois
    # trazem ficam com c.pdf, o saldo também, e o saldo diferente de b.pdf só marca o dia divergente.
    ws = _workspace(tmp_path, {"a.pdf": A, "b.pdf": B})
    assert rodar(ws).returncode == 0
    _estragar(ws, "b.pdf")
    c = [B[0].replace("08/06/2026 09:00:00", "09/06/2026 09:00:00").replace("08/06/2026 1.195,00",
                                                                          "08/06/2026 1.194,00")]
    (ws / "data" / "extratos" / "c.pdf").write_bytes(_pdf(c))
    assert rodar(ws).returncode == 0
    extrato = _tabela(ws, "extrato")
    assert set(extrato.filter(pl.col("dia") >= _d("2026-06-05"))["arquivo"]) == {"c.pdf"}
    assert extrato.height == 6
    saldos = _tabela(ws, "extrato_saldos").filter(pl.col("dia") >= _d("2026-06-05"))
    assert saldos.select("dia", "arquivo", "saldo_do_dia", "divergente").rows() == [
        (_d("2026-06-05"), "c.pdf", 1230.0, False), (_d("2026-06-08"), "c.pdf", 1194.0, True)]
    assert _tabela(ws, "extrato_arquivos")["arquivo"].to_list() == ["a.pdf", "c.pdf", "b.pdf"]


def test_pdf_apagado_da_pasta_sai_das_tabelas(tmp_path, rodar):
    ws = _workspace(tmp_path, {"a.pdf": A, "b.pdf": B})
    assert rodar(ws).returncode == 0
    (ws / "data" / "extratos" / "b.pdf").unlink()
    assert rodar(ws).returncode == 0
    for tabela in TABELAS:
        assert set(_tabela(ws, tabela)["arquivo"]) == {"a.pdf"}, tabela


def test_pdf_lido_que_passa_a_falhar_numa_conta_que_saiu_do_cleansed_nao_volta(tmp_path, rodar):
    # Sem a conta em cleansed.accounts o curated não acharia o dono: as linhas antigas não voltam.
    ws = _workspace(tmp_path, {"a.pdf": A})
    assert rodar(ws).returncode == 0
    _delta_util.seed(ws / "data", "cleansed", "accounts", pl.DataFrame(
        {"id": ["p-card-1"], "type": ["CREDIT"], "number": ["1234"], "transfer_number": [None]},
        schema_overrides={"transfer_number": pl.String}))
    _estragar(ws, "a.pdf")
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert "mantêm as linhas" not in result.stdout
    for tabela in TABELAS:
        assert _tabela(ws, tabela).is_empty(), tabela


def test_saldos_diferentes_no_mesmo_dia_nao_param_a_task_e_o_dia_sai_marcado(tmp_path, rodar):
    ws = _workspace(tmp_path, {"a.pdf": A, "b.pdf": [B[0].replace("04/06/2026 1.240,00", "04/06/2026 1.239,00")]})
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert "AVISO: 1 dia(s) com saldos diferentes em arquivos diferentes" in result.stdout
    assert result.stdout.rstrip().splitlines()[-2].endswith(": 2026-06-04")
    assert not any(v in result.stdout for v in ("a.pdf", "b.pdf", "1.239", "1239"))
    dias = _tabela(ws, "extrato_saldos")
    assert dias.filter(pl.col("divergente"))["dia"].to_list() == [_d("2026-06-04")]
    assert _tabela(ws, "extrato").height == 6
    assert _achados(ws, "cleansed.extrato_saldos") == []


# --- o extrato em OFX (df-maqba.2) ------------------------------------------------------------------

def _ofx(lancamentos, saldo=("2026-06-30", "69.50"), conta="1234567-8", agencia="1", gerado="20260701120000[0:GMT]"):
    """Um extrato em OFX na forma que o banco manda (df-maqba.1): (dia ISO, valor em texto, descrição) por lançamento."""
    def instante(dia):
        return dia.replace("-", "") + "000000[-3:BRT]"
    corpo = "".join(f"<STMTTRN>\n<TRNTYPE>{'DEBIT' if valor.startswith('-') else 'CREDIT'}</TRNTYPE>\n"
                    f"<DTPOSTED>{instante(dia)}</DTPOSTED>\n<TRNAMT>{valor}</TRNAMT>\n"
                    f"<FITID>00000000-0000-0000-0000-{n:012d}</FITID>\n<MEMO>{memo}</MEMO>\n</STMTTRN>\n"
                    for n, (dia, valor, memo) in enumerate(lancamentos))
    return ("OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nENCODING:UTF-8\n<OFX>\n<SIGNONMSGSRSV1><SONRS>"
            f"<DTSERVER>{gerado}</DTSERVER></SONRS></SIGNONMSGSRSV1>\n<BANKMSGSRSV1><STMTTRNRS><STMTRS>\n"
            f"<BANKACCTFROM><BANKID>0901</BANKID><BRANCHID>{agencia}</BRANCHID><ACCTID>{conta}</ACCTID>"
            f"<ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM>\n<BANKTRANLIST>\n{corpo}</BANKTRANLIST>\n"
            f"<LEDGERBAL>\n<BALAMT>{saldo[1]}</BALAMT>\n<DTASOF>{instante(saldo[0])}</DTASOF>\n</LEDGERBAL>\n"
            "<BALLIST><BAL><NAME>RENDIMENTO</NAME><VALUE>0.10</VALUE></BAL></BALLIST>\n"
            "</STMTRS></STMTTRNRS></BANKMSGSRSV1>\n</OFX>\n")


JUNHO = [("2026-06-05", "100.00", "PIX RECEBIDO FULANA FICTICIA"), ("2026-06-06", "-30.50", "COMPRA LOJA FICTICIA &amp; CIA"),
         ("2026-06-06", "-0.01", "TARIFA")]
JULHO = [("2026-07-02", "-9.50", "COMPRA PADARIA FICTICIA")]
A_MAIS = "<DTPOSTED>20260607000000[-3:BRT]</DTPOSTED>\n<TRNAMT>-1.00</TRNAMT>\n<MEMO>A MAIS</MEMO>\n"   # o miolo de um lançamento


def test_ofx_da_agencia_conta_emissao_lancamentos_na_ordem_do_dia_e_o_saldo_do_ultimo_dia():
    lido = ler_ofx(_ofx(JUNHO))
    assert (lido.agencia, lido.conta, lido.emitido_em, lido.ignoradas) == ("1", "12345678", datetime(2026, 7, 1, 12), 0)
    assert lido.lancamentos.schema == pl.Schema(LANCAMENTOS)
    assert lido.lancamentos.rows() == [(_d("2026-06-05"), 1, "PIX RECEBIDO FULANA FICTICIA", 100.0),
                                       (_d("2026-06-06"), 1, "COMPRA LOJA FICTICIA & CIA", -30.5),
                                       (_d("2026-06-06"), 2, "TARIFA", -0.01)]
    assert lido.saldos.schema == pl.Schema(SALDOS)
    assert lido.saldos.rows() == [(_d("2026-06-30"), 69.5)]
    assert periodo(lido) == (_d("2026-06-05"), _d("2026-06-30"))


def test_ofx_sem_lancamento_tem_so_o_saldo():
    lido = ler_ofx(_ofx([]))
    assert (lido.lancamentos.height, lido.saldos.height) == (0, 1)


@pytest.mark.parametrize("texto", [
    "",
    _ofx(JUNHO).replace("</OFX>", ""),                                         # cortado
    _ofx(JUNHO).replace("<BANKACCTFROM>", "<BANKACCTFROM><ACCTID>9-9</ACCTID>"),   # duas contas
    _ofx(JUNHO).replace("<LEDGERBAL>", "<X>").replace("</LEDGERBAL>", "</X>"),   # sem o saldo final
    _ofx([("2026-06-05", "100,00", "VIRGULA")]),
    _ofx([("2026-06-05", "1e3", "EXPOENTE")]),
    _ofx(JUNHO).replace("<MEMO>TARIFA</MEMO>", ""),                              # lançamento sem descrição
    _ofx(JUNHO, saldo=("2026-06-30", "nan")),
    _ofx([("2026-06-05", "9" * 400 + ".00", "INFINITO")]),
    _ofx(JUNHO).replace("</BANKTRANLIST>", "<STMTTRN>\n" + A_MAIS + "</BANKTRANLIST>"),                # não fecha
    _ofx(JUNHO).replace("</BANKTRANLIST>", A_MAIS + "</STMTTRN>\n</BANKTRANLIST>"),                    # não abre
    _ofx(JUNHO).replace("</BANKTRANLIST>", "</BANKTRANLIST>\n<STMTTRN>\n" + A_MAIS + "</STMTTRN>"),    # fora da lista
    _ofx(JUNHO).replace("</LEDGERBAL>", "</LEDGERBAL><LEDGERBAL><BALAMT>1.00</BALAMT></LEDGERBAL>"),
    _ofx(JUNHO).replace("<BANKTRANLIST>", "<BANKTRANLIST></BANKTRANLIST><BANKTRANLIST>"),
    _ofx(JUNHO).replace("20260605000000", "FULANA DE TAL 1"),
], ids=["vazio", "cortado", "duas-contas", "sem-saldo", "valor-com-virgula", "valor-com-expoente", "sem-memo",
        "saldo-nan", "valor-infinito", "lancamento-sem-fechar", "lancamento-sem-abrir", "lancamento-fora-da-lista",
        "dois-saldos", "duas-listas", "data-com-texto"])
def test_ofx_fora_da_forma_para_em_vez_de_gravar_errado(texto):
    with pytest.raises(LayoutDesconhecido):
        ler_ofx(texto)


def test_ofx_com_data_impossivel_para_e_diz_qual_e_a_que_nao_e_data_nao_vai_para_a_mensagem():
    impossivel, com_texto = _ofx([("2026-02-31", "1.00", "X")]), _ofx(JUNHO).replace("20260605000000", "FULANA DE TAL 1")
    with pytest.raises(LayoutDesconhecido, match="data impossível 20260231000000"):
        ler_ofx(impossivel)
    with pytest.raises(LayoutDesconhecido) as erro:
        ler_ofx(com_texto)
    assert "FULANA" not in str(erro.value)


def test_ofx_so_troca_as_entidades_com_ponto_e_virgula_e_um_e_comercial_cru_fica():
    lido = ler_ofx(_ofx([("2026-06-05", "1.00", "LOJA &REGIONAL &amp; A&lt;B")]))
    assert lido.lancamentos["descricao"].to_list() == ["LOJA &REGIONAL & A<B"]


def test_ofx_com_milhares_de_lancamentos_abertos_sem_fechar_para_logo():
    texto = _ofx(JUNHO).replace("</BANKTRANLIST>", "<STMTTRN>x" * 20000 + "</BANKTRANLIST>")
    with pytest.raises(LayoutDesconhecido):
        ler_ofx(texto)


@given(st.lists(st.tuples(st.integers(0, 29), st.integers(-10**9, 10**9),
                          st.text(st.characters(codec="utf-8", exclude_characters="<&", exclude_categories=["Cc", "Cs", "Z"]),
                                  min_size=1)), max_size=8))
def test_propriedade_o_que_o_ofx_traz_e_o_que_a_leitura_devolve(lancamentos):
    # Dias em ordem como o banco manda; centavos inteiros viram o texto 0.00 e voltam sem perder um centavo.
    linhas = [(date(2026, 6, 1) + timedelta(days=dia), centavos, memo) for dia, centavos, memo in sorted(lancamentos)]
    texto = _ofx([(dia.isoformat(), f"{'-' if c < 0 else ''}{abs(c) // 100}.{abs(c) % 100:02d}", memo)
                  for dia, c, memo in linhas])
    lido = ler_ofx(texto).lancamentos
    assert lido.select("dia", "descricao").rows() == [(dia, memo) for dia, _, memo in linhas]
    assert [round(v * 100) for v in lido["valor"]] == [c for _, c, _ in linhas]
    assert lido["ordem"].to_list() == [sum(1 for d, _, _ in linhas[:i + 1] if d == linhas[i][0]) for i in range(len(linhas))]


def test_dois_ofx_seguidos_fecham_a_conta_entre_os_saldos_finais():
    junho, julho = ler_ofx(_ofx(JUNHO)), ler_ofx(_ofx(JULHO, saldo=("2026-07-31", "60.00"), gerado="20260801093000[0:GMT]"))
    lidos = [("jun.ofx", junho), ("jul.ofx", julho)]
    extrato, dias = juntar(pl.concat([lido.lancamentos.with_columns(**_origem(lido, nome)) for nome, lido in lidos]),
                           pl.concat([lido.saldos.with_columns(**_origem(lido, nome)) for nome, lido in lidos]))
    assert extrato.height == 4
    assert dias.select("dia", "saldo_anterior", "soma_lancamentos", "diferenca", "fecha").rows() == [
        (_d("2026-06-30"), None, 69.49, None, None), (_d("2026-07-31"), 69.5, -9.5, 0.0, True)]


def _por_ofx(ws, nome="n.ofx", **opcoes):
    (ws / "data" / "extratos" / nome).write_text(_ofx(JUNHO, **opcoes), encoding="utf-8")


def test_task_le_o_ofx_ao_lado_do_pdf_e_sem_pypdf_quando_so_ha_ofx(tmp_path, rodar):
    # A conta do OFX (agência 1) casa com a mesma conta BANK do PDF (agência 0001): zeros à esquerda não contam.
    ws = _workspace(tmp_path, {"a.pdf": A})
    _por_ofx(ws, "N.OFX")
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert _tabela(ws, "extrato_arquivos").select("arquivo", "account_id", "n_lancamentos", "n_saldos").rows() == [
        ("N.OFX", BANK, 3, 1), ("a.pdf", BANK, 4, 3)]
    assert "extrato: 2 arquivo(s) lido(s)" in result.stdout
    (ws / "data" / "extratos" / "a.pdf").unlink()
    result = rodar(ws, None)
    assert result.returncode == 0, result.stderr
    assert "AVISO" not in result.stdout
    assert _tabela(ws, "extrato_arquivos")["arquivo"].to_list() == ["N.OFX"]


def test_task_deixa_de_fora_o_ofx_ruim_e_o_de_conta_que_nao_casa_sem_dizer_o_nome(tmp_path, rodar):
    ws = _workspace(tmp_path, {})
    _por_ofx(ws, "bom.ofx")
    _por_ofx(ws, "zz-conta.ofx", conta="7654321-0")
    (ws / "data" / "extratos" / "zz-sem-fim.ofx").write_text(_ofx(JUNHO).replace("</OFX>", ""), encoding="utf-8")
    (ws / "data" / "extratos" / "zz-cp1252.ofx").write_bytes(_ofx(JUNHO).replace("TARIFA", "TARIFÃ").encode("cp1252"))
    result = rodar(ws)
    assert result.returncode == 0, result.stderr
    assert _tabela(ws, "extrato_arquivos")["arquivo"].to_list() == ["bom.ofx"]
    assert "3 arquivo(s) ruim(ns) ficaram de fora" in result.stdout
    assert "zz-" not in result.stdout
