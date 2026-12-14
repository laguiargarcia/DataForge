"""The ninho command, run on the server machine: ``python -m ninho pessoas <criar|senha|modulos|admin|sair|listar>``
``python -m ninho financas <contas-sem-dono|triagem> <nome>`` and
``python -m ninho agenda <autorizar|agendas|marcar|desmarcar|contas>``.

The only way to create a person or change a password (docs/architecture-v2/people-and-visibility.md):
the password is asked at the prompt, twice, never taken as an argument nor read from a pipe (the
command refuses when its input is not a terminal). The app database is
``--banco`` or ``NINHO_BANCO``.

``financas contas-sem-dono <nome>`` is the one-time step of the owners of the accounts
(people-and-visibility.md, "Finances per person"): every published account nobody owns becomes
<nome>'s. It says how many, never which: an account's id carries real digits. The workspace is
``--workspace`` or ``NINHO_WORKSPACE``; its lake is in ``NINHO_FINANCAS_ESTADO`` when set (``ninho.financas.pastas``).

``financas triagem <nome> --relatorio <arquivo>`` marks as reviewed, with origin "triagem", the person's
published transactions that pass the criteria of docs/caixas/casa.ninho.financasNinho.md and leaves the
rest in the queue. It prints counts only; the detail goes to the report, which holds real values, so a
path inside a git repository is refused.

``agenda`` authorizes a person's Google account and marks which calendars enter ninho and whose each
one is (docs/caixas/casa.servidor.agenda.md). It never prints a secret, a code or a token.
"""
import argparse
import getpass
import os
import secrets
import sqlite3
import sys
from pathlib import Path

from ninho.agenda import contas, google
from ninho.financas import donos, edicoes, leitura, pastas, revisoes
from ninho.servidor import banco, pessoas


class Erro(Exception):
    """Something the person running the command has to fix; its text is shown as it is."""


NENHUM = "nenhum"   # a word for no module: PowerShell 5.1 may drop an empty argument given to an exe


def _modulos(texto: str) -> list[str]:
    return [] if texto.strip().casefold() in ("", NENHUM) else texto.split(",")


def _arquivo(opcao: str | None) -> Path:
    if opcao is None:
        try:
            return banco.caminho()
        except banco.SemBanco as erro:
            raise Erro(f"{erro}: use --banco ou defina NINHO_BANCO") from erro
    if not Path(opcao).parent.is_dir():
        raise Erro("a pasta de --banco não existe")
    return Path(opcao)


def _workspace(opcao: str | None) -> Path:
    pasta = opcao or os.environ.get("NINHO_WORKSPACE")  # noqa: TID251 -- ninho reads its own environment; dataforge.compat is the engine's
    if not pasta:
        raise Erro("sem workspace: use --workspace ou defina NINHO_WORKSPACE")
    if not (Path(pasta) / "workspace.yaml").is_file():
        raise Erro("a pasta do workspace não é um workspace (falta workspace.yaml); nada mudou")
    return Path(pasta).resolve()


def _terminal() -> bool:
    return sys.stdin is not None and sys.stdin.isatty()


def _pedir_senha() -> str:
    """The password typed twice at the prompt. Refused without a terminal: getpass would then read
    it from a pipe with echo on Linux, and from the console, not the pipe, on Windows."""
    if not _terminal():
        raise Erro("a senha só é pedida num terminal, e a entrada deste comando não é um; nada mudou")
    senha = pessoas.validar_senha(getpass.getpass("Senha: "))
    if getpass.getpass("Repita a senha: ") != senha:
        raise Erro("as duas senhas não são iguais; nada mudou")
    return senha


def _linha(pessoa: dict) -> str:
    modulos = ",".join(pessoa["modulos"]) or "(nenhum módulo)"
    return f"{pessoa['nome']}\t{modulos}{'\tadmin' if pessoa['admin'] else ''}\t{pessoa['criada_em']}"


def _parser() -> argparse.ArgumentParser:
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--banco", help="o arquivo do banco do app (padrão: NINHO_BANCO)")
    raiz = argparse.ArgumentParser(prog="python -m ninho", description="Comandos do ninho.")
    grupos = raiz.add_subparsers(dest="grupo", required=True)
    acoes = grupos.add_parser("pessoas", help="quem pode entrar no ninho").add_subparsers(dest="acao", required=True)
    criar = acoes.add_parser("criar", parents=[comum], help="cria uma pessoa; a senha é pedida no prompt")
    criar.add_argument("nome")
    criar.add_argument("--modulos", default="", help=f"separados por vírgula, entre: {','.join(pessoas.MODULOS)}")
    acoes.add_parser("senha", parents=[comum], help="troca a senha; a nova é pedida no prompt").add_argument("nome")
    modulos = acoes.add_parser("modulos", parents=[comum], help="define os módulos (substitui os de antes)")
    modulos.add_argument("nome")
    modulos.add_argument("modulos", help=f"separados por vírgula, entre: {','.join(pessoas.MODULOS)}; '{NENHUM}' para nenhum")
    admin = acoes.add_parser("admin", parents=[comum], help="dá a marca de admin: vê as finanças de todos e diz de quem é cada conta")
    admin.add_argument("nome")
    admin.add_argument("--tirar", action="store_true", help="tira a marca")
    acoes.add_parser("sair", parents=[comum], help="encerra as sessões da pessoa em todos os aparelhos").add_argument("nome")
    acoes.add_parser("listar", parents=[comum], help="mostra as pessoas, sem senha")
    financas = grupos.add_parser("financas", help="as finanças da casa").add_subparsers(dest="acao", required=True)
    sem_dono = financas.add_parser("contas-sem-dono", parents=[comum],
                                   help="toda conta publicada que ainda não tem dono passa a ser da pessoa")
    sem_dono.add_argument("nome")
    sem_dono.add_argument("--workspace", help="a pasta do workspace GetFinance (padrão: NINHO_WORKSPACE; o lago fica em NINHO_FINANCAS_ESTADO, se definida)")
    triagem = financas.add_parser("triagem", parents=[comum],
                                  help="marca como conferidos pela checagem os lançamentos da pessoa que passam nos critérios")
    triagem.add_argument("nome")
    triagem.add_argument("--relatorio", required=True,
                         help="o arquivo do relatório, sobrescrito se existir (tem valores reais: fora de qualquer repositório git)")
    triagem.add_argument("--workspace", help="a pasta do workspace GetFinance (padrão: NINHO_WORKSPACE; o lago fica em NINHO_FINANCAS_ESTADO, se definida)")
    agenda = grupos.add_parser("agenda", help="as agendas do Google").add_subparsers(dest="acao", required=True)
    autorizar = agenda.add_parser("autorizar", parents=[comum], help="autoriza a conta do Google da pessoa (só leitura)")
    autorizar.add_argument("nome")
    autorizar.add_argument("arquivo", help="o JSON do cliente OAuth do tipo App para computador, do console do Google")
    autorizar.add_argument("--porta", type=int, default=0, help="a porta deste computador que recebe a volta do navegador (padrão: uma livre)")
    agenda.add_parser("agendas", parents=[comum], help="mostra as agendas que a conta da pessoa vê e a marca de cada uma").add_argument("nome")
    marcar = agenda.add_parser("marcar", parents=[comum], help="faz uma agenda entrar no ninho, de uma pessoa ou do conjunto")
    marcar.add_argument("nome", help="a pessoa cuja conta lê a agenda")
    marcar.add_argument("id_agenda")
    marcar.add_argument("de_quem", help=f"o nome da pessoa dona da agenda, ou '{contas.CONJUNTO}'")
    agenda.add_parser("desmarcar", parents=[comum], help="tira uma agenda do ninho").add_argument("id_agenda")
    agenda.add_parser("contas", parents=[comum], help="mostra quem autorizou e quando, sem segredo nem token")
    return raiz


def _contas_sem_dono(args: argparse.Namespace) -> None:
    workspace = _workspace(args.workspace)
    arquivo = _arquivo(args.banco)
    if motivo := pastas.recusa(workspace, arquivo):
        raise Erro(f"{motivo}; nada mudou")
    with banco.aberto(arquivo) as conn:
        achada = pessoas.achar(conn, args.nome)
        if achada is None:
            raise pessoas.Ausente(args.nome.strip())
        financistas = [p["id"] for p in pessoas.listar(conn) if "financas" in p["modulos"]]
    try:
        marcadas = donos.marcar_sem_dono(workspace, financistas, achada[0]["id"])
    except leitura.TabelaAusente as erro:
        raise Erro(f"o pipeline ainda não publicou {leitura.CONTAS} neste workspace; nada mudou") from erro
    except edicoes.Recusa as erro:
        raise Erro(f"{erro}; nada mudou") from erro
    print(f"contas que ganharam dono: {marcadas} (de {achada[0]['nome']})" + ("; falta aplicar" if marcadas else ""))


def _dentro_de_repositorio(caminho: Path) -> bool:
    """Whether the path is inside a git repository: some folder above it holds a ``.git`` (a folder, or the
    file of a worktree)."""
    return any((pasta / ".git").exists() for pasta in caminho.resolve().parents)


def _abrir_relatorio(texto: str):
    """The report's file open for writing (an existing one is overwritten), before any mark is made, so a
    path that cannot be written is refused with nothing changed."""
    if not texto.strip():
        raise Erro("--relatorio está vazio; nada mudou")
    relatorio = Path(texto)
    if relatorio.is_dir():
        raise Erro("--relatorio é uma pasta; nada mudou")
    if _dentro_de_repositorio(relatorio):
        raise Erro("o relatório tem valores reais e não pode ficar dentro de um repositório; nada mudou")
    try:
        return relatorio.open("w", encoding="utf-8")
    except OSError as erro:
        raise Erro(f"não deu para abrir o relatório para escrita ({type(erro).__name__}); nada mudou") from erro


def _triagem(args: argparse.Namespace) -> None:
    with _abrir_relatorio(args.relatorio) as saida:
        workspace = _workspace(args.workspace)
        arquivo = _arquivo(args.banco)
        if motivo := pastas.recusa(workspace, arquivo):
            raise Erro(f"{motivo}; nada mudou")
        with banco.aberto(arquivo) as conn:
            pessoa = _pessoa(conn, args.nome)
            financistas = [p["id"] for p in pessoas.listar(conn) if "financas" in p["modulos"]]
        try:
            linhas, suspeitos = revisoes.ler_do_lago(workspace, pessoa["id"])   # before any edits database is opened or created
            dicionario = {c["subcategoria"] for c in edicoes.ler(workspace, pessoa["id"], financistas)["categorias"]}
            with edicoes.aberto(workspace, financistas) as conn:   # the marks live with the edits, in the workspace's banco_app
                resultado = revisoes.triar(conn, pessoa["id"], linhas, suspeitos, dicionario)
        except leitura.TabelaAusente as erro:
            raise Erro(f"o pipeline ainda não publicou {Path(str(erro)).name} neste workspace; nada mudou") from erro
        except edicoes.Recusa as erro:
            raise Erro(f"{erro}; nada mudou") from erro
        try:
            saida.write(revisoes.relatorio(resultado))
        except OSError as erro:
            raise Erro(f"as marcas foram feitas ({resultado.marcadas}), mas o relatório não foi escrito "
                       f"({type(erro).__name__}); rode de novo: o relatório lista o que ficou na fila") from erro
        por = ", ".join(f"{c}: {n}" for c, n in resultado.por_criterio().items())
        print(f"marcadas agora: {resultado.marcadas}; já marcadas: {resultado.ja_marcadas}; "
              f"ficaram na fila: {len(resultado.na_fila)} ({por}); relatório escrito")


def _pessoa(conn: sqlite3.Connection, nome: str) -> dict:
    achada = pessoas.achar(conn, nome)
    if achada is None:
        raise pessoas.Ausente(nome.strip())
    return achada[0]


def _nomes(conn: sqlite3.Connection) -> dict[str, str]:
    return {p["id"]: p["nome"] for p in pessoas.listar(conn)}


def _credenciais(conn: sqlite3.Connection, pessoa: dict) -> dict:
    dados = contas.credenciais(conn, pessoa["id"])
    if dados is None:
        raise Erro(f"{pessoa['nome']} ainda não autorizou a conta do Google: rode agenda autorizar primeiro")
    return dados


def _autorizar(conn: sqlite3.Connection, args: argparse.Namespace) -> None:
    pessoa = _pessoa(conn, args.nome)
    client_id, segredo = contas.ler_cliente(Path(args.arquivo))
    estado = secrets.token_urlsafe(24)

    def mostrar(redirect: str) -> None:
        print("Abra o link abaixo no navegador, copiado inteiro (um terminal pode cortar o fim), e autorize:")
        print(google.url_de_autorizacao(client_id, redirect, estado), flush=True)

    codigo, redirect = contas.esperar_volta(args.porta, estado, mostrar)
    contas.guardar_conta(conn, pessoa["id"], client_id, segredo, google.trocar_codigo(client_id, segredo, codigo, redirect))
    print(f"autorizada: a conta do Google de {pessoa['nome']}")


def _agendas(conn: sqlite3.Connection, args: argparse.Namespace) -> None:
    pessoa = _pessoa(conn, args.nome)
    dados = _credenciais(conn, pessoa)
    token = google.acesso(dados["client_id"], dados["client_secret"], dados["refresh_token"])
    marcadas = {f["id_agenda"]: f["de_quem"] for f in contas.fontes(conn)}
    nomes = _nomes(conn)
    for agenda in google.agendas(token):
        de_quem = marcadas.get(agenda["id"])
        marca = "não entra" if de_quem is None else f"entra, de {nomes.get(de_quem, de_quem)}"
        print(f"{agenda['id']}\t{agenda['nome']}\t{agenda['papel']}\t{marca}")


def _marcar(conn: sqlite3.Connection, args: argparse.Namespace) -> None:
    conta = _pessoa(conn, args.nome)
    de_quem = contas.CONJUNTO if args.de_quem.strip().casefold() == contas.CONJUNTO else _pessoa(conn, args.de_quem)["id"]
    dados = _credenciais(conn, conta)
    token = google.acesso(dados["client_id"], dados["client_secret"], dados["refresh_token"])
    achada = next((a for a in google.agendas(token) if a["id"] == args.id_agenda), None)
    if achada is None:
        raise Erro("a conta dessa pessoa não vê essa agenda (veja as ids com agenda agendas); nada mudou")
    contas.marcar_fonte(conn, achada["id"], conta["id"], achada["nome"], de_quem)
    print(f"marcada: {achada['nome']} (de {args.de_quem.strip()})")


def _executar_agenda(args: argparse.Namespace) -> None:
    try:
        _agenda(args)
    except google.ErroGoogle as erro:
        raise Erro(f"{erro}; nada mudou") from erro


def _agenda(args: argparse.Namespace) -> None:
    with banco.aberto(_arquivo(args.banco)) as conn:
        if args.acao == "autorizar":
            _autorizar(conn, args)
        elif args.acao == "agendas":
            _agendas(conn, args)
        elif args.acao == "marcar":
            _marcar(conn, args)
        elif args.acao == "desmarcar":
            contas.desmarcar_fonte(conn, args.id_agenda)
            print("agenda desmarcada")
        else:
            nomes = _nomes(conn)
            feitas = contas.contas(conn)
            print("\n".join(f"{nomes.get(c['pessoa'], '(pessoa apagada)')}\t{c['autorizado_em']}" for c in feitas)
                  if feitas else "nenhuma conta autorizada")


def _executar(args: argparse.Namespace) -> None:
    if args.grupo == "financas":
        (_triagem if args.acao == "triagem" else _contas_sem_dono)(args)
    elif args.grupo == "agenda":
        _executar_agenda(args)
    else:
        _executar_pessoas(args)


def _executar_pessoas(args: argparse.Namespace) -> None:
    with banco.aberto(_arquivo(args.banco)) as conn:
        if args.acao == "listar":
            todas = pessoas.listar(conn)
            print("\n".join(_linha(p) for p in todas) if todas else "nenhuma pessoa")
        elif args.acao == "criar":
            nome = pessoas.validar_nome(args.nome)
            modulos = pessoas.modulos_validos(_modulos(args.modulos))
            if pessoas.existe(conn, nome):
                raise pessoas.Repetido(f"já existe alguém com o nome {nome}")
            print(f"criada: {_linha(pessoas.criar(conn, nome, _pedir_senha(), modulos))}")
        elif args.acao == "senha":
            if not pessoas.existe(conn, args.nome):
                raise pessoas.Ausente(args.nome.strip())
            pessoas.trocar_senha(conn, args.nome, _pedir_senha())
            print(f"senha trocada: {args.nome.strip()} (as sessões abertas foram encerradas)")
        elif args.acao == "admin":
            print(f"admin {'tirado' if args.tirar else 'dado'}: {_linha(pessoas.definir_admin(conn, args.nome, not args.tirar))}")
        elif args.acao == "sair":
            print(f"sessões encerradas: {pessoas.sair(conn, args.nome)}")
        else:
            print(f"módulos definidos: {_linha(pessoas.definir_modulos(conn, args.nome, _modulos(args.modulos)))}")


def main(argv: list[str] | None = None) -> int:
    """Run the command; 0 when it worked, 1 with the reason on stderr when it did not."""
    args = _parser().parse_args(argv)
    try:
        _executar(args)
    except pessoas.Ausente as erro:
        print(f"erro: ninguém com o nome {erro}", file=sys.stderr)
        return 1
    except (Erro, contas.ErroConta, pessoas.Invalido, pessoas.Repetido) as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ncancelado; nada mudou", file=sys.stderr)
        return 1
    except EOFError:
        print("\nerro: a entrada terminou antes da senha; nada mudou", file=sys.stderr)
        return 1
    except sqlite3.Error as erro:
        print(f"erro: não deu para usar o banco do app ({type(erro).__name__}: {erro})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
