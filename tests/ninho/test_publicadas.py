"""Every table the pipeline publishes is read by a route of the server in the synthetic run
(docs/architecture-v2/published-tables.md, "Check"; df-8x0m.23.45.3): a table of the list no route
reads is either a route still to write or a table to take off the list. And every column the
server's reading names is one the declaration publishes (df-ecs5f.3)."""
from ninho.financas import leitura
from ninho.financas.publicadas import PUBLICADAS
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA



def _lidas() -> list[tuple[str, str]]:
    """Each (table, column) leitura.py's constants name, found by their names so a new one is checked
    too: ``COLUNAS_<X>`` (a tuple, or a dict keyed by the published column) belongs to the table ``<X>``,
    ``COLUNAS`` to ``TABELA``, and a constant that is a (table, column) pair is one figure."""
    constantes = {nome: valor for nome, valor in vars(leitura).items() if nome.isupper()}
    pares = [valor for nome, valor in constantes.items() if not nome.startswith("COLUNAS")
             and isinstance(valor, tuple) and len(valor) == 2 and all(isinstance(v, str) for v in valor)]
    for nome, colunas in constantes.items():
        if nome == "COLUNAS" or nome.startswith("COLUNAS_"):
            tabela = constantes[nome.removeprefix("COLUNAS_") if nome != "COLUNAS" else "TABELA"]
            pares += [(tabela, coluna) for coluna in colunas]
    return pares


def test_cada_tabela_publicada_e_lida_por_uma_rota(cliente, banco, monkeypatch):
    lidas = set()
    ler = leitura._ler

    def espiao(workspace, tabela, consulta, camada="curated"):
        linhas = ler(workspace, tabela, consulta, camada)
        lidas.add(tabela)
        return linhas

    monkeypatch.setattr(leitura, "_ler", espiao)
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, ANA, True)
    mes = cliente.get("/api/financas/meses", auth=ANA).json()["meses"][0]
    edicoes = cliente.get("/api/financas/edicoes", auth=ANA)
    respostas = [
        cliente.get("/api/financas/transacoes", auth=ANA),
        cliente.get("/api/financas/resumo", params={"mes": mes}, auth=ANA),
        edicoes,
        cliente.post("/api/financas/regras", json={"padrao": "LOJA FALSA", "subcategoria": edicoes.json()[
            "categorias"][0]["subcategoria"]}, auth=ANA),
        cliente.get("/api/financas/conferencia", auth=ANA),
        cliente.get("/api/financas/investimentos", auth=ANA),
        cliente.get("/api/admin/contas", auth=ANA),
        cliente.get("/api/financas/bancos", auth=ANA),
    ]
    assert [r.status_code for r in respostas] == [200, 200, 200, 201, 200, 200, 200, 200], [r.text for r in respostas]
    assert sorted(set(PUBLICADAS) - lidas) == []
    assert lidas <= set(PUBLICADAS)


def test_cada_coluna_que_a_leitura_nomeia_esta_declarada_em_publicadas():
    lidas = _lidas()
    assert len(lidas) > len(leitura.COLUNAS)
    faltam = [f"{tabela}.{coluna}" for tabela, coluna in lidas if coluna not in PUBLICADAS.get(tabela, {})]
    assert faltam == [], (
        f"ninho/financas/leitura.py reads {faltam}, not declared in PUBLICADAS "
        "(ninho/financas/publicadas/__init__.py): rename it in leitura.py, or publish it in the "
        "declaration and the pipeline in the same change")
