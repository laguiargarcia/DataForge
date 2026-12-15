"""The finance routes answer per person (df-8x0m.23.6.8.8; docs/architecture-v2/people-and-visibility.md,
"Finances per person"): each person receives only the rows of her accounts, the admin asks for another
person's with ``?pessoa=<id>`` and for the rows nobody owns with ``?pessoa=sem-dono``, and an edit
touches only the person's own rows.

The lakes are the synthetic run (every row ana's, with a balance check of one invented account) plus
copies of her rows given to beto and to nobody, with other ids and other amounts, so a row that leaks
changes the answer."""
import json
import shutil

import polars as pl
import pytest

from ninho.financas import edicoes, leitura
from ninho.financas.rotas import SEM_DONO
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from scripts import finance_workspace
from tests.ninho.conftest import ANA, BETO, IDS, Cliente
from tests.ninho.test_conferencia import ATE, CONTA, _conferencia
from tests.ninho.test_extratos import A_LINHAS, _pdf_de, _texto, _trocar_job

ANA_ID, BETO_ID = IDS["ana"], IDS["beto"]
DO_BETO, SEM_DONO_SUFIXO = "-do-beto", "-sem-dono-falso"
TRANSACOES, RESUMO = "/api/financas/transacoes", "/api/financas/resumo"   # the two that take ?mes=
# The routes of /api/financas that read rows of the lake.
LEITURAS = ("/api/financas/meses", TRANSACOES, RESUMO, "/api/financas/conferencia", "/api/financas/investimentos",
            "/api/financas/edicoes", "/api/financas/revisoes", "/api/financas/revisoes/transacoes")
IDS_DE_LINHA = ("id", "transaction_id", "account_uuid", "holding_uuid")


def _de_outro(linhas: pl.DataFrame, dono: str | None, sufixo: str, fator: float) -> pl.DataFrame:
    """Ana's rows as another owner's: every id with <sufixo>, every amount times <fator>."""
    return linhas.with_columns(
        *[pl.col(c) + sufixo for c in IDS_DE_LINHA if c in linhas.columns],
        *[pl.col(c) * fator for c, tipo in linhas.schema.items() if tipo == pl.Float64],
        pessoa=pl.lit(dono, pl.String))


def _lago(origem, destino, com_ana: bool, outros: tuple[tuple[str | None, str, float], ...]):
    """A copy of the synthetic run at <destino>, ana's edits adopted, whose every table with ``pessoa``
    holds ana's rows (when <com_ana>) and her rows as each of <outros> (owner, id suffix, amount factor)."""
    shutil.copytree(origem.parents[1], destino)
    workspace = finance_workspace.in_home(destino)
    _conferencia(workspace)
    with edicoes.aberto(workspace, [ANA_ID]):   # ana adopts the seed before beto gets the module
        pass
    for tabela in (workspace / "data" / "curated").iterdir():
        linhas = pl.read_delta(str(tabela)) if (tabela / "_delta_log").is_dir() else None
        if linhas is None or "pessoa" not in linhas.columns:
            continue
        assert linhas["pessoa"].drop_nulls().unique().to_list() in ([], [ANA_ID]), tabela.name
        partes = ([linhas] if com_ana else []) + [_de_outro(linhas, *outro) for outro in outros]
        pl.concat(partes).write_delta(str(tabela), mode="overwrite")
    return workspace


@pytest.fixture(scope="module")
def lagos(workspace_demo, tmp_path_factory):
    """Three lakes: ana's alone, ana's with beto's and nobody's, and beto's with nobody's."""
    pasta = tmp_path_factory.mktemp("lagos")
    beto, ninguem = (BETO_ID, DO_BETO, 7.0), (None, SEM_DONO_SUFIXO, 11.0)
    return {"ana": _lago(workspace_demo, pasta / "ana", True, ()),
            "todos": _lago(workspace_demo, pasta / "todos", True, (beto, ninguem)),
            "sem_ana": _lago(workspace_demo, pasta / "sem_ana", False, (beto, ninguem))}


@pytest.fixture
def casa(banco):
    """beto gets the finance module; ana is not the admin unless a test says so."""
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas", "lista", "desejos"])
    return banco


def _admin(banco) -> None:
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)


@pytest.fixture
def cliente(casa):
    return Cliente()


def _mes(workspace) -> str:
    """The month of the one row of report_liquidity: every figure of the summary has a row in it."""
    anomes = pl.read_delta(str(workspace / "data" / "curated" / "report_liquidity"))["anomes_key"].max()
    return f"{anomes // 100}-{anomes % 100:02d}"


def _respostas(cliente, monkeypatch, workspace, auth, pessoa: str | None = None) -> dict[str, tuple[int, bytes]]:
    """Each reading route's status and body, asked by <auth> on <workspace> (with ``?pessoa=``)."""
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    mes = _mes(workspace)
    respostas = {}
    for rota in LEITURAS:
        params = ({"mes": mes} if rota in (TRANSACOES, RESUMO) else {}) | ({} if pessoa is None else {"pessoa": pessoa})
        r = cliente.get(rota, params=params, auth=auth)
        respostas[rota] = (r.status_code, r.content)
    return respostas


def _corpo(respostas, rota) -> dict:
    status, corpo = respostas[rota]
    assert status == 200, corpo
    return json.loads(corpo)


def test_cada_pessoa_recebe_o_mesmo_com_e_sem_as_linhas_dos_outros(cliente, lagos, monkeypatch):
    so_dela = _respostas(cliente, monkeypatch, lagos["ana"], ANA)
    assert all(status == 200 for status, _ in so_dela.values()), so_dela
    assert _respostas(cliente, monkeypatch, lagos["todos"], ANA) == so_dela

    do_beto = _respostas(cliente, monkeypatch, lagos["todos"], BETO)
    assert _respostas(cliente, monkeypatch, lagos["sem_ana"], BETO) == do_beto
    transacoes = _corpo(do_beto, TRANSACOES)["transacoes"]
    assert transacoes
    assert all(t["id"].endswith(DO_BETO) for t in transacoes)
    assert {i["account_uuid"] for i in _corpo(do_beto, "/api/financas/conferencia")["intervalos"]} == {CONTA + DO_BETO}
    holdings = _corpo(do_beto, "/api/financas/investimentos")["holdings"]
    assert holdings
    assert all(h["holding_uuid"].endswith(DO_BETO) for h in holdings)
    assert _corpo(do_beto, RESUMO)["saiu"] == pytest.approx(
        7 * _corpo(so_dela, RESUMO)["saiu"])
    for respostas in (so_dela, do_beto):   # nobody's rows reach no ordinary person
        assert not any(SEM_DONO_SUFIXO.encode() in corpo for _, corpo in respostas.values())


@pytest.mark.parametrize("pedida", [BETO_ID, SEM_DONO, "p-que-nao-existe"])
def test_pedir_as_de_outra_pessoa_sem_ser_admin_e_403(cliente, lagos, monkeypatch, pedida):
    respostas = _respostas(cliente, monkeypatch, lagos["todos"], ANA, pedida)
    assert {rota: status for rota, (status, _) in respostas.items()} == dict.fromkeys(LEITURAS, 403)


def test_pedir_as_proprias_pelo_parametro_e_o_mesmo_que_sem_ele(cliente, lagos, monkeypatch):
    assert (_respostas(cliente, monkeypatch, lagos["todos"], BETO, BETO_ID)
            == _respostas(cliente, monkeypatch, lagos["todos"], BETO))


def test_o_admin_recebe_as_da_pessoa_pedida(cliente, casa, lagos, monkeypatch):
    _admin(casa)
    assert (_respostas(cliente, monkeypatch, lagos["todos"], ANA, BETO_ID)
            == _respostas(cliente, monkeypatch, lagos["todos"], BETO))
    assert (_respostas(cliente, monkeypatch, lagos["todos"], ANA)
            == _respostas(cliente, monkeypatch, lagos["ana"], ANA))   # without the parameter, her own
    nao_existe = _respostas(cliente, monkeypatch, lagos["todos"], ANA, "p-que-nao-existe")
    assert {status for status, _ in nao_existe.values()} == {404}


def test_as_linhas_sem_dono_so_o_admin_recebe_pedindo_sem_dono(cliente, casa, lagos, monkeypatch):
    _admin(casa)
    sem_dono = _respostas(cliente, monkeypatch, lagos["todos"], ANA, SEM_DONO)
    edicoes_sem_dono = sem_dono.pop("/api/financas/edicoes")
    assert edicoes_sem_dono[0] == 422   # nobody's rows have no edits
    transacoes = _corpo(sem_dono, TRANSACOES)["transacoes"]
    assert transacoes
    assert all(t["id"].endswith(SEM_DONO_SUFIXO) for t in transacoes)
    assert _corpo(sem_dono, "/api/financas/conferencia")["explicacoes"] == []
    assert all(h["apelido"] is None for h in _corpo(sem_dono, "/api/financas/investimentos")["holdings"])
    sem_ana = _respostas(cliente, monkeypatch, lagos["sem_ana"], ANA, SEM_DONO)
    assert sem_ana == {**sem_dono, "/api/financas/edicoes": edicoes_sem_dono}


def test_com_um_dono_so_cada_rota_responde_o_mesmo_que_a_leitura_sem_filtro(cliente, lagos, monkeypatch):
    """Prod today: one person owns every account. Her answers equal those of the same reads without
    the filter on ``pessoa``, the answers of before df-8x0m.23.6.8.8."""
    filtradas = _respostas(cliente, monkeypatch, lagos["ana"], ANA)
    with monkeypatch.context() as sem_filtro:
        sem_filtro.setattr(leitura, "_de", lambda _dono: pl.lit(True))
        assert _respostas(cliente, monkeypatch, lagos["ana"], ANA) == filtradas
        # the same reads without the filter do take the others' rows: the filter is what was taken out
        assert _respostas(cliente, monkeypatch, lagos["todos"], ANA) != filtradas


@pytest.fixture
def todos(lagos, tmp_path, monkeypatch):
    """The test's own copy of the lake of everyone, for the writes."""
    shutil.copytree(lagos["todos"].parents[1], tmp_path / "home")
    workspace = finance_workspace.in_home(tmp_path / "home")
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    return workspace


def _uma_transacao(workspace, sufixo: str) -> str:
    ids = pl.read_delta(str(workspace / "data" / "curated" / leitura.TABELA))["id"]
    return ids.filter(ids.str.ends_with(sufixo)).first() if sufixo else ids.filter(
        ~ids.str.ends_with(DO_BETO) & ~ids.str.ends_with(SEM_DONO_SUFIXO)).first()


def _uma_categoria(cliente, auth) -> str:
    """A subcategory of the person's dictionary; beto's starts empty, so he gets one."""
    categorias = cliente.get("/api/financas/edicoes", auth=auth).json()["categorias"]
    if categorias:
        return categorias[0]["subcategoria"]
    assert cliente.post("/api/financas/categorias", json={"subcategoria": "Mercado", "categoria": "Compras",
                                                           "tipo": "Essencial"}, auth=auth).status_code == 201
    return "Mercado"


def test_corrigir_a_transacao_de_outra_pessoa_e_404_tambem_para_o_admin(cliente, casa, todos):
    _admin(casa)
    da_ana, do_beto, de_ninguem = (_uma_transacao(todos, s) for s in ("", DO_BETO, SEM_DONO_SUFIXO))
    sub_ana, sub_beto = _uma_categoria(cliente, ANA), _uma_categoria(cliente, BETO)
    versoes = [cliente.get("/api/financas/edicoes", auth=quem).json()["versao"] for quem in (ANA, BETO)]
    for transacao, sub, auth in ((do_beto, sub_ana, ANA), (de_ninguem, sub_ana, ANA), (da_ana, sub_beto, BETO)):
        r = cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": sub}, auth=auth)
        assert (r.status_code, r.json()["detail"]) == (404, "essa transação não existe")
    assert [cliente.get("/api/financas/edicoes", auth=quem).json()["versao"] for quem in (ANA, BETO)] == versoes
    for transacao, sub, auth in ((da_ana, sub_ana, ANA), (do_beto, sub_beto, BETO)):
        assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": sub},
                           auth=auth).status_code == 200


def test_explicar_o_intervalo_da_conta_de_outra_pessoa_e_recusado_como_um_que_nao_existe(cliente, todos):
    for conta, auth in ((CONTA + DO_BETO, ANA), (CONTA + SEM_DONO_SUFIXO, ANA), (CONTA, BETO)):
        r = cliente.put("/api/financas/explicacoes", json={"conta": conta, "ate": ATE, "motivo": "x"}, auth=auth)
        assert (r.status_code, r.json()["detail"]) == (422, "intervalo não encontrado na conferência")
    for conta, auth in ((CONTA, ANA), (CONTA + DO_BETO, BETO)):
        r = cliente.put("/api/financas/explicacoes", json={"conta": conta, "ate": ATE, "motivo": "x"}, auth=auth)
        assert r.status_code == 200, r.text


def test_apelidar_o_investimento_de_outra_pessoa_e_404(cliente, todos):
    dela = cliente.get("/api/financas/investimentos", auth=ANA).json()["holdings"][0]["holding_uuid"]
    for holding, auth in ((dela + DO_BETO, ANA), (dela + SEM_DONO_SUFIXO, ANA), (dela, BETO)):
        r = cliente.put("/api/financas/investimentos/apelido", json={"holding_uuid": holding, "apelido": "x"}, auth=auth)
        assert (r.status_code, r.json()["detail"]) == (404, "esse investimento não existe")
    assert cliente.put("/api/financas/investimentos/apelido", json={"holding_uuid": dela, "apelido": "x"},
                       auth=ANA).status_code == 200


def test_o_efeito_de_uma_regra_conta_so_as_transacoes_da_pessoa(cliente, lagos, todos, tmp_path, monkeypatch):
    sub = _uma_categoria(cliente, ANA)
    regra = {"padrao": "LIVRARIA CULTURA", "subcategoria": sub}
    com_os_outros = cliente.post("/api/financas/regras", json=regra, auth=ANA)
    shutil.copytree(lagos["ana"].parents[1], tmp_path / "so-da-ana")
    monkeypatch.setenv("NINHO_WORKSPACE", str(finance_workspace.in_home(tmp_path / "so-da-ana")))
    so_dela = cliente.post("/api/financas/regras", json=regra, auth=ANA)
    assert (com_os_outros.status_code, com_os_outros.content) == (201, so_dela.content)
    assert so_dela.json()["efeito"]["casa"] > 0


def test_o_aviso_de_pendente_compara_a_versao_de_cada_um_com_a_linha_dele_de_edicao_aplicada(cliente, todos):
    tabela = todos / "data" / "curated" / leitura.APLICADA
    pl.read_delta(str(tabela)).with_columns(
        versao=pl.when(pl.col("pessoa") == BETO_ID).then(3).otherwise(pl.col("versao"))).write_delta(
        str(tabela), mode="overwrite")
    ana, beto = (cliente.get("/api/financas/edicoes", auth=quem).json() for quem in (ANA, BETO))
    assert (ana["versao_aplicada"], ana["pendente"]) == (1, False)   # a adoção da semente: 0 mais 1
    assert (beto["versao_aplicada"], beto["pendente"]) == (3, True)


def test_os_avisos_do_pipeline_sao_da_casa_e_iguais_para_as_duas(cliente, lagos, monkeypatch):
    """Not per person: the notices are about the pipeline's run, not about anyone's rows."""
    monkeypatch.setenv("NINHO_WORKSPACE", str(lagos["todos"]))
    ana, beto = (cliente.get("/api/financas/avisos", auth=quem) for quem in (ANA, BETO))
    assert (ana.status_code, ana.content) == (200, beto.content)


# Every route that acts on the person's own data, with a body that would be accepted.
ESCRITAS = (
    ("PUT", "/api/financas/correcoes", {"transacao_id": "t-falsa", "subcategoria": "x"}),
    ("DELETE", "/api/financas/correcoes", {"transacao_id": "t-falsa"}),
    ("POST", "/api/financas/categorias", {"subcategoria": "Pets", "categoria": "Casa", "tipo": "Essencial"}),
    ("PUT", "/api/financas/categorias/Pets", {"subcategoria": "Pets", "categoria": "Casa", "tipo": "Essencial"}),
    ("DELETE", "/api/financas/categorias/Pets", None),
    ("POST", "/api/financas/regras", {"padrao": "LOJA FALSA", "subcategoria": "x"}),
    ("PUT", "/api/financas/regras/LOJA FALSA", {"padrao": "LOJA FALSA", "subcategoria": "x"}),
    ("DELETE", "/api/financas/regras/LOJA FALSA", None),
    ("PUT", "/api/financas/explicacoes", {"conta": CONTA, "ate": ATE, "motivo": "x"}),
    ("DELETE", "/api/financas/explicacoes", {"conta": CONTA, "ate": ATE}),
    ("PUT", "/api/financas/investimentos/apelido", {"holding_uuid": "h-falso", "apelido": "x"}),
    ("DELETE", "/api/financas/investimentos/apelido", {"holding_uuid": "h-falso"}),
    ("PUT", "/api/financas/decisoes", {"transacao_id": "t-falsa", "motivo": "uma_coleta_so", "decisao": "e_real"}),
    ("DELETE", "/api/financas/decisoes", {"transacao_id": "t-falsa", "motivo": "uma_coleta_so"}),
    ("POST", "/api/financas/extratos", None),
    ("GET", "/api/financas/extratos", None),
)


@pytest.mark.parametrize("escrita", ESCRITAS, ids=[f"{m} {r}" for m, r, _ in ESCRITAS])
@pytest.mark.usefixtures("todos")
def test_escrita_com_pessoa_de_outra_e_403_tambem_para_o_admin_e_nao_grava(cliente, casa, escrita):
    """A write is always of the person logged in: ``?pessoa=`` of anyone else is refused, never written
    to her own edits in silence (df-8x0m.23.6.8.8)."""
    metodo, rota, corpo = escrita
    _admin(casa)
    antes = [cliente.get("/api/financas/edicoes", auth=quem).content for quem in (ANA, BETO)]
    for pedida in (BETO_ID, SEM_DONO):
        r = cliente.request(metodo, rota, params={"pessoa": pedida}, json=corpo, auth=ANA)
        assert (r.status_code, r.json()["detail"]) == (403, "esta rota é só de quem entrou: sem ?pessoa= de outra pessoa")
    assert [cliente.get("/api/financas/edicoes", auth=quem).content for quem in (ANA, BETO)] == antes


def test_escrita_com_o_proprio_id_e_a_mesma_sem_ele(cliente, todos):
    corpo = {"subcategoria": "Pets", "categoria": "Casa", "tipo": "Essencial"}
    r = cliente.post("/api/financas/categorias", params={"pessoa": ANA_ID}, json=corpo, auth=ANA)
    assert r.status_code == 201, r.text
    assert "Pets" in [c["subcategoria"] for c in cliente.get("/api/financas/edicoes", auth=ANA).json()["categorias"]]


def test_desfazer_a_correcao_e_o_apelido_de_outra_pessoa_e_404_e_os_dela_ficam(cliente, todos):
    transacao, sub = _uma_transacao(todos, ""), _uma_categoria(cliente, ANA)
    holding = cliente.get("/api/financas/investimentos", auth=ANA).json()["holdings"][0]["holding_uuid"]
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": sub}, auth=ANA).status_code == 200
    assert cliente.put("/api/financas/investimentos/apelido", json={"holding_uuid": holding, "apelido": "x"},
                       auth=ANA).status_code == 200
    dela = cliente.get("/api/financas/edicoes", auth=ANA).content
    beto = cliente.get("/api/financas/edicoes", auth=BETO).json()["versao"]

    assert cliente.request("DELETE", "/api/financas/correcoes", json={"transacao_id": transacao}, auth=BETO).status_code == 404
    assert cliente.request("DELETE", "/api/financas/investimentos/apelido", json={"holding_uuid": holding},
                           auth=BETO).status_code == 404
    assert cliente.get("/api/financas/edicoes", auth=ANA).content == dela
    assert cliente.get("/api/financas/edicoes", auth=BETO).json()["versao"] == beto
    apelidos = {h["holding_uuid"]: h["apelido"] for h in cliente.get("/api/financas/investimentos", auth=ANA).json()["holdings"]}
    assert apelidos[holding] == "x"


def test_no_lago_do_finance_demo_so_o_dono_da_conta_envia_o_extrato_dela(cliente, casa, workspace, monkeypatch):
    """No dim_account made by hand: the lake finance_demo writes, whose BANK account is ana's. The owner is
    found by the account's id in cleansed.accounts (dim_account's pluggy_account_id, not its account_uuid)."""
    _trocar_job(workspace)
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    with banco_do_app.aberto(casa) as conn:
        pessoas.definir_admin(conn, "beto", True)
    banco = pl.read_delta(str(workspace / "data" / "cleansed" / "accounts")).filter(pl.col("type") == "BANK").row(0, named=True)
    _, agencia, conta = banco["transfer_number"].split("/")
    da_conta = _pdf_de(_texto(A_LINHAS, agencia=agencia, conta=conta))

    def enviar(nome, corpo, auth):
        r = cliente.post("/api/financas/extratos", params={"nome": nome}, content=corpo,
                         headers={"Content-Type": "application/pdf"}, auth=auth)
        return r.status_code, r.json()

    nenhuma = enviar("x.pdf", _pdf_de(_texto(A_LINHAS, conta="7654321-0")), BETO)
    assert nenhuma[0] == 422
    assert enviar("do-beto.pdf", da_conta, BETO) == nenhuma   # the admin, not the owner
    assert enviar("da-ana.pdf", da_conta, ANA)[0] == 201
