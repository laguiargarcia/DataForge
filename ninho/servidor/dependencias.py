"""What the server gives every module's routes (docs/architecture-v2/server-modules.md and
people-and-visibility.md): the person logged in, the check that the person has a module, and a
connection to the app database.

- Who is using ninho is a session (``ninho.servidor.sessoes``): the cookie ``ninho_sessao`` carries a token whose
  SHA-256 is a row of the table ``sessoes`` of ``NINHO_BANCO``. A request without a live session
  answers 401, with no ``WWW-Authenticate`` header: the browser never shows its own box, the screen
  asks who the person is. There is no password and no HTTP Basic (decision df-szrn9): a session opens
  with a person's name (``pessoas.abrir_sessao``). Without ``NINHO_BANCO`` every route answers 503.
- The person of the session is read from ``pessoas`` on every request: modules taken away stop
  answering at once, and a person deleted has no session.
- A session used pushes its own expiry forward, at most once a day; the cookie is then sent again,
  also when the route answers an error.
- A module's routes answer only to a person who has that module; anyone else gets 403.
"""
import sqlite3
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status

from ninho.servidor import banco, pessoas, sessoes


def conexao() -> Iterator[sqlite3.Connection]:
    """A connection to the app database for one request; 503 when ``NINHO_BANCO`` is not usable: not
    set, a folder, or a file that is not SQLite (read here, before any route touches it)."""
    try:
        arquivo = banco.caminho()
    except banco.SemBanco as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(erro)) from erro
    with banco.aberto(arquivo) as conn:
        try:
            conn.execute("PRAGMA schema_version")
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError as erro:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "NINHO_BANCO não é um banco SQLite") from erro
        yield conn


def por_cookie(response: Response, token: str) -> None:
    """Hand the session's token to the browser, to keep for as long as the session lives. Never
    readable by the page's scripts, sent only over HTTPS and only on requests the screen itself makes."""
    response.set_cookie(sessoes.COOKIE, token, max_age=int(sessoes.VIDA.total_seconds()), path="/",
                        httponly=True, secure=True, samesite="strict")


def tirar_cookie(response: Response) -> None:
    response.delete_cookie(sessoes.COOKIE, path="/", httponly=True, secure=True, samesite="strict")


def entrar(request: Request, conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> dict:
    """The person of the session (``id``, ``nome``, ``modulos``, ``criada_em``, ``admin``); 401 when
    the request carries no live session of a person who still exists. A session pushed forward by
    this use is left in ``request.state.sessao_renovada``: the server sends its cookie again with
    the answer, whatever the route answers (``renovar_cookie`` in ``ninho.servidor.app``)."""
    token = request.cookies.get(sessoes.COOKIE, "")
    usada = sessoes.usar(conn, token) if token else None
    pessoa = pessoas.por_id(conn, usada[0]) if usada else None
    if pessoa is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sem sessão: diga quem é você")
    if usada[1]:
        request.state.sessao_renovada = token
    return pessoa


Pessoa = Annotated[dict, Depends(entrar)]


def exigir(modulo: str) -> Callable[[dict], dict]:
    """A dependency that lets in only a person who has <modulo>; 403 for anyone else."""
    if modulo not in pessoas.MODULOS:
        raise ValueError(f"módulo desconhecido: {modulo}")

    def com_o_modulo(pessoa: Pessoa) -> dict:
        if modulo not in pessoa["modulos"]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"sem acesso ao módulo {modulo}")
        return pessoa

    return com_o_modulo


def exigir_admin(pessoa: Pessoa) -> dict:
    """A dependency that lets in only a person with the admin mark; 403 for anyone else."""
    if not pessoa["admin"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "só para quem administra o ninho")
    return pessoa


def pessoas_da_casa(conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> list[dict]:
    """The people of the house, as ``{id, nome}`` in the order they were created: never the modules."""
    return [{"id": pessoa["id"], "nome": pessoa["nome"]} for pessoa in pessoas.listar(conn)]


Casa = Annotated[list[dict], Depends(pessoas_da_casa)]


def com_modulo(modulo: str) -> Callable[[sqlite3.Connection], set[str]]:
    """A dependency that gives the ids of the people who have <modulo>."""
    if modulo not in pessoas.MODULOS:
        raise ValueError(f"módulo desconhecido: {modulo}")

    def ids(conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> set[str]:
        return {pessoa["id"] for pessoa in pessoas.listar(conn) if modulo in pessoa["modulos"]}

    return ids
