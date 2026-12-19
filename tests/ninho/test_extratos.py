"""The statement PDFs through the server (df-8x0m.23.19.8): the upload and its refusals, the list per
person, and the apply's job (``refazer``) asked of the engine by its command line. Only made-up statements: the
text is the layout the pipeline's reader knows, with invented names and values, in a PDF made here."""
import asyncio
import os
import shutil
import sqlite3
import time
import uuid
from contextlib import closing

import polars as pl
import pytest

from ninho.financas import aplicar, extratos
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, AUTH, BETO, IDS

ROTA = "/api/financas/extratos"
PDF_TIPO = {"Content-Type": "application/pdf"}
COLUNAS = "Data Lançamentos Descrição Valor (R$) Saldo (R$)"   # the pipeline reader's CABECALHO_COLUNAS
BANCO_A, BANCO_B = "p-bank-1", "p-bank-2"


def _linhas_do_cabecalho(emitido, agencia, conta, colunas):
    return "\n".join([
        "FULANO DE TAL", f"CPF: 000.000.000-00 agência: {agencia} conta: {conta}", "Saldo em conta", "R$ 100,00",
        "Extrato conta corrente",
        f"Período de visualização: 01/06/2026 até 05/06/2026 Emitido em: {emitido}",
        "Lançamentos futuros", "Saídas futuras", colunas, "30/06/2026 SAÍDA SEGURO FICTICIO -8,70",
        "Lançamentos", colunas])


def _texto(linhas, emitido="05/06/2026 10:00:00", conta="1234567-8", agencia="0001"):
    """The pages of a statement of the known layout: the header, the list (newest first) and the closing."""
    rodape = "\n".join(["Posição consolidada", "Descrição Valor", "Saldo R$ 999,99", "01/07/2026 NADA DEPOIS DAQUI CONTA -1,00"])
    return [_linhas_do_cabecalho(emitido, agencia, conta, COLUNAS) + "\n" + "\n".join(linhas) + "\n" + rodape]


A_LINHAS = ["05/06/2026 COMPRA DÉBITO PADARIA FICTICIA -10,00", "04/06/2026 1.240,00",
            "04/06/2026 PIX RECEBIDO CICLANO FICTICIO 250,00", "02/06/2026 1.000,00", "31/05/2026 1.050,00"]
B_LINHAS = ["08/06/2026 1.195,00", "08/06/2026 COMPRA DÉBITO FARMACIA FICTICIA -30,00", "05/06/2026 1.230,00",
            "04/06/2026 1.240,00"]


def _texto_pdf(texto):
    return texto.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("cp1252")


def _pdf_de(paginas):
    """A text-only PDF, one line of text per line of the page (Helvetica, WinAnsi)."""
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


def _pdf(linhas=None, **opcoes) -> bytes:
    """A made-up statement as a PDF; A (31/05 to 05/06) unless other lines are given."""
    return _pdf_de(_texto(A_LINHAS if linhas is None else linhas, **opcoes))


def _ofx(lancamentos=(("20260605", "100.00"), ("20260606", "-30.50")), conta="1234567-8", ate="20260630") -> bytes:
    """A made-up statement in the OFX shape the pipeline's reader knows (df-maqba.2), for the agency 1."""
    corpo = "".join(f"<STMTTRN><DTPOSTED>{dia}000000[-3:BRT]</DTPOSTED><TRNAMT>{valor}</TRNAMT>"
                    "<MEMO>COMPRA FICTICIA</MEMO></STMTTRN>" for dia, valor in lancamentos)
    return ("OFXHEADER:100\n<OFX><DTSERVER>20260701120000[0:GMT]</DTSERVER><BANKACCTFROM><BRANCHID>1</BRANCHID>"
            f"<ACCTID>{conta}</ACCTID></BANKACCTFROM><BANKTRANLIST>{corpo}</BANKTRANLIST><LEDGERBAL>"
            f"<BALAMT>69.50</BALAMT><DTASOF>{ate}000000[-3:BRT]</DTASOF></LEDGERBAL></OFX>\n").encode()


def _enviar_ofx(cliente, nome="extrato-2026-06.ofx", corpo=None, tipo="application/x-ofx"):
    return cliente.post(ROTA, params={"nome": nome}, content=_ofx() if corpo is None else corpo,
                        headers={"Content-Type": tipo}, auth=AUTH)


def _enviar(cliente, nome="extrato-2026-01.pdf", corpo=None, auth=AUTH, cabecalhos=PDF_TIPO):
    return cliente.post(ROTA, params={"nome": nome}, content=_pdf() if corpo is None else corpo,
                        headers=cabecalhos, auth=auth)


def _donos(workspace, donos: dict[str, str | None]) -> None:
    """The published dim_account with these owners (id of cleansed.accounts -> person id, None: nobody's).
    Its ``account_uuid`` is another value, in the shape the pipeline writes (``<bank>-<kind>-<last 4>``), as
    on a real lake: the owner is found by ``pluggy_account_id``."""
    pl.DataFrame({"account_uuid": [f"banco-ficticio-checking-{n:04d}" for n in range(len(donos))],
                  "pluggy_account_id": list(donos), "name": ["Conta falsa"] * len(donos),
                  "institution": ["Banco falso"] * len(donos), "type": ["BANK"] * len(donos),
                  "pessoa": list(donos.values())}, schema_overrides={"pessoa": pl.String}).write_delta(
        str(workspace / "data" / "curated" / "dim_account"), mode="overwrite",
        delta_write_options={"schema_mode": "overwrite"})


@pytest.fixture(autouse=True)
def contas(workspace):
    """The accounts the pipeline would have published: two BANK accounts and a card, all ana's (and the
    id a reconnection gives the first one)."""
    _donos(workspace, dict.fromkeys([BANCO_A, BANCO_B, "p-card-1", "p-bank-novo"], IDS["ana"]))
    pl.DataFrame({"id": [BANCO_A, BANCO_B, "p-card-1"], "type": ["BANK", "BANK", "CREDIT"],
                  "number": ["0001234567-8", "99999-9", "1234"],
                  "transfer_number": ["901/0001/0001234567-8", "901/0001/99999-9", None]}).write_delta(
        str(workspace / "data" / "cleansed" / "accounts"), mode="overwrite",
        delta_write_options={"schema_mode": "overwrite"})


def _trocar_job(workspace, script="print('lido')\n") -> None:
    """Make the apply's job one task that runs `script`, so the test needs no statements."""
    (workspace / "scripts" / "t_extrato.py").write_text(script, encoding="utf-8")
    (workspace / "jobs" / "refazer" / "job.yaml").write_text(
        "name: refazer\ntasks:\n  - name: t\n    retry: {attempts: 1, delay_seconds: 0}\n    script: t_extrato.py\n",
        encoding="utf-8")


@pytest.fixture
def pasta(banco):
    return banco.parent / "extratos"


def _banco_diz(banco, sql, *args):
    with closing(sqlite3.connect(banco)) as conn:
        return conn.execute(sql, args).fetchall()


def test_envio_aceito_guarda_o_pdf_ao_lado_do_banco_e_pede_o_job_que_chega_a_sucesso(cliente, workspace, pasta):
    _trocar_job(workspace)
    r = _enviar(cliente)
    assert r.status_code == 201, r.text
    assert (pasta / "extrato-2026-01.pdf").read_bytes() == _pdf()
    assert [p.name for p in pasta.iterdir()] == ["extrato-2026-01.pdf"]   # no temporary is left
    assert r.json()["periodo"] == {"de": "2026-05-31", "ate": "2026-06-05"}
    assert r.json()["execucao"]["job"] == "refazer"
    fim = cliente.get(f"{ROTA}/{r.json()['execucao']['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert (fim.status_code, fim.json()["state"]) == (200, "success")


def test_a_lista_traz_so_os_enviados_da_pessoa_logada(cliente, workspace, banco):
    _trocar_job(workspace)
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas"])
    _donos(workspace, {BANCO_A: IDS["ana"], BANCO_B: IDS["beto"]})
    assert _enviar(cliente, "da-ana.pdf").status_code == 201
    assert _enviar(cliente, "do-beto.pdf", _pdf(B_LINHAS, conta="99999-9"), auth=BETO).status_code == 201
    da_ana = cliente.get(ROTA, auth=ANA).json()["arquivos"]
    do_beto = cliente.get(ROTA, auth=BETO).json()["arquivos"]
    assert [a["arquivo"] for a in da_ana] == ["da-ana.pdf"]
    assert [a["arquivo"] for a in do_beto] == ["do-beto.pdf"]
    assert da_ana[0]["tamanho"] == len(_pdf())


def test_a_lista_nao_traz_linha_sem_arquivo_nem_pdf_posto_a_mao(cliente, workspace, pasta):
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf").status_code == 201
    assert _enviar(cliente, "b.pdf", _pdf(B_LINHAS)).status_code == 201
    (pasta / "a.pdf").unlink()   # the row stays, the file is gone
    (pasta / "da-mao.pdf").write_bytes(_pdf(B_LINHAS, emitido="09/06/2026 09:00:00"))
    assert [a["arquivo"] for a in cliente.get(ROTA, auth=AUTH).json()["arquivos"]] == ["b.pdf"]


def test_lista_vazia_sem_pasta_nem_tabela_e_nao_cria_nada(cliente, pasta, banco):
    assert cliente.get(ROTA, auth=AUTH).json() == {"arquivos": []}
    assert not pasta.exists()
    assert _banco_diz(banco, "SELECT name FROM sqlite_master WHERE name LIKE '%extratos%'") == []


def test_sem_login_e_401(cliente):
    assert cliente.get(ROTA).status_code == 401
    assert cliente.post(ROTA, params={"nome": "a.pdf"}, content=_pdf(), headers=PDF_TIPO).status_code == 401
    assert cliente.post(f"{ROTA}/job").status_code == 401
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}").status_code == 401


def test_quem_nao_tem_financas_e_403_em_cada_rota(cliente):
    assert _enviar(cliente, auth=BETO).status_code == 403
    assert cliente.get(ROTA, auth=BETO).status_code == 403
    assert cliente.post(f"{ROTA}/job", auth=BETO).status_code == 403
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}", auth=BETO).status_code == 403


@pytest.mark.parametrize("nome", ["../fora.pdf", "a/b.pdf", "a\\b.pdf", "..pdf", "a..b.pdf", ".oculto.pdf", "sem-extensao",
                                  "texto.txt", "CON.pdf", "con.foo.pdf", "NUL.2026.pdf", "com1.x.pdf", "Lpt9 .x.pdf",
                                  "\u212aon.pdf", "\u017fa.pdf", " a.pdf", "a.pdf ", "x" * 200 + ".pdf", "",
                                  "/etc/passwd.pdf", "C:\\x.pdf", "a\x00.pdf"])
def test_nome_que_poderia_ser_caminho_ou_aparelho_e_recusado_e_nada_e_escrito(cliente, pasta, banco, nome):
    r = _enviar(cliente, nome)
    assert r.status_code == 422, r.text
    assert not pasta.exists()
    assert not (banco.parent.parent / "fora.pdf").exists()


def test_sem_o_nome_e_422(cliente):
    assert cliente.post(ROTA, content=_pdf(), headers=PDF_TIPO, auth=AUTH).status_code == 422


@pytest.mark.parametrize("cabecalhos", [{}, {"Content-Type": "text/plain"}, {"Content-Type": "multipart/form-data; boundary=x"}])
def test_tipo_que_nao_e_pdf_e_415(cliente, pasta, cabecalhos):
    assert _enviar(cliente, cabecalhos=cabecalhos).status_code == 415
    assert not pasta.exists()


@pytest.mark.parametrize("corpo", [b"", b"nao sou um pdf", b"%PDF-1.4\nsem fim", b"<html>%PDF-</html>\n%%EOF",
                                   b"%PDF-1.4\nlixo que parece um pdf mas nao e\n%%EOF\n"])
def test_conteudo_que_nao_e_pdf_legivel_e_422_e_nao_cria_a_pasta(cliente, pasta, corpo):
    r = _enviar(cliente, corpo=corpo)
    assert r.status_code == 422, r.text
    assert not pasta.exists()


@pytest.mark.parametrize("corpo", [_pdf_de(["um PDF qualquer\nsem extrato"]),
                                   _pdf_de([_texto([])[0] + "\n03/06/2026 COMPRA SEM FIM -1,00"]),
                                   _pdf([])], ids=["outro-pdf", "cortado", "sem-dias"])
def test_pdf_que_nao_e_extrato_no_layout_conhecido_e_422_sem_gravar(cliente, pasta, banco, corpo):
    r = _enviar(cliente, corpo=corpo)
    assert r.status_code == 422, r.text
    assert "layout" in r.json()["detail"]
    assert not pasta.exists()
    assert _banco_diz(banco, "SELECT name FROM sqlite_master WHERE name LIKE '%extratos%'") == []


def test_extrato_de_conta_que_nao_casa_com_nenhuma_conta_bank_e_422(cliente, pasta):
    r = _enviar(cliente, corpo=_pdf(conta="7654321-0"))
    assert r.status_code == 422, r.text
    assert "casam com 0 contas" in r.json()["detail"]
    assert not pasta.exists()


def test_duas_contas_bank_iguais_no_cadastro_e_422(cliente, workspace, pasta):
    pl.DataFrame({"id": [BANCO_A, BANCO_B], "type": ["BANK", "BANK"], "number": ["0001234567-8", "0001234567-8"],
                  "transfer_number": ["901/0001/0001234567-8", "901/0001/0001234567-8"]}).write_delta(
        str(workspace / "data" / "cleansed" / "accounts"), mode="overwrite",
        delta_write_options={"schema_mode": "overwrite"})
    r = _enviar(cliente)
    assert r.status_code == 422
    assert "casam com 2 contas" in r.json()["detail"]
    assert not pasta.exists()


def test_sem_a_tabela_de_contas_nenhuma_conta_casa(cliente, workspace, pasta):
    shutil.rmtree(workspace / "data" / "cleansed" / "accounts")
    assert _enviar(cliente).status_code == 422
    assert not pasta.exists()


def test_corpo_acima_do_limite_pelo_tamanho_dito_e_413_sem_ler_uma_parte_do_corpo():
    lido = []

    async def corpo():
        lido.append("lido")
        yield b"x"

    leitura = extratos.ler_corpo(corpo(), str(extratos.LIMITE + 1))
    with pytest.raises(extratos.Recusa) as erro:
        asyncio.run(leitura)
    assert erro.value.motivo == "grande"
    assert lido == []   # the generator never ran: not one chunk was read


def test_corpo_acima_do_limite_pelo_tamanho_dito_e_413_na_rota_e_nao_cria_a_pasta(cliente, pasta, monkeypatch):
    monkeypatch.setattr(extratos, "LIMITE", 100)
    r = _enviar(cliente, corpo=_pdf())
    assert r.status_code == 413, r.text
    assert not pasta.exists()


def test_corpo_acima_do_limite_sem_tamanho_dito_e_413_ao_ler_e_nao_cria_a_pasta(cliente, pasta, monkeypatch):
    monkeypatch.setattr(extratos, "LIMITE", 100)

    def partes():
        for _ in range(10):
            yield b"%PDF-" + b"x" * 50

    r = cliente.post(ROTA, params={"nome": "a.pdf"}, content=partes(), headers=PDF_TIPO, auth=AUTH)   # chunked, no length
    assert r.status_code == 413, r.text
    assert not pasta.exists()


def test_mesmo_conteudo_com_outro_nome_e_409_sem_dizer_quem_enviou(cliente, workspace, pasta, banco):
    _trocar_job(workspace)
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas"])
    assert _enviar(cliente, "a.pdf").status_code == 201
    _donos(workspace, {BANCO_A: IDS["beto"]})   # the account became his after she sent it
    r = _enviar(cliente, "b.pdf", auth=BETO)
    assert r.status_code == 409
    assert "ana" not in r.text.lower()
    assert [p.name for p in pasta.iterdir()] == ["a.pdf"]


def test_mesmo_periodo_e_conta_com_outro_conteudo_e_nome_e_409(cliente, workspace, pasta):
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf").status_code == 201
    reemitido = _pdf(emitido="06/06/2026 08:00:00")
    r = _enviar(cliente, "outro.pdf", reemitido)
    assert r.status_code == 409, r.text
    assert "período" in r.json()["detail"]
    assert [p.name for p in pasta.iterdir()] == ["a.pdf"]


def test_mesmo_periodo_e_conta_depois_de_uma_reconexao_que_trocou_a_id_e_409(cliente, workspace, pasta, banco):
    """A reconnection of the Pluggy gives the account a new id; the row of the first upload keeps the old
    one, and the statement's agency and account still say it is the same account (df-f1uar)."""
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf").status_code == 201
    pl.DataFrame({"id": ["p-bank-novo", BANCO_B], "type": ["BANK", "BANK"], "number": ["0001234567-8", "99999-9"],
                  "transfer_number": ["901/0001/0001234567-8", "901/0001/99999-9"]}).write_delta(
        str(workspace / "data" / "cleansed" / "accounts"), mode="overwrite",
        delta_write_options={"schema_mode": "overwrite"})
    r = _enviar(cliente, "outro.pdf", _pdf(emitido="06/06/2026 08:00:00"))
    assert r.status_code == 409, r.text
    assert "período" in r.json()["detail"]
    assert _banco_diz(banco, "SELECT conta_id FROM financas_extratos_enviados") == [(BANCO_A,)]
    assert [p.name for p in pasta.iterdir()] == ["a.pdf"]


def test_mesmo_periodo_de_outra_conta_deixa_enviar(cliente, workspace, pasta):
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf").status_code == 201
    assert _enviar(cliente, "b.pdf", _pdf(conta="99999-9")).status_code == 201


def test_mesmo_periodo_com_o_pdf_antigo_apagado_deixa_enviar(cliente, workspace, pasta):
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf").status_code == 201
    (pasta / "a.pdf").unlink()
    assert _enviar(cliente, "outro.pdf", _pdf(emitido="06/06/2026 08:00:00")).status_code == 201


def test_mesmo_nome_com_outro_periodo_e_409_e_nao_sobrescreve(cliente, workspace, pasta):
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf").status_code == 201
    r = _enviar(cliente, "a.pdf", _pdf(B_LINHAS, emitido="08/06/2026 09:00:00"))
    assert r.status_code == 409
    assert (pasta / "a.pdf").read_bytes() == _pdf()
    assert [p.name for p in pasta.iterdir()] == ["a.pdf"]


def test_pdf_posto_a_mao_com_os_mesmos_bytes_tambem_e_409(cliente, pasta):
    pasta.mkdir()
    (pasta / "Extrato do banco.PDF").write_bytes(_pdf())
    assert _enviar(cliente).status_code == 409
    assert [p.name for p in pasta.iterdir()] == ["Extrato do banco.PDF"]


def test_o_temporario_de_um_envio_morto_e_apagado_no_envio_seguinte(cliente, workspace, pasta):
    _trocar_job(workspace)
    pasta.mkdir()
    velho, novo = pasta / ".subindo-velho.parcial", pasta / ".subindo-novo.parcial"
    velho.write_bytes(b"x")
    novo.write_bytes(b"x")
    antigo = time.time() - extratos.VIDA_PARCIAL - 60
    os.utime(velho, (antigo, antigo))
    assert _enviar(cliente).status_code == 201
    assert not velho.exists()
    assert novo.exists()


def test_falha_ao_gravar_a_linha_nao_deixa_pdf_orfao_e_o_reenvio_passa(cliente, workspace, pasta, banco, monkeypatch):
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf").status_code == 201
    (pasta / "a.pdf").unlink()
    with closing(sqlite3.connect(banco)) as conn:   # from now on no row can be written
        conn.execute("CREATE TRIGGER sem_linha BEFORE INSERT ON financas_extratos_enviados "
                     "BEGIN SELECT RAISE(ABORT, 'falhou'); END")
        conn.commit()
    with pytest.raises(sqlite3.DatabaseError):
        _enviar(cliente, "b.pdf")
    assert [p.name for p in pasta.iterdir()] == []
    with closing(sqlite3.connect(banco)) as conn:
        conn.execute("DROP TRIGGER sem_linha")
        conn.commit()
    assert _enviar(cliente, "b.pdf").status_code == 201


def test_falha_depois_do_link_desfaz_o_link_e_a_linha(cliente, workspace, pasta, banco, monkeypatch):
    _trocar_job(workspace)
    ligar = os.link

    def liga_e_cai(origem, destino):
        ligar(origem, destino)
        raise OSError("caiu depois do link")

    monkeypatch.setattr(extratos.os, "link", liga_e_cai)
    with pytest.raises(OSError, match="caiu"):
        _enviar(cliente, "a.pdf")
    monkeypatch.setattr(extratos.os, "link", ligar)
    assert [p.name for p in pasta.iterdir()] == []
    assert _banco_diz(banco, "SELECT arquivo FROM financas_extratos_enviados") == []
    assert _enviar(cliente, "a.pdf").status_code == 201


def test_sem_o_motor_o_pdf_fica_e_a_resposta_e_502_dizendo_isso(cliente, pasta, tmp_path, monkeypatch):
    monkeypatch.setenv("NINHO_DATAFORGE", str(tmp_path / "nao-existe"))
    r = _enviar(cliente)
    assert r.status_code == 502
    assert "foi guardado como extrato-2026-01.pdf" in r.json()["detail"]
    assert str(tmp_path) not in r.text
    assert (pasta / "extrato-2026-01.pdf").is_file()


def test_extrato_enviado_com_o_refazer_rodando_e_lido_pela_rodada_na_fila_atras_dele(cliente, workspace, pasta):
    """df-5exw.20, against the real engine: the running refazer has read the folder already, so each upload
    while it runs answers one run queued behind it, the same for both, and that run reads both files (df-6p3iu)."""
    lidos, sinal = workspace / "lidos.txt", workspace / "pode-acabar"
    _trocar_job(workspace, f"import pathlib, time\npasta, sinal = pathlib.Path({str(pasta)!r}), pathlib.Path({str(sinal)!r})\n"
                           f"with pathlib.Path({str(lidos)!r}).open('a') as f:\n"
                           "    f.write(','.join(sorted(p.name for p in pasta.glob('*.pdf'))) + '\\n')\n"
                           "fim = time.monotonic() + 60\n"
                           "while not sinal.exists() and time.monotonic() < fim:\n    time.sleep(0.05)\n")
    primeiro = _enviar(cliente, "a.pdf").json()["execucao"]
    fim = time.monotonic() + 60
    while not lidos.exists():   # the first run has read the folder
        assert time.monotonic() < fim, aplicar.andamento(workspace, primeiro["run_id"])
        time.sleep(0.05)
    segundo = _enviar(cliente, "b.pdf", _pdf(conta="99999-9"))
    terceiro = _enviar(cliente, "c.pdf", _pdf(B_LINHAS))
    sinal.touch()
    assert (segundo.status_code, terceiro.status_code) == (201, 201), terceiro.text
    na_fila = segundo.json()["execucao"]
    assert na_fila["run_id"] != primeiro["run_id"]
    assert na_fila["state"] in ("pending", "waiting")
    assert terceiro.json()["execucao"]["run_id"] == na_fila["run_id"]
    fim = cliente.get(f"{ROTA}/{na_fila['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert fim.json()["state"] == "success"
    assert lidos.read_text(encoding="utf-8").splitlines() == ["a.pdf", "a.pdf,b.pdf,c.pdf"]


def test_pedir_o_job_de_novo_devolve_a_execucao(cliente, workspace):
    _trocar_job(workspace)
    r = cliente.post(f"{ROTA}/job", auth=AUTH)
    assert r.status_code == 202, r.text
    assert r.json()["job"] == "refazer"
    fim = cliente.get(f"{ROTA}/{r.json()['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert fim.json()["state"] == "success"


def test_andamento_de_id_desconhecido_e_404_e_o_que_nao_e_uuid_e_422(cliente):
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}", auth=AUTH).status_code == 404
    assert cliente.get(f"{ROTA}/--help", auth=AUTH).status_code == 422


def _recusa(r) -> tuple[int, dict]:
    return r.status_code, r.json()


@pytest.fixture
def beto_com_financas(banco):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas"])
    return banco


def test_extrato_da_conta_de_outra_pessoa_e_recusado_igual_a_uma_conta_que_nao_existe(cliente, workspace, pasta, banco,
                                                                                        beto_com_financas):
    """df-8x0m.23.6.8.8: the account of the PDF must be of the person sending it. Another person's is the
    refusal of an account that matches nothing, the same status and text, also when she already sent that
    period or those very bytes: the answer tells nothing about the other's account."""
    _trocar_job(workspace)
    nenhuma = _recusa(_enviar(cliente, "x.pdf", _pdf(conta="7654321-0"), auth=BETO))
    assert nenhuma[0] == 422
    assert _recusa(_enviar(cliente, "x.pdf", auth=BETO)) == nenhuma   # ana's account
    assert _enviar(cliente, "a.pdf").status_code == 201
    assert _recusa(_enviar(cliente, "x.pdf", auth=BETO)) == nenhuma   # the same bytes she sent
    assert _recusa(_enviar(cliente, "x.pdf", _pdf(emitido="06/06/2026 08:00:00"), auth=BETO)) == nenhuma   # her period
    assert [p.name for p in pasta.iterdir()] == ["a.pdf"]
    assert _banco_diz(banco, "SELECT pessoa_id FROM financas_extratos_enviados") == [(IDS["ana"],)]


@pytest.mark.parametrize("admin", [False, True], ids=["pessoa comum", "admin"])
def test_extrato_de_conta_sem_dono_so_o_admin_envia(cliente, workspace, pasta, banco, admin):
    _trocar_job(workspace)
    _donos(workspace, {BANCO_A: None, BANCO_B: IDS["beto"]})
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", admin)
    nenhuma = _recusa(_enviar(cliente, "x.pdf", _pdf(conta="7654321-0")))
    assert _recusa(_enviar(cliente, "y.pdf", _pdf(conta="99999-9"))) == nenhuma   # beto's: not even for the admin
    r = _enviar(cliente, "a.pdf")   # nobody's
    assert (r.status_code == 201) is admin, r.text
    if not admin:
        assert _recusa(r) == nenhuma


@pytest.mark.parametrize("admin", [False, True], ids=["pessoa comum", "admin"])
def test_conta_que_o_dim_account_nao_tem_nao_e_de_ninguem_nem_para_o_admin(cliente, workspace, pasta, banco, admin):
    """An id of cleansed.accounts that dim_account does not have (the connector made the account again
    under a new id, before the next run): its owner is unknown, so nobody sends for it."""
    _donos(workspace, {BANCO_B: IDS["ana"]})
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", admin)
    assert _recusa(_enviar(cliente, "a.pdf")) == _recusa(_enviar(cliente, "x.pdf", _pdf(conta="7654321-0")))
    assert not pasta.exists()


@pytest.mark.parametrize("caso", [(estrago, admin) for estrago in ("sem a tabela", "sem a coluna pessoa", "sem a coluna do id")
                                  for admin in (False, True)], ids=str)
def test_sem_os_donos_publicados_nenhum_extrato_e_aceito(cliente, workspace, pasta, banco, caso):
    """Fails closed: without dim_account's owners no account is anyone's, the admin's neither; 503, and it says why."""
    estrago, admin = caso
    tabela = workspace / "data" / "curated" / "dim_account"
    if estrago == "sem a tabela":
        shutil.rmtree(tabela)
    else:
        coluna = "pessoa" if estrago == "sem a coluna pessoa" else "pluggy_account_id"
        pl.read_delta(str(tabela)).drop(coluna).write_delta(str(tabela), mode="overwrite",
                                                             delta_write_options={"schema_mode": "overwrite"})
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", admin)
    r = _enviar(cliente)
    assert (r.status_code, r.json()["detail"]) == (
        503, "o dono das contas não está publicado (dim_account): nenhum extrato é aceito até o pipeline rodar")
    assert not pasta.exists()


# --- the statement in OFX (df-maqba.2) ---------------------------------------------------------------

def test_envio_de_ofx_aceito_guarda_o_arquivo_com_o_periodo_e_a_lista_o_traz(cliente, workspace, pasta, banco):
    _trocar_job(workspace)
    r = _enviar_ofx(cliente)
    assert r.status_code == 201, r.text
    assert (pasta / "extrato-2026-06.ofx").read_bytes() == _ofx()
    assert r.json()["periodo"] == {"de": "2026-06-05", "ate": "2026-06-30"}
    assert _banco_diz(banco, "SELECT conta_id FROM financas_extratos_enviados") == [(BANCO_A,)]
    assert [a["arquivo"] for a in cliente.get(ROTA, auth=AUTH).json()["arquivos"]] == ["extrato-2026-06.ofx"]


@pytest.mark.parametrize(("nome", "tipo"), [("a.ofx", "application/pdf"), ("a.pdf", "application/x-ofx"),
                                            ("a.ofx", "text/plain")])
def test_tipo_que_nao_e_o_do_nome_e_415(cliente, pasta, nome, tipo):
    assert _enviar_ofx(cliente, nome, tipo=tipo).status_code == 415
    assert not pasta.exists()


@pytest.mark.parametrize("corpo", [b"", b"\xff\xfe nao e utf-8", _pdf(), _ofx().replace(b"</OFX>", b""),
                                   _ofx(conta="7654321-0"), _ofx((("20260231", "1.00"),))],
                         ids=["vazio", "nao-utf8", "um-pdf", "cortado", "outra-conta", "data-impossivel"])
def test_ofx_que_nao_se_le_ou_de_conta_que_nao_casa_e_422_sem_gravar(cliente, pasta, corpo):
    r = _enviar_ofx(cliente, corpo=corpo)
    assert r.status_code == 422, r.text
    assert not pasta.exists()


def test_ofx_repetido_ou_do_mesmo_periodo_e_conta_e_409(cliente, workspace, pasta):
    _trocar_job(workspace)
    assert _enviar_ofx(cliente, "a.ofx").status_code == 201
    assert _enviar_ofx(cliente, "igual.ofx").status_code == 409
    r = _enviar_ofx(cliente, "outro.ofx", _ofx((("20260605", "100.00"), ("20260606", "-30.00"))))
    assert (r.status_code, "período" in r.json()["detail"]) == (409, True)
    assert _enviar_ofx(cliente, "julho.ofx", _ofx((("20260702", "-9.50"),), ate="20260731")).status_code == 201
    assert sorted(p.name for p in pasta.iterdir()) == ["a.ofx", "julho.ofx"]
