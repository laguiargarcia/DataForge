# email2extratos.py — task `fetch_extratos` (df-maqba.4): o extrato que o banco manda por e-mail quando a pessoa o
# pede no app (em OFX, anexado) vai da caixa de e-mail para a pasta da conexão `extratos`, onde a task
# transform_extrato o lê na mesma rodada. Flat, top-to-bottom.
# - Só lê a caixa: abre a pasta em modo de leitura e busca cada mensagem com BODY.PEEK (não marca como lida, não
#   move, não apaga). A caixa é a do Gmail (IMAP com senha de app; a busca usa a extensão X-GM-RAW dele).
# - Sem EXTRATO_IMAP_USUARIO e EXTRATO_IMAP_SENHA no ambiente (dev, CI, a demo) não abre conexão nenhuma.
# - Caixa fora do ar ou login recusado: deixa um achado suspicious (o aviso da tela) e termina bem; a rodada segue
#   com os extratos que já estão na pasta.
# - A conexão confere o certificado do servidor (o imaplib, sozinho, não confere): a senha de app abre a caixa
#   inteira e não vai para quem só diz ser o Gmail.
# - Uma mensagem só conta se o From é do domínio do banco e o Gmail gravou nela que o DMARC desse domínio
#   passou (o primeiro Authentication-Results, o que o próprio Gmail põe): um From forjado não basta.
# - Um anexo só entra se é de uma mensagem do remetente do banco, lê como extrato no layout conhecido e a agência
#   e a conta dele casam com exatamente uma conta BANK de cleansed.accounts: o que a transform_extrato deixaria de
#   fora com um aviso a cada rodada nem chega à pasta. Os mesmos bytes já guardados, sob qualquer nome, não entram
#   de novo.
# - O nome do arquivo é feito aqui (o período e o começo do resumo dos bytes), nunca o nome do anexo: o do banco
#   traz o número da conta, e um nome vindo de um e-mail não é de confiança.
# - No log só contagens: nunca um nome de arquivo, uma conta, um valor ou o endereço da caixa.
import argparse
import email
import hashlib
import imaplib
import os
import ssl
import sys
import tempfile
from email.utils import parseaddr
from pathlib import Path

import polars as pl

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.conferencias.extrato import contas_do_extrato, ler_ofx, periodo

SERVIDOR = "imap.gmail.com"
REMETENTE = "nubank.com.br"   # o domínio de quem manda o extrato; um subdomínio dele também vale
BUSCA = f"from:{REMETENTE} filename:ofx newer_than:60d"   # a sintaxe da busca do Gmail
CONFERE = "mx.google.com;"    # como começa o Authentication-Results que o Gmail grava ao receber
LIMITE = 20 * 1024 * 1024     # bytes: o maior anexo que entra, o mesmo teto do envio pela tela

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # cleansed (as contas)
parser.add_argument("--target", required=True)   # extratos (a pasta)
args = parser.parse_args()

usuario, senha = os.getenv("EXTRATO_IMAP_USUARIO"), os.getenv("EXTRATO_IMAP_SENHA")
if not (usuario and senha):
    print("extrato do e-mail: sem EXTRATO_IMAP_USUARIO e EXTRATO_IMAP_SENHA no ambiente: nada a buscar")
    sys.exit(0)

anexos = []   # os bytes de cada anexo .ofx das mensagens do remetente
falhas = []   # o tipo do erro que impediu a leitura da caixa (nunca o texto dele: pode trazer o endereço)
achadas = de_outro = 0   # mensagens que a busca devolveu, e as que não são do banco com o DMARC conferido
certificado = ssl.create_default_context()   # confere o certificado e o nome do servidor
try:
    caixa = imaplib.IMAP4_SSL(SERVIDOR, ssl_context=certificado, timeout=60)
    try:
        caixa.login(usuario, senha)
        # "Todos os e-mails" (a pasta com a marca \All, de nome traduzido) alcança o que saiu da entrada.
        # Um nome de pasta que o servidor manda como literal chega como tupla, e não é a pasta procurada.
        # O nome é o fim da linha: entre aspas quando tem espaço, e vai ao select como veio.
        todas = [(linha[linha.rindex(b'"', 0, -1):] if linha.endswith(b'"') else linha.split()[-1]).decode()
                 for linha in caixa.list()[1] if isinstance(linha, bytes) and rb"\All" in linha.split(b")")[0]]
        caixa.select(todas[0] if todas else "INBOX", readonly=True)
        for numero in caixa.search(None, "X-GM-RAW", f'"{BUSCA}"')[1][0].split():
            # A resposta traz a mensagem numa tupla; uma mensagem apagada nesse meio tempo não traz nenhuma, e
            # um aviso de outra mensagem pode vir antes dela.
            partes = [parte for parte in caixa.fetch(numero, "(BODY.PEEK[])")[1] if isinstance(parte, tuple)]
            if not partes:
                continue
            achadas += 1
            mensagem = email.message_from_bytes(partes[0][1])
            dominio = parseaddr(mensagem.get("From", ""))[1].rpartition("@")[2].lower()
            conferida = mensagem.get("Authentication-Results", "").lower()
            if (dominio != REMETENTE and not dominio.endswith("." + REMETENTE)) or not (
                    conferida.startswith(CONFERE) and "dmarc=pass" in conferida):
                de_outro += 1
                continue
            anexos.extend(parte.get_payload(decode=True) or b"" for parte in mensagem.walk()
                          if (parte.get_filename() or "").lower().endswith(".ofx"))
    finally:
        caixa.logout()
except (imaplib.IMAP4.error, OSError) as erro:
    falhas.append(type(erro).__name__)

pasta = _connection_root(args.target)
contas = read_delta_table(args.source, "accounts") if anexos else None
guardados = ({hashlib.sha256(f.read_bytes()).hexdigest() for f in pasta.iterdir() if f.is_file()}
             if anexos and pasta.is_dir() else set())
novos = repetidos = recusados = 0
for dados in anexos:
    resumo = hashlib.sha256(dados).hexdigest()
    if resumo in guardados:
        repetidos += 1
        continue
    try:
        if len(dados) > LIMITE:
            raise ValueError("anexo grande demais")
        lido = ler_ofx(dados.decode("utf-8"))
        de, ate = periodo(lido)
    except ValueError:   # LayoutDesconhecido, bytes que não são UTF-8, uma data impossível
        recusados += 1
        continue
    if len(contas_do_extrato(lido, contas)) != 1:
        recusados += 1
        continue
    # Inteiro ou nada, como o envio pela tela: um temporário que a transform_extrato não lê, ligado ao nome.
    pasta.mkdir(parents=True, exist_ok=True)
    descritor, caminho = tempfile.mkstemp(dir=pasta, prefix=".subindo-", suffix=".parcial")
    try:
        with os.fdopen(descritor, "wb") as saida:
            saida.write(dados)
        os.link(caminho, pasta / f"email-{de}-{ate}-{resumo[:8]}.ofx")
    except FileExistsError:   # o nome é de um arquivo que já está lá: nunca por cima dele
        repetidos += 1
        continue
    finally:
        Path(caminho).unlink(missing_ok=True)
    guardados.add(resumo)
    novos += 1

validate(pl.DataFrame({"motivo": falhas}, schema={"motivo": pl.String}), "raw.extratos_email",
         EXTRATOS_EMAIL_RULES, "motivo")
print(f"extrato do e-mail: {achadas} mensagem(ns) na busca, {de_outro} ignorada(s) (não é do banco, ou o DMARC "
      f"não passou), {len(anexos)} anexo(s) OFX do remetente, {novos} guardado(s), {repetidos} já "
      f"guardado(s), {recusados} recusado(s) (não é um extrato no layout conhecido, ou a conta não casa com "
      "exatamente uma conta BANK)")
