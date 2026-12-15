"""A task fetch_extratos (df-maqba.4): o extrato em OFX que o banco manda por e-mail vai da caixa para a pasta
de extratos. A caixa é de mentira (nenhum teste abre uma conexão), e todo valor é fictício."""
import imaplib
import json
import ssl
from email.message import EmailMessage

import pytest

from tests import _delta_util
from tests.test_extrato import JULHO, JUNHO, _ofx, _saida, _workspace

BANCO = "Banco Ficticio <extrato@nubank.com.br>"
TODAS = b'(\\HasNoChildren \\All) "/" "[Gmail]/Todos os e-mails"'


GMAIL = "mx.google.com; dkim=pass header.i=@nubank.com.br; spf=pass; dmarc=pass (p=REJECT) header.from=nubank.com.br"


def _mensagem(*anexos, de=BANCO, nome="NU_0000000_01JUN2026_30JUN2026.ofx", conferida=GMAIL):
    mensagem = EmailMessage()
    mensagem["Authentication-Results"] = conferida
    mensagem["Authentication-Results"] = "mx.google.com; dmarc=pass (o que o remetente pôs, abaixo do do Gmail)"
    mensagem["From"], mensagem["Subject"] = de, "Seu extrato"
    mensagem.set_content("Segue o extrato pedido.")
    for anexo in anexos:
        mensagem.add_attachment(anexo, maintype="application", subtype="x-ofx", filename=nome)
    return mensagem.as_bytes()


class _Caixa:
    """O pouco do imaplib.IMAP4_SSL que a task usa; qualquer outro comando (marcar, mover, apagar) não existe
    aqui e derrubaria a task."""

    def __init__(self, mensagens, pastas, pedidos):
        self.mensagens, self.pastas, self.pedidos = mensagens, pastas, pedidos

    def login(self, usuario, senha):
        self.pedidos.append(("login", usuario, senha))

    def list(self):
        return "OK", self.pastas

    def select(self, pasta, readonly=False):
        self.pedidos.append(("select", pasta, readonly))

    def search(self, charset, *criterio):
        self.pedidos.append(("search", *criterio))
        return "OK", [b" ".join(str(n).encode() for n in range(1, len(self.mensagens) + 1))]

    def fetch(self, numero, partes):
        self.pedidos.append(("fetch", partes))
        mensagem = self.mensagens[int(numero) - 1]
        # None: a mensagem foi apagada depois da busca. Antes da mensagem, o aviso de outra que mudou.
        return "OK", [None] if mensagem is None else [b"7 (FLAGS (\\Seen))", (b"cabecalho", mensagem), b")"]

    def logout(self):
        self.pedidos.append(("logout",))


@pytest.fixture
def buscar(capsys, monkeypatch):
    """Roda a task no processo do teste com a caixa de mentira no lugar do servidor; devolve a saída e os
    pedidos feitos à caixa. `abrir` troca o que acontece ao conectar."""
    def _buscar(ws, mensagens=(), pastas=(TODAS,), abrir=None, credenciais=True):
        pedidos = []
        for variavel in ("EXTRATO_IMAP_USUARIO", "EXTRATO_IMAP_SENHA"):
            if credenciais:
                monkeypatch.setenv(variavel, "ficticio")
            else:
                monkeypatch.delenv(variavel, raising=False)
        monkeypatch.setattr(imaplib, "IMAP4_SSL",  # noqa: DF007 -- troca o servidor de e-mail da biblioteca padrão e não código do produto
                            abrir or (lambda servidor, ssl_context, timeout: _Caixa(list(mensagens), list(pastas), pedidos)))
        saida = _saida(_delta_util.run_script("landing", "email2extratos",
                                              ["--source", "cleansed", "--target", "extratos"], ws / "data"), capsys)
        return saida, pedidos
    return _buscar


def _guardados(ws):
    pasta = ws / "data" / "extratos"
    return sorted(f.name for f in pasta.iterdir()) if pasta.is_dir() else []


def test_o_anexo_ofx_do_banco_vira_um_arquivo_na_pasta_e_a_caixa_so_e_lida(tmp_path, buscar):
    ws = _workspace(tmp_path)
    saida, pedidos = buscar(ws, [_mensagem(_ofx(JUNHO).encode())])
    assert saida.returncode == 0, saida.stderr
    assert len(_guardados(ws)) == 1
    nome = _guardados(ws)[0]
    assert (nome[:28], nome[-4:]) == ("email-2026-06-05-2026-06-30-", ".ofx")
    assert (ws / "data" / "extratos" / nome).read_text(encoding="utf-8") == _ofx(JUNHO)
    assert ("select", '"[Gmail]/Todos os e-mails"', True) in pedidos
    assert ("search", "X-GM-RAW", '"from:nubank.com.br filename:ofx newer_than:60d"') in pedidos
    assert pedidos[-2:] == [("fetch", "(BODY.PEEK[])"), ("logout",)]
    assert "1 guardado(s)" in saida.stdout
    assert not [texto for texto in ("NU_", "ficticio", nome) if texto in saida.stdout]
    assert json.loads((ws / "data" / "validation" / "raw.extratos_email.json").read_text())["findings"] == []


def test_sem_a_pasta_de_todos_os_emails_le_a_caixa_de_entrada(tmp_path, buscar):
    ws = _workspace(tmp_path)
    _, pedidos = buscar(ws, [_mensagem(_ofx(JUNHO).encode())], pastas=[b'(\\HasNoChildren) "/" "INBOX"'])
    assert ("select", "INBOX", True) in pedidos
    assert len(_guardados(ws)) == 1


def test_o_repetido_nao_e_gravado_de_novo_nem_o_que_ja_esta_na_pasta_sob_outro_nome(tmp_path, buscar):
    ws = _workspace(tmp_path)
    (ws / "data" / "extratos").mkdir()
    (ws / "data" / "extratos" / "enviado-pela-tela.ofx").write_text(_ofx(JULHO), encoding="utf-8", newline="")
    mensagens = [_mensagem(_ofx(JUNHO).encode(), _ofx(JULHO).encode()), _mensagem(_ofx(JUNHO).encode())]
    saida, _ = buscar(ws, mensagens)
    assert "1 guardado(s), 2 já guardado(s), 0 recusado(s)" in saida.stdout
    antes = _guardados(ws)
    assert len(antes) == 2
    saida, _ = buscar(ws, mensagens)
    assert "0 guardado(s), 3 já guardado(s)" in saida.stdout
    assert _guardados(ws) == antes


@pytest.mark.parametrize("de", ["Banco <extrato@nubank.com.br.exemplo.org>", "extrato@outronubank.com.br",
                                "nubank.com.br <alguem@exemplo.org>", ""])
def test_a_mensagem_de_outro_remetente_e_ignorada(tmp_path, buscar, de):
    ws = _workspace(tmp_path)
    saida, _ = buscar(ws, [_mensagem(_ofx(JUNHO).encode(), de=de)])
    assert saida.returncode == 0, saida.stderr
    assert _guardados(ws) == []
    assert "1 mensagem(ns) na busca, 1 ignorada(s)" in saida.stdout


@pytest.mark.parametrize("conferida", [
    "mx.google.com; dkim=pass; spf=pass; dmarc=fail (p=REJECT) header.from=nubank.com.br",
    "mx.google.com; dkim=pass; spf=pass",
    "exemplo.org; dmarc=pass header.from=nubank.com.br",
], ids=["dmarc-falhou", "sem-dmarc", "nao-e-do-gmail"])
def test_o_from_do_banco_sem_o_dmarc_que_o_gmail_conferiu_e_ignorado(tmp_path, buscar, conferida):
    ws = _workspace(tmp_path)
    saida, _ = buscar(ws, [_mensagem(_ofx(JUNHO).encode(), conferida=conferida)])
    assert _guardados(ws) == []
    assert "1 ignorada(s)" in saida.stdout


def test_a_conexao_confere_o_certificado_do_servidor(tmp_path, buscar):
    contextos = []

    def abrir(servidor, ssl_context, timeout):
        contextos.append((servidor, ssl_context.verify_mode, ssl_context.check_hostname))
        raise OSError("basta ver o contexto")
    buscar(_workspace(tmp_path), abrir=abrir)
    assert contextos == [("imap.gmail.com", ssl.CERT_REQUIRED, True)]


def test_a_mensagem_apagada_depois_da_busca_e_a_pasta_de_nome_literal_nao_derrubam_a_task(tmp_path, buscar):
    ws = _workspace(tmp_path)
    literal = (b'(\\HasNoChildren) "/" {9}', b'com "aspas"')
    saida, pedidos = buscar(ws, [None, _mensagem(_ofx(JUNHO).encode())], pastas=[literal, TODAS])
    assert saida.returncode == 0, saida.stderr
    assert ("select", '"[Gmail]/Todos os e-mails"', True) in pedidos
    assert "1 mensagem(ns) na busca, 0 ignorada(s)" in saida.stdout
    assert "1 anexo(s) OFX do remetente, 1 guardado(s)" in saida.stdout


def test_um_nome_que_ja_existe_na_pasta_nunca_e_sobrescrito(tmp_path, buscar):
    ws = _workspace(tmp_path)
    buscar(ws, [_mensagem(_ofx(JUNHO).encode())])
    guardado = ws / "data" / "extratos" / _guardados(ws)[0]
    guardado.write_text("outro conteúdo sob o mesmo nome", encoding="utf-8")
    saida, _ = buscar(ws, [_mensagem(_ofx(JUNHO).encode())])
    assert saida.returncode == 0, saida.stderr
    assert "0 guardado(s), 1 já guardado(s)" in saida.stdout
    assert guardado.read_text(encoding="utf-8") == "outro conteúdo sob o mesmo nome"
    assert _guardados(ws) == [guardado.name]


def test_a_mensagem_de_um_subdominio_do_banco_vale(tmp_path, buscar):
    ws = _workspace(tmp_path)
    buscar(ws, [_mensagem(_ofx(JUNHO).encode(), de="extrato@mail.nubank.com.br")])
    assert len(_guardados(ws)) == 1


def _falha_ao_abrir(erro):
    def abrir(servidor, ssl_context, timeout):
        raise erro
    return abrir


class _LoginRecusado(_Caixa):
    def login(self, usuario, senha):
        raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] ficticio@exemplo.org")


@pytest.mark.parametrize("abrir,tipo", [
    (_falha_ao_abrir(OSError("rede fora do ar")), "OSError"),
    (_falha_ao_abrir(TimeoutError("sem resposta")), "TimeoutError"),
    (lambda servidor, ssl_context, timeout: _LoginRecusado([], [], []), "error"),
], ids=["sem-rede", "sem-resposta", "login-recusado"])
def test_a_caixa_fora_do_ar_avisa_e_nao_derruba_a_rodada(tmp_path, buscar, abrir, tipo):
    ws = _workspace(tmp_path)
    saida, _ = buscar(ws, abrir=abrir)
    assert saida.returncode == 0, saida.stderr
    achados = json.loads((ws / "data" / "validation" / "raw.extratos_email.json").read_text())["findings"]
    assert [(a["severity"], a["count"]) for a in achados] == [("suspicious", 1)]
    assert tipo in json.dumps(achados)
    assert "exemplo.org" not in saida.stdout + json.dumps(achados)
    assert _guardados(ws) == []


def test_sem_as_credenciais_nenhuma_conexao_e_aberta(tmp_path, buscar):
    ws = _workspace(tmp_path)
    saida, _ = buscar(ws, abrir=_falha_ao_abrir(AssertionError("abriu uma conexão")), credenciais=False)
    assert saida.returncode == 0, saida.stderr
    assert "nada a buscar" in saida.stdout
    assert not (ws / "data" / "validation" / "raw.extratos_email.json").exists()


def test_o_anexo_que_nao_e_um_extrato_de_uma_conta_dos_dados_fica_de_fora_sem_ser_nomeado(tmp_path, buscar):
    ws = _workspace(tmp_path)
    mensagens = [_mensagem(_ofx(JUNHO).replace("</OFX>", "").encode(),            # cortado
                           _ofx(JUNHO, conta="7654321-0").encode(),               # conta que não está nos dados
                           _ofx(JUNHO).replace("TARIFA", "TARIFÃ").encode("cp1252"),   # não é UTF-8
                           b"")]
    saida, _ = buscar(ws, mensagens)
    assert saida.returncode == 0, saida.stderr
    assert "4 anexo(s) OFX do remetente, 0 guardado(s), 0 já guardado(s), 4 recusado(s)" in saida.stdout
    assert _guardados(ws) == []
    assert "7654321" not in saida.stdout


def test_um_anexo_que_nao_e_ofx_e_um_anexo_grande_demais_nao_entram(tmp_path, buscar):
    ws = _workspace(tmp_path)
    pdf = _mensagem(_ofx(JUNHO).encode(), nome="NU_0000000_01JUN2026_30JUN2026.pdf")
    saida, _ = buscar(ws, [pdf])
    assert "0 ignorada(s), 0 anexo(s) OFX do remetente" in saida.stdout
    grande = _ofx(JUNHO).encode() + b" " * (20 * 1024 * 1024)
    saida, _ = buscar(ws, [_mensagem(grande)])
    assert "1 recusado(s)" in saida.stdout
    assert _guardados(ws) == []
