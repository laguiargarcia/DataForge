"""What the server gives every module's routes (docs/architecture-v2/server-modules.md and
people-and-visibility.md): the person logged in, the check that the person has a module, and a
connection to the app database.

- Login is a session (``ninho.servidor.sessoes``): the cookie ``ninho_sessao`` carries a token whose
  SHA-256 is a row of the table ``sessoes`` of ``NINHO_BANCO``. A request without a live session
  answers 401, with no ``WWW-Authenticate`` header: the browser never shows its own box, the screen
  shows its login form. There is no HTTP Basic. Without ``NINHO_BANCO`` every route answers 503.
- The person of the session is read from ``pessoas`` on every request: modules taken away stop
  answering at once, and a person deleted has no session.
- A session used pushes its own expiry forward, at most once a day; the cookie is then sent again,
  also when the route answers an error.
- A module's routes answer only to a person who has that module; anyone else gets 403.
- The password is checked only when a session opens (``abrir_sessao``, one scrypt, about 200 ms). A hash
  below today's cost is written again then, with the same password, only while the stored hash is
  still the one checked (never over a password changed meanwhile).
"""
import logging
import sqlite3
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status

from ninho.servidor import banco, pessoas, sessoes

_log = logging.getLogger("ninho")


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


def _refazer(conn: sqlite3.Connection, id_: str, senha: str, conferido: str) -> str:
    """The hash that stands for <senha> after trying to keep it again at today's cost: the new one
    when it was written, else <conferido>. A password under today's minimum, a password changed
    meanwhile, the person deleted meanwhile or a database error leave the stored hash as it was and
    never fail the login here."""
    try:
        return pessoas.refazer_hash(conn, id_, senha, conferido) or conferido
    except (pessoas.Invalido, sqlite3.Error):
        _log.warning("não deu para refazer o hash de uma pessoa; fica o antigo", exc_info=True)
        return conferido


def abrir_sessao(conn: sqlite3.Connection, nome: str, senha: str) -> str | None:
    """The token of a new session of the person whose name and password these are, else None. An
    empty name or password is None at once; an unknown name costs one scrypt, like a wrong
    password. The session opens only while the stored hash is still the one the password was
    checked against: a password changed during the check opens nothing."""
    if not nome.strip() or not senha:
        return None
    achada = pessoas.achar(conn, nome)
    if achada is None:
        pessoas.confere(senha, None)
        return None
    pessoa, guardado = achada
    if not pessoas.confere(senha, guardado):
        return None
    if pessoas.precisa_refazer(guardado):
        guardado = _refazer(conn, pessoa["id"], senha, guardado)
    return pessoas.abrir_sessao(conn, pessoa["id"], guardado)


def por_cookie(response: Response, token: str) -> None:
    """Hand the session's token to the browser, to keep for as long as the session lives. Never
    readable by the page's scripts, sent only over HTTPS and only on requests the screen itself makes."""
    response.set_cookie(sessoes.COOKIE, token, max_age=int(sessoes.VIDA.total_seconds()), path="/",
                        httponly=True, secure=True, samesite="strict")


def tirar_cookie(response: Response) -> None:
    response.delete_cookie(sessoes.COOKIE, path="/", httponly=True, secure=True, samesite="strict")


def entrar(request: Request, conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> dict:
    """The person logged in (``id``, ``nome``, ``modulos``, ``criada_em``, never the hash); 401 when
    the request carries no live session of a person who still exists. A session pushed forward by
    this use is left in ``request.state.sessao_renovada``: the server sends its cookie again with
    the answer, whatever the route answers (``renovar_cookie`` in ``ninho.servidor.app``)."""
    token = request.cookies.get(sessoes.COOKIE, "")
    usada = sessoes.usar(conn, token) if token else None
    pessoa = pessoas.por_id(conn, usada[0]) if usada else None
    if pessoa is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sem sessão: entre com nome e senha")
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
    """Everyone who may log in, as ``{id, nome}`` in the order they were created: never the hash nor
    the modules."""
    return [{"id": pessoa["id"], "nome": pessoa["nome"]} for pessoa in pessoas.listar(conn)]


Casa = Annotated[list[dict], Depends(pessoas_da_casa)]


def com_modulo(modulo: str) -> Callable[[sqlite3.Connection], set[str]]:
    """A dependency that gives the ids of the people who have <modulo>."""
    if modulo not in pessoas.MODULOS:
        raise ValueError(f"módulo desconhecido: {modulo}")

    def ids(conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> set[str]:
        return {pessoa["id"] for pessoa in pessoas.listar(conn) if modulo in pessoa["modulos"]}

    return ids
