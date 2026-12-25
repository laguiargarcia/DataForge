"""The check of a text that the lists, the wishes and the calendar share (df-0c2z0, ``ninho/servidor/campos.py``): its
rules once, and that the route of each module goes through it. Items and people are invented."""
import json

import pytest

from ninho.servidor import campos
from tests.ninho.conftest import ANA, Cliente

MEIO_CARACTERE = f"a{chr(0xD800)}b"   # a lone surrogate, which SQLite cannot store
LARGURA_ZERO = "\N{ZERO WIDTH SPACE}"
FAMILIA = "\N{MAN}\N{ZERO WIDTH JOINER}\N{WOMAN}\N{ZERO WIDTH JOINER}\N{GIRL}"


@pytest.mark.parametrize("valor", [
    "", "   ", LARGURA_ZERO, f" {LARGURA_ZERO} {LARGURA_ZERO} ", "\N{ZERO WIDTH JOINER}", "\N{SOFT HYPHEN}", "\N{WORD JOINER}",
    "\N{ZERO WIDTH NO-BREAK SPACE}", "\N{VARIATION SELECTOR-16}", "\N{HANGUL FILLER}", "\N{BRAILLE PATTERN BLANK}"], ids=ascii)
def test_um_texto_em_que_nada_aparece_e_vazio(valor):
    with pytest.raises(campos.Invalido, match="o título não pode ser vazio"):
        campos.texto(valor, 200, "o título")


@pytest.mark.parametrize("valor", [
    MEIO_CARACTERE, "a\nb", "a\tb", "a\x00b", "a\x85b", "a\N{LINE SEPARATOR}b", "a\N{PARAGRAPH SEPARATOR}b"], ids=ascii)
def test_um_texto_com_caractere_que_nao_se_guarda_e_recusado(valor):
    with pytest.raises(campos.Invalido, match="caractere de controle"):
        campos.texto(valor, 200, "o título")


@pytest.mark.parametrize("valor", [None, 1, ["pão"]])
def test_o_que_nao_e_texto_e_recusado(valor):
    with pytest.raises(campos.Invalido, match="tem de ser um texto"):
        campos.texto(valor, 200, "o título")


def test_o_limite_conta_sem_os_espacos_das_pontas():
    assert campos.texto(f" {'x' * 5} ", 5, "o título") == "x" * 5
    with pytest.raises(campos.Invalido, match="o título passa de 5 caracteres"):
        campos.texto("x" * 6, 5, "o título")


@pytest.mark.parametrize("valor", [
    "pão", FAMILIA, f"presente {FAMILIA}", "\N{SHOPPING TROLLEY}\N{VARIATION SELECTOR-16}", f"guarda{LARGURA_ZERO}chuva",
    "a\N{COMBINING TILDE}", "?", chr(0xE000), chr(0x1FAFF)], ids=ascii)   # the last two: private, and maybe not in Python's table yet
def test_um_texto_com_algo_que_aparece_fica_como_veio(valor):
    assert campos.texto(valor, 200, "o título") == valor


@pytest.mark.parametrize("titulo", [MEIO_CARACTERE, LARGURA_ZERO], ids=ascii)
@pytest.mark.parametrize(("rota", "campo", "resto"), [
    ("/api/lista/itens", "texto", {}), ("/api/desejos", "titulo", {}), ("/api/calendario/itens", "titulo", {"tipo": "afazer"}),
    ("/api/calendario/etiquetas", "nome", {"cor": "#99b2d9"})])
def test_as_rotas_recusam_com_422(banco, rota, campo, resto, titulo):
    servidor = Cliente()
    if rota == "/api/desejos":
        resto = {"lista_id": servidor.get("/api/desejos/listas", auth=ANA).json()["listas"][0]["id"]}
    corpo = json.dumps({campo: titulo} | resto)   # escaped: httpx's own json= cannot encode a surrogate
    r = servidor.post(rota, content=corpo, headers={"Content-Type": "application/json"}, auth=ANA)
    assert r.status_code == 422, r.text
    assert r.json()["detail"].startswith(("o item não pode", "o título não pode", "o nome não pode"))   # refused by the rule, not by the body's model
