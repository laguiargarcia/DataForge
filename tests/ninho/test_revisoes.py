"""The mark "revisado" (df-8ghce.1): PUT and DELETE /api/financas/revisoes write the logged person's own
marks in the app database, not an edit: the edits version does not move."""
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from ninho import banco as banco_de_edicoes
from ninho.__main__ import main
from ninho.financas import edicoes, leitura, revisoes
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import AUTH, BETO, IDS, rodar_job
from tests.ninho.test_edicoes import _dar_financas_ao_beto, _versao

ROTA = "/api/financas/revisoes"


def _ids(workspace, dono: str, quantos: int) -> list[str]:
    return list(leitura.fatos(workspace, dono)["id"][:quantos])


def _marcados(workspace, pessoa: str) -> set[str]:
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        return revisoes.revisados(conn, pessoa)


def _linhas(workspace) -> list[tuple]:
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        return conn.execute("SELECT pessoa, transacao_id, origem FROM financas_revisoes ORDER BY transacao_id").fetchall()


def _apagar(cliente, corpo, auth=AUTH, **params):
    return cliente.request("DELETE", ROTA, json=corpo, auth=auth, params=params)


def test_sem_sessao_e_sem_o_modulo_as_rotas_recusam(cliente):
    corpo = {"transacao_ids": ["x"]}
    assert cliente.put(ROTA, json=corpo).status_code == 401
    assert cliente.put(ROTA, json=corpo, auth=BETO).status_code == 403
    assert _apagar(cliente, corpo, BETO).status_code == 403


def test_marcar_um_grava_com_origem_pessoa_e_nao_mexe_na_versao_das_edicoes(cliente, workspace):
    (um,) = _ids(workspace, IDS["ana"], 1)
    antes = _versao(cliente, AUTH)

    r = cliente.put(ROTA, json={"transacao_ids": [um]}, auth=AUTH)

    assert r.status_code == 204, r.text
    assert um not in str(r.request.url)   # the access log keeps the path: the id goes in the body
    assert _linhas(workspace) == [(IDS["ana"], um, "pessoa")]
    assert _versao(cliente, AUTH) == antes


def test_marcar_varios_e_marcar_de_novo_nao_duplica(cliente, workspace):
    tres = _ids(workspace, IDS["ana"], 3)

    assert cliente.put(ROTA, json={"transacao_ids": tres}, auth=AUTH).status_code == 204
    assert cliente.put(ROTA, json={"transacao_ids": [*tres[:2], tres[0]]}, auth=AUTH).status_code == 204

    assert _marcados(workspace, IDS["ana"]) == set(tres)
    assert len(_linhas(workspace)) == 3


def test_desmarcar_tira_so_os_pedidos_e_desmarcar_de_novo_passa(cliente, workspace):
    a, b = _ids(workspace, IDS["ana"], 2)
    cliente.put(ROTA, json={"transacao_ids": [a, b]}, auth=AUTH)

    assert _apagar(cliente, {"transacao_ids": [a]}).status_code == 204
    assert _apagar(cliente, {"transacao_ids": [a]}).status_code == 204

    assert _marcados(workspace, IDS["ana"]) == {b}


def test_desmarcar_sem_nenhuma_marca_nao_cria_a_tabela(cliente, workspace):
    (um,) = _ids(workspace, IDS["ana"], 1)

    assert _apagar(cliente, {"transacao_ids": [um]}).status_code == 204

    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        assert revisoes.revisados(conn, IDS["ana"]) == set()
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'financas_revisoes'").fetchone() is None


@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
def test_lancamento_que_nao_e_dela_ou_nao_foi_publicado_e_404_e_nada_muda(cliente, workspace, metodo):
    (dela,) = _ids(workspace, IDS["ana"], 1)
    for alheio in ("nao-existe", *_ids(workspace, IDS["beto"], 1)):
        r = cliente.request(metodo, ROTA, json={"transacao_ids": [dela, alheio]}, auth=AUTH)
        assert r.status_code == 404, (metodo, alheio)
    assert _marcados(workspace, IDS["ana"]) == set()


def test_o_404_de_desmarcar_nao_tira_marca_nenhuma(cliente, workspace):
    (dela,) = _ids(workspace, IDS["ana"], 1)
    cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH)

    assert _apagar(cliente, {"transacao_ids": [dela, "nao-existe"]}).status_code == 404

    assert _marcados(workspace, IDS["ana"]) == {dela}


def test_pessoa_de_outro_e_403_inclusive_para_o_admin(cliente, workspace):
    _dar_financas_ao_beto()
    (dela,) = _ids(workspace, IDS["ana"], 1)

    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH, params={"pessoa": IDS["beto"]}).status_code == 403
    assert _apagar(cliente, {"transacao_ids": [dela]}, AUTH, pessoa=IDS["beto"]).status_code == 403
    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=BETO, params={"pessoa": IDS["ana"]}).status_code == 403
    assert _marcados(workspace, IDS["ana"]) == set()


def test_cada_pessoa_marca_so_as_suas_linhas(cliente, workspace):
    (dela,) = _ids(workspace, IDS["ana"], 1)
    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH).status_code == 204
    _dar_financas_ao_beto()

    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=BETO).status_code == 404
    assert _marcados(workspace, IDS["beto"]) == set()


@pytest.mark.parametrize("corpo", [{}, {"transacao_ids": []}, {"transacao_ids": [1]}, {"transacao_ids": "x"}])
@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
def test_corpo_fora_da_forma_e_422_fixo_que_nao_devolve_o_corpo(cliente, metodo, corpo):
    r = cliente.request(metodo, ROTA, json=corpo, auth=AUTH)

    assert r.status_code == 422
    assert r.json() == {"detail": "lançamentos fora da forma esperada"}


def test_varios_ids_leem_o_lago_uma_vez_so(cliente, workspace, monkeypatch):
    tres = _ids(workspace, IDS["ana"], 3)
    leituras = []
    original = leitura._ler
    monkeypatch.setattr(leitura, "_ler", lambda *args: leituras.append(args[1]) or original(*args))

    assert cliente.put(ROTA, json={"transacao_ids": tres}, auth=AUTH).status_code == 204

    assert leituras == [leitura.TABELA]


def test_a_leitura_de_quem_nao_tem_a_tabela_e_vazia_e_nao_a_cria(tmp_path):
    with closing(sqlite3.connect(tmp_path / "x.db")) as conn:
        assert revisoes.revisados(conn, "p") == set()
        assert conn.execute("SELECT count(*) FROM sqlite_master").fetchone() == (0,)


def test_origem_desconhecida_e_recusada(tmp_path):
    with closing(sqlite3.connect(tmp_path / "x.db")) as conn, pytest.raises(ValueError, match="origem"):
        revisoes.marcar(conn, "p", ["a"], "outra")


def _contar(cliente, auth=AUTH, **params):
    return cliente.get(ROTA, auth=auth, params=params)


def _todos(workspace, dono: str) -> list[str]:
    return list(leitura.fatos(workspace, dono)["id"])


def _marcas(cliente, mes, auth=AUTH, **params):
    r = cliente.get("/api/financas/transacoes", auth=auth, params={"mes": mes, **params})
    assert r.status_code == 200, r.text
    return {t["id"]: t["revisado"] for t in r.json()["transacoes"]}


def test_sem_marca_nenhuma_a_contagem_e_a_de_todos_os_lancamentos_dela_em_todos_os_meses(cliente, workspace):
    r = _contar(cliente)

    assert r.status_code == 200, r.text
    assert r.json() == {"para_revisar": len(set(_todos(workspace, IDS["ana"])))}
    assert r.json()["para_revisar"] > 0


def test_a_leitura_nao_cria_o_arquivo_nem_a_tabela(cliente, workspace):
    arquivo = banco_de_edicoes.caminho(workspace)
    arquivo.unlink(missing_ok=True)

    assert _contar(cliente).status_code == 200
    mes = cliente.get("/api/financas/meses", auth=AUTH).json()["meses"][0]
    assert not any(_marcas(cliente, mes).values())

    assert not arquivo.exists()


def test_marcar_tira_da_contagem_e_acende_o_revisado_do_lancamento(cliente, workspace):
    antes = _contar(cliente).json()["para_revisar"]
    um = _todos(workspace, IDS["ana"])[0]
    mes = cliente.get("/api/financas/meses", auth=AUTH).json()["meses"]
    assert all(not v for m in mes for v in _marcas(cliente, m).values())

    cliente.put(ROTA, json={"transacao_ids": [um]}, auth=AUTH)

    assert _contar(cliente).json()["para_revisar"] == antes - 1
    assert [i for m in mes for i, v in _marcas(cliente, m).items() if v] == [um]
    cliente.request("DELETE", ROTA, json={"transacao_ids": [um]}, auth=AUTH)
    assert _contar(cliente).json()["para_revisar"] == antes


def test_marca_de_id_que_nao_esta_mais_publicado_nao_conta_e_nao_e_apagada(cliente, workspace):
    antes = _contar(cliente).json()["para_revisar"]
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        revisoes.marcar(conn, IDS["ana"], ["id-que-saiu"], "pessoa")

    assert _contar(cliente).json()["para_revisar"] == antes
    assert _marcados(workspace, IDS["ana"]) == {"id-que-saiu"}


def test_rodar_o_finance_demo_de_novo_mantem_as_marcas_e_a_contagem(cliente, workspace):
    tres = _todos(workspace, IDS["ana"])[:3]
    cliente.put(ROTA, json={"transacao_ids": tres}, auth=AUTH)
    antes = _contar(cliente).json()

    rodar_job(workspace.parents[1], "finance_demo")

    assert _marcados(workspace, IDS["ana"]) == set(tres)
    assert _contar(cliente).json() == antes


def _admin(quem: str) -> None:
    with banco_do_app.aberto(os.environ["NINHO_BANCO"]) as conn:
        pessoas.definir_admin(conn, quem, True)


def test_o_admin_com_pessoa_le_a_contagem_e_as_marcas_dela(cliente, workspace):
    (dela,) = _ids(workspace, IDS["ana"], 1)
    antes = _contar(cliente).json()["para_revisar"]
    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH).status_code == 204
    esperado = antes - 1
    _dar_financas_ao_beto()   # after the mark: with two people with finances the edits file is not migrated
    _admin("beto")

    assert _contar(cliente, BETO, pessoa=IDS["ana"]).json() == {"para_revisar": esperado}
    assert _contar(cliente, BETO).json() == {"para_revisar": 0}   # his own: he owns no account
    meses = cliente.get("/api/financas/meses", auth=BETO, params={"pessoa": IDS["ana"]}).json()["meses"]
    assert [i for m in meses for i, v in _marcas(cliente, m, BETO, pessoa=IDS["ana"]).items() if v] == [dela]


def test_sem_dono_conta_zero_e_nenhuma_marca(cliente, workspace):
    _admin("ana")
    (dela,) = _ids(workspace, IDS["ana"], 1)
    cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH)

    assert _contar(cliente, pessoa="sem-dono").json() == {"para_revisar": 0}
    meses = cliente.get("/api/financas/meses", auth=AUTH, params={"pessoa": "sem-dono"}).json()["meses"]
    assert not any(v for m in meses for v in _marcas(cliente, m, pessoa="sem-dono").values())


def test_quem_nao_e_admin_pedindo_a_de_outra_pessoa_e_403_e_sem_sessao_e_401(cliente):
    _dar_financas_ao_beto()

    assert _contar(cliente, BETO, pessoa=IDS["ana"]).status_code == 403
    assert cliente.get(ROTA).status_code == 401


def test_sem_a_tabela_publicada_a_contagem_e_503(cliente, workspace, monkeypatch):
    def ausente(*_):
        raise leitura.TabelaAusente

    monkeypatch.setattr(leitura, "_ler", ausente)

    assert _contar(cliente).status_code == 503


# --- the queue over all months (df-8ghce.7) ------------------------------------------------------------

FILA = ROTA + "/transacoes"


def _fila(cliente, auth=AUTH, **params):
    return cliente.get(FILA, auth=auth, params=params)


def test_a_fila_sao_os_nao_marcados_de_todos_os_meses_do_mais_novo_ao_mais_antigo(cliente, workspace):
    meses = cliente.get("/api/financas/meses", auth=AUTH).json()["meses"]
    do_mes = [t for m in meses for t in cliente.get("/api/financas/transacoes", auth=AUTH, params={"mes": m}).json()["transacoes"]]
    assert len(meses) > 1

    r = _fila(cliente)

    assert r.status_code == 200, r.text
    assert r.json() == {"transacoes": do_mes}   # every month, in the months' order, each item as /transacoes gives it
    assert len(do_mes) == _contar(cliente).json()["para_revisar"]


def test_marcar_tira_da_fila_e_desmarcar_devolve(cliente, workspace):
    antes = _fila(cliente).json()["transacoes"]
    um = antes[1]["id"]

    cliente.put(ROTA, json={"transacao_ids": [um]}, auth=AUTH)

    assert _fila(cliente).json()["transacoes"] == [t for t in antes if t["id"] != um]
    cliente.request("DELETE", ROTA, json={"transacao_ids": [um]}, auth=AUTH)
    assert _fila(cliente).json()["transacoes"] == antes


def test_o_admin_le_a_fila_dela_a_de_sem_dono_e_vazia_e_outro_e_403(cliente, workspace):
    (dela,) = _ids(workspace, IDS["ana"], 1)
    cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH)
    esperada = _fila(cliente).json()
    _dar_financas_ao_beto()

    assert _fila(cliente, BETO, pessoa=IDS["ana"]).status_code == 403
    assert cliente.get(FILA).status_code == 401
    _admin("beto")
    assert _fila(cliente, BETO, pessoa=IDS["ana"]).json() == esperada
    assert dela not in {t["id"] for t in esperada["transacoes"]}
    assert _fila(cliente, BETO).json() == {"transacoes": []}   # his own: he owns no account
    assert _fila(cliente, BETO, pessoa="sem-dono").json() == {"transacoes": []}


def test_sem_a_tabela_publicada_a_fila_e_503(cliente, workspace, monkeypatch):
    def ausente(*_):
        raise leitura.TabelaAusente

    monkeypatch.setattr(leitura, "_ler", ausente)

    assert _fila(cliente).status_code == 503


# --- the triage command (df-8ghce.4) -----------------------------------------------------------------

def _triar(workspace, banco, relatorio, nome="ana"):
    return main(["financas", "triagem", nome, "--banco", str(banco), "--workspace", str(workspace),
                 "--relatorio", str(relatorio)])


def _com_subcategoria(monkeypatch, workspace, **por_id):
    """Publish the rows as they are, but with the subcategory the test gives some ids."""
    real = leitura.para_triagem(workspace, IDS["ana"])
    monkeypatch.setattr(leitura, "para_triagem", lambda *_: [
        {**linha, "subcategoria": por_id.get(linha["id"], linha["subcategoria"])} for linha in real])


def _suspeitos(monkeypatch, *ids):
    monkeypatch.setattr(leitura, "lancamentos_suspeitos", lambda *_: [{"transaction_id": i} for i in ids])


def _origens(workspace) -> dict[str, str]:
    return {i: origem for _, i, origem in _linhas(workspace)}


def test_triagem_marca_com_origem_triagem_o_que_passa_e_imprime_so_contagens(workspace, banco, tmp_path, capsys, monkeypatch):
    todos = _todos(workspace, IDS["ana"])
    _suspeitos(monkeypatch, todos[0])
    relatorio = tmp_path / "relatorio.txt"

    assert _triar(workspace, banco, relatorio) == 0

    saida = capsys.readouterr().out
    assert saida == (f"marcadas agora: {len(todos) - 1}; já marcadas: 0; ficaram na fila: 1 "
                     "(sem categoria: 0, fora do dicionário: 0, suspeito: 1); relatório escrito\n")
    assert not any(i in saida for i in todos)
    marcas = _origens(workspace)
    assert todos[0] not in marcas
    assert set(marcas) == set(todos[1:])
    assert set(marcas.values()) == {"triagem"}


@pytest.mark.parametrize("caso", [("sem categoria", "(sem categoria)"), ("fora do dicionário", "Categoria do banco")])
def test_triagem_deixa_sem_marca_o_lancamento_de_cada_criterio_de_subcategoria(caso, workspace, banco, tmp_path, monkeypatch):
    criterio, sub = caso
    um, *resto = _todos(workspace, IDS["ana"])
    _com_subcategoria(monkeypatch, workspace, **{um: sub})
    _suspeitos(monkeypatch)

    assert _triar(workspace, banco, tmp_path / "r.txt") == 0

    assert um not in _origens(workspace)
    assert set(_origens(workspace)) == set(resto)
    texto = (tmp_path / "r.txt").read_text(encoding="utf-8")
    (linha,) = [x for x in texto.splitlines() if x.startswith(f"{um}\t")]
    assert linha.split("\t")[-1] == criterio
    por_criterio = {x.split(": ")[0].strip(): x.split(": ")[1] for x in texto.splitlines()[3:6]}
    assert por_criterio == {c: "1" if c == criterio else "0" for c in revisoes.CRITERIOS}


def test_triagem_deixa_sem_marca_o_suspeito(workspace, banco, tmp_path, monkeypatch):
    um, *resto = _todos(workspace, IDS["ana"])
    _suspeitos(monkeypatch, um)

    assert _triar(workspace, banco, tmp_path / "r.txt") == 0

    assert set(_origens(workspace)) == set(resto)
    assert f"{um}\t" in (tmp_path / "r.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("neutra", ["Investimentos", "Aplicação automática", "Transferência", "Pagamento cartão"])
def test_triagem_nao_conta_como_fora_do_dicionario_a_neutra(neutra, workspace, banco, tmp_path, monkeypatch):
    (um, *_) = _todos(workspace, IDS["ana"])
    _com_subcategoria(monkeypatch, workspace, **{um: neutra})
    _suspeitos(monkeypatch)
    monkeypatch.setattr(edicoes, "ler", lambda *_: {"categorias": []})   # an empty dictionary: only a neutral one passes

    assert _triar(workspace, banco, tmp_path / "r.txt") == 0

    assert um in _origens(workspace)


def test_triagem_nao_toca_marca_de_pessoa_e_rodar_de_novo_nao_muda_nada(workspace, banco, tmp_path, capsys, monkeypatch):
    um, dois, *_ = _todos(workspace, IDS["ana"])
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        revisoes.marcar(conn, IDS["ana"], [um], "pessoa")
    _suspeitos(monkeypatch, dois)
    assert _triar(workspace, banco, tmp_path / "r.txt") == 0
    primeira = _linhas(workspace)
    capsys.readouterr()

    assert _triar(workspace, banco, tmp_path / "r.txt") == 0

    assert _origens(workspace)[um] == "pessoa"
    assert _linhas(workspace) == primeira
    assert capsys.readouterr().out.startswith("marcadas agora: 0; já marcadas: ")


def test_triagem_rodada_de_novo_marca_o_que_passou_a_passar_e_nunca_desmarca(workspace, banco, tmp_path, monkeypatch):
    um, dois, *_ = _todos(workspace, IDS["ana"])
    _suspeitos(monkeypatch, um)
    assert _triar(workspace, banco, tmp_path / "r.txt") == 0
    _suspeitos(monkeypatch, dois)

    assert _triar(workspace, banco, tmp_path / "r.txt") == 0

    assert um in _origens(workspace)
    assert dois in _origens(workspace)   # marked in the first run, and kept although it is a suspect now


def test_triagem_escreve_o_relatorio_e_nao_mexe_na_versao_das_edicoes(cliente, workspace, banco, tmp_path, monkeypatch):
    um, *_ = _todos(workspace, IDS["ana"])
    _suspeitos(monkeypatch, um)
    antes = _versao(cliente, AUTH)
    relatorio = tmp_path / "relatorio.txt"

    assert _triar(workspace, banco, relatorio) == 0

    texto = relatorio.read_text(encoding="utf-8")
    assert texto.startswith(f"marcadas agora: {len(_todos(workspace, IDS['ana'])) - 1}\n")
    assert "suspeito: 1" in texto
    assert um in texto
    assert _versao(cliente, AUTH) == antes


def test_triagem_recusa_relatorio_dentro_de_um_repositorio_e_nada_muda(workspace, banco, capsys):
    dentro = Path(__file__).resolve().parent / "relatorio-que-nao-deve-existir.txt"

    assert _triar(workspace, banco, dentro) == 1

    assert "repositório" in capsys.readouterr().err
    assert not dentro.exists()
    assert _marcados(workspace, IDS["ana"]) == set()


def test_triagem_recusa_pessoa_e_pasta_que_nao_existem(workspace, banco, tmp_path, capsys):
    assert _triar(workspace, banco, tmp_path / "r.txt", nome="ninguem") == 1
    assert "ninguém com o nome ninguem" in capsys.readouterr().err
    assert _triar(workspace, banco, tmp_path / "nao-existe" / "r.txt") == 1
    assert "relatório" in capsys.readouterr().err


def test_triagem_sem_lancamentos_suspeitos_publicados_recusa_e_nao_marca(workspace, banco, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(leitura, "lancamentos_suspeitos", lambda *_: None)

    assert _triar(workspace, banco, tmp_path / "r.txt") == 1

    assert "lancamentos_suspeitos" in capsys.readouterr().err
    assert _marcados(workspace, IDS["ana"]) == set()


def test_triagem_sem_o_lago_recusa_antes_de_criar_o_banco_das_edicoes(workspace, banco, tmp_path, capsys):
    shutil.rmtree(workspace / "data" / "curated")
    arquivo = banco_de_edicoes.caminho(workspace)
    arquivo.unlink(missing_ok=True)

    assert _triar(workspace, banco, tmp_path / "r.txt") == 1

    assert "nada mudou" in capsys.readouterr().err
    assert not arquivo.exists()


@pytest.mark.parametrize("relatorio", ["", "PASTA"])
def test_triagem_recusa_relatorio_vazio_ou_que_e_pasta_antes_de_marcar(relatorio, workspace, banco, tmp_path, capsys):
    caminho = tmp_path if relatorio else ""

    assert _triar(workspace, banco, caminho) == 1

    assert "nada mudou" in capsys.readouterr().err
    assert _marcados(workspace, IDS["ana"]) == set()


def test_triagem_sobrescreve_o_relatorio_que_ja_existe(workspace, banco, tmp_path):
    relatorio = tmp_path / "r.txt"
    relatorio.write_text("velho", encoding="utf-8")

    assert _triar(workspace, banco, relatorio) == 0

    assert relatorio.read_text(encoding="utf-8").startswith("marcadas agora: ")
