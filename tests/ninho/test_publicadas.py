"""Every table the pipeline publishes is read by a route of the server in the synthetic run
(docs/architecture-v2/published-tables.md, "Check"; df-8x0m.23.45.3): a table of the list no route
reads is either a route still to write or a table to take off the list."""
import ast

from ninho.financas import leitura
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, WORKSPACE

LISTA = WORKSPACE / "scripts" / "report" / "publicadas.py"


def _publicadas() -> set[str]:
    """The keys of PUBLICADAS, read as the quality gate reads them: no workspace code is imported."""
    arvore = ast.parse(LISTA.read_text(encoding="utf-8"))
    return next({chave.value for chave in no.value.keys} for no in arvore.body
                if isinstance(no, ast.Assign) and any(getattr(alvo, "id", None) == "PUBLICADAS" for alvo in no.targets))


def test_cada_tabela_publicada_e_lida_por_uma_rota(cliente, banco, monkeypatch):
    lidas = set()
    ler = leitura._ler

    def espiao(workspace, tabela, consulta, camada="curated"):
        linhas = ler(workspace, tabela, consulta, camada)
        lidas.add(tabela)
        return linhas

    monkeypatch.setattr(leitura, "_ler", espiao)
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, ANA[0], True)
    mes = cliente.get("/api/financas/meses", auth=ANA).json()["meses"][0]
    edicoes = cliente.get("/api/financas/edicoes", auth=ANA)
    respostas = [
        cliente.get("/api/financas/transacoes", params={"mes": mes}, auth=ANA),
        cliente.get("/api/financas/resumo", params={"mes": mes}, auth=ANA),
        edicoes,
        cliente.post("/api/financas/regras", json={"padrao": "LOJA FALSA", "subcategoria": edicoes.json()[
            "categorias"][0]["subcategoria"]}, auth=ANA),
        cliente.get("/api/financas/conferencia", auth=ANA),
        cliente.get("/api/financas/investimentos", auth=ANA),
        cliente.get("/api/admin/contas", auth=ANA),
    ]
    assert [r.status_code for r in respostas] == [200, 200, 200, 201, 200, 200, 200], [r.text for r in respostas]
    assert sorted(_publicadas() - lidas) == []
    assert lidas <= _publicadas()
