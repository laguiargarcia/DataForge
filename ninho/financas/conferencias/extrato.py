"""extrato.py — o extrato do banco em PDF (df-z4fh.5): o texto das páginas vira lançamentos e saldos do dia.

O banco só exporta o extrato da conta corrente em PDF. O layout lido (o do PDF do ano exportado pelo app do
banco, lido à mão na df-7twv) é este, do mais novo para o mais velho:
- a primeira página tem um cabeçalho com "agência: <n> conta: <n>-<d>" e "Emitido em: dd/mm/aaaa hh:mm:ss";
- depois vem "Lançamentos futuros" (agendados, ainda não aconteceram: ficam de fora) e a linha "Lançamentos",
  que abre a lista que vale; "Posição consolidada" a fecha (sem ela o documento está cortado: erro);
- cada página repete a linha de títulos das colunas (CABECALHO_COLUNAS);
- um lançamento começa com a data e a descrição; o valor, com sinal (saída negativa), fecha a linha ou vem
  numa linha seguinte, quando a descrição quebra em mais de uma linha (até numa página seguinte);
- uma linha só com data e valor é o saldo do fim daquele dia. Como a lista vem do mais novo para o mais
  velho, a última é o saldo do dia anterior ao primeiro lançamento (o saldo anterior do período).
Uma linha fora de lançamento que não é nada disso (um título) é ignorada e contada.

A conta do extrato é casada em tempo de execução com cleansed.accounts pela agência e pelo número do
cabeçalho, para que nenhum número de conta precise morar no código.

Vários arquivos podem cobrir o mesmo dia. Para cada (conta, dia), os lançamentos vêm de um arquivo só: entre
os que trazem lançamentos daquele dia, o emitido mais tarde, depois o nome. Assim um dia não aparece duas
vezes (nem perde um de dois lançamentos iguais), um lançamento que o banco tirou depois não fica, e um
arquivo que só traz o saldo do dia (o saldo anterior do seu período) não apaga os lançamentos que outro
traz. O saldo do dia vem do arquivo dos lançamentos do dia quando ele o traz, senão do emitido mais tarde
(depois o nome). Dois arquivos com saldos diferentes para o mesmo dia não param nada: fica esse saldo e o
dia sai com divergente verdadeiro.

A conferência por dia: o saldo do dia anterior que tem saldo, mais os lançamentos depois dele até o dia,
menos o saldo do dia. Só mede: nada aqui mexe em lançamento do Pluggy (df-z4fh). Funções puras, sem I/O.

O upload pela tela de finanças do ninho (ninho/financas/extratos.py) usa as mesmas: a leitura, o período do PDF e
as contas que casam com o cabeçalho.

O extrato em OFX (df-maqba.2, `ler_ofx`): o Nubank manda por e-mail, a pedido no app, o extrato da conta em OFX
(forma medida na df-maqba.1). O texto tem um cabeçalho SGML e um corpo de tags todas fechadas, com uma conta só:
BRANCHID e ACCTID (agência e conta), DTSERVER (quando foi gerado, em GMT), uma BANKTRANLIST com um STMTTRN por lançamento (DTPOSTED
no dia do banco, TRNAMT com ponto e sinal, MEMO) e LEDGERBAL (BALAMT, o saldo do fim do dia DTASOF, que é o
último dia do período). Não há saldo por dia: o único saldo é esse, e a conferência por dia só fecha a conta
entre os saldos finais de dois arquivos. Uma tag aberta sem fechar, repetida ou fora do lugar para a leitura:
um lançamento que sumisse em silêncio faria o veredito dizer que o banco não o tem.
"""
import re
from datetime import date, datetime
from typing import NamedTuple

import polars as pl

# Meio centavo: os valores do extrato vêm em centavos, então um dia que fecha erra zero.
TOLERANCIA = 0.005

INICIO, FIM = "Lançamentos", "Posição consolidada"
CABECALHO_COLUNAS = "Data Lançamentos Descrição Valor (R$) Saldo (R$)"

_DATA = r"\d{2}/\d{2}/\d{4}"
_VALOR = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
_SALDO = re.compile(rf"({_DATA}) ({_VALOR})")
_LANCAMENTO = re.compile(rf"({_DATA}) (.+)")
_FECHA_COM_VALOR = re.compile(rf"(?:(.*?)\s+)?({_VALOR})")
_CONTA = re.compile(r"agência:\s*(\d+)\s+conta:\s*([\d.-]+)")
_EMITIDO = re.compile(rf"Emitido em:\s*({_DATA} \d{{2}}:\d{{2}}:\d{{2}})")

LANCAMENTOS = {"dia": pl.Date, "ordem": pl.Int64, "descricao": pl.String, "valor": pl.Float64}
SALDOS = {"dia": pl.Date, "saldo": pl.Float64}
_ORIGEM = {"arquivo": pl.String, "emitido_em": pl.Datetime("us"), "account_id": pl.String}

COLUNAS = {"arquivo": pl.String, "account_id": pl.String, "dia": pl.Date, "ordem": pl.Int64,
           "descricao": pl.String, "valor": pl.Float64, "saldo_do_dia": pl.Float64}
COLUNAS_SALDOS = {"account_id": pl.String, "dia": pl.Date, "arquivo": pl.String, "saldo_do_dia": pl.Float64,
                  "saldo_anterior": pl.Float64, "soma_lancamentos": pl.Float64, "n_lancamentos": pl.Int64,
                  "diferenca": pl.Float64, "fecha": pl.Boolean, "divergente": pl.Boolean}


class LayoutDesconhecido(ValueError):
    """O texto não tem o layout que este módulo lê: melhor parar do que gravar um extrato errado."""


class Extrato(NamedTuple):
    agencia: str
    conta: str
    emitido_em: datetime
    lancamentos: pl.DataFrame   # LANCAMENTOS, na ordem do arquivo
    saldos: pl.DataFrame        # SALDOS
    ignoradas: int              # linhas da lista que não são lançamento nem saldo


def _valor(texto: str) -> float:
    return float(texto.replace(".", "").replace(",", "."))


def _dia(texto: str):
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()   # noqa: DTZ007 -- a calendar day with no time
    except ValueError as erro:
        raise LayoutDesconhecido(f"data impossível {texto}") from erro


def _cabecalho(texto: str) -> tuple[str, str, datetime]:
    conta, emitido = _CONTA.search(texto), _EMITIDO.search(texto)
    if conta is None or emitido is None:
        raise LayoutDesconhecido("cabeçalho sem agência e conta ou sem a data de emissão")
    return (conta.group(1), re.sub(r"\D", "", conta.group(2)),
            datetime.strptime(emitido.group(1), "%d/%m/%Y %H:%M:%S"))   # noqa: DTZ007 -- the PDF prints local time with no zone


def _recorte(paginas: list[str]) -> tuple[list[str] | None, bool]:
    # As linhas da lista, entre INICIO e FIM, sem as vazias e sem os títulos das colunas que cada página repete;
    # None quando não há INICIO. O segundo valor diz se a lista chegou ao FIM.
    linhas = (linha.strip() for pagina in paginas for linha in pagina.splitlines())
    if INICIO not in linhas:   # consome até INICIO, inclusive
        return None, False
    lista = []
    for linha in linhas:
        if linha == FIM:
            return lista, True
        if linha and linha != CABECALHO_COLUNAS:
            lista.append(linha)
    return lista, False


class _Leitura:
    """Percorre as linhas da lista: lançamentos, saldos do dia e linhas ignoradas."""

    def __init__(self):
        self.lancamentos, self.saldos, self.ignoradas = [], [], 0
        self.aberto = None   # [dia, partes da descrição] do lançamento que ainda espera o valor

    def sem_valor(self) -> LayoutDesconhecido:
        return LayoutDesconhecido(f"lançamento de {self.aberto[0]} sem valor")

    def linha(self, linha: str) -> None:
        saldo, inicio = _SALDO.fullmatch(linha), _LANCAMENTO.fullmatch(linha)
        if (saldo or inicio) and self.aberto is not None:
            raise self.sem_valor()
        if saldo:
            self.saldos.append((_dia(saldo.group(1)), _valor(saldo.group(2))))
        elif inicio:
            self.aberto = [_dia(inicio.group(1)), []]
            self._descricao(inicio.group(2))
        elif self.aberto is None:
            self.ignoradas += 1
        else:
            self._descricao(linha)

    def _descricao(self, texto: str) -> None:
        # Mais um pedaço da descrição do lançamento aberto; o valor no fim do pedaço fecha o lançamento.
        fim = _FECHA_COM_VALOR.fullmatch(texto)
        dia, partes = self.aberto
        if fim is None:
            partes.append(texto)
            return
        partes.append(fim.group(1) or "")
        self.lancamentos.append((dia, " ".join(p for p in partes if p), _valor(fim.group(2))))
        self.aberto = None


def _lancamentos(linhas: list[tuple]) -> pl.DataFrame:
    # (dia, descrição, valor) na ordem do arquivo -> LANCAMENTOS, com a ordem dentro do dia.
    frame = pl.DataFrame(linhas, schema={k: LANCAMENTOS[k] for k in ("dia", "descricao", "valor")}, orient="row")
    return (frame.with_columns(pl.int_range(1, pl.len() + 1, dtype=pl.Int64).over("dia").alias("ordem"))
            .select(list(LANCAMENTOS)))


def ler(paginas: list[str]) -> Extrato:
    """O texto de cada página (na ordem do PDF) -> o extrato: cabeçalho, lançamentos e saldos do dia."""
    if not paginas:
        raise LayoutDesconhecido("PDF sem páginas")
    agencia, conta, emitido_em = _cabecalho(paginas[0])
    lista, fechou = _recorte(paginas)
    if lista is None:
        raise LayoutDesconhecido(f"sem a linha {INICIO!r} que abre a lista")
    leitura = _Leitura()
    for linha in lista:
        leitura.linha(linha)
    if leitura.aberto is not None:
        raise leitura.sem_valor()
    if not fechou:
        raise LayoutDesconhecido(f"sem a linha {FIM!r} que fecha a lista (documento cortado?)")
    return Extrato(agencia, conta, emitido_em, _lancamentos(leitura.lancamentos),
                   pl.DataFrame(leitura.saldos, schema=SALDOS, orient="row"), leitura.ignoradas)


def _blocos(texto: str, tag: str) -> list[str]:
    # O miolo de cada <tag>...</tag>, sem regex (um texto com milhares de tags abertas não trava a leitura).
    # Uma tag aberta sem fechar, ou fechada sem abrir, para: o miolo dela sumiria em silêncio.
    fecha = f"</{tag}>"
    antes, *partes = texto.split(f"<{tag}>")
    blocos = [parte.partition(fecha) for parte in partes]
    if fecha in antes or any(not fechou or fecha in resto for _, fechou, resto in blocos):
        raise LayoutDesconhecido(f"OFX com <{tag}> sem fechar ou fechada sem abrir")
    return [miolo for miolo, _, _ in blocos]


def _tags(texto: str, *tags: str) -> list[str]:
    # O valor de cada tag, que o texto precisa ter exatamente uma vez. Só as três entidades do OFX são
    # trocadas: html.unescape trocaria também "&reg" sem ponto e vírgula no meio de uma descrição.
    valores = []
    for tag in tags:
        achados = _blocos(texto, tag)
        if len(achados) != 1:
            raise LayoutDesconhecido(f"OFX com {len(achados)} <{tag}> (precisa ser 1)")
        valores.append(achados[0].replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip())
    return valores


def _instante_ofx(texto: str) -> datetime:
    # AAAAMMDDhhmmss, sem o fuso que vem depois entre colchetes. A mensagem só leva dígitos: ela vai para a
    # tela e para o log.
    if not re.fullmatch(r"\d{14}", texto[:14]):
        raise LayoutDesconhecido("data fora do formato AAAAMMDDhhmmss")
    try:
        return datetime.strptime(texto[:14], "%Y%m%d%H%M%S")   # noqa: DTZ007 -- kept as the file prints it as the PDF's is
    except ValueError as erro:
        raise LayoutDesconhecido(f"data impossível {texto[:14]}") from erro


def _numero_ofx(texto: str) -> float:
    if not re.fullmatch(r"-?\d{1,12}\.\d{2}", texto):
        raise LayoutDesconhecido("valor fora do formato 0.00")
    return float(texto)


def ler_ofx(texto: str) -> Extrato:
    """O texto de um extrato em OFX -> o extrato: agência e conta, lançamentos e o saldo do último dia."""
    if "</OFX>" not in texto:
        raise LayoutDesconhecido("sem a tag </OFX> que fecha o documento (documento cortado?)")
    agencia, conta, gerado = _tags(texto, "BRANCHID", "ACCTID", "DTSERVER")
    saldo, lista = _blocos(texto, "LEDGERBAL"), _blocos(texto, "BANKTRANLIST")
    if len(saldo) != 1 or len(lista) != 1:
        raise LayoutDesconhecido(f"OFX com {len(saldo)} saldo(s) final(is) e {len(lista)} lista(s) de lançamentos "
                                 "(precisa ser 1 de cada)")
    valor, em = _tags(saldo[0], "BALAMT", "DTASOF")
    lancamentos = _blocos(lista[0], "STMTTRN")
    if len(lancamentos) != texto.count("<STMTTRN>"):
        raise LayoutDesconhecido("OFX com lançamento fora da lista de lançamentos")
    linhas = []
    for lancamento in lancamentos:
        dia, quanto, descricao = _tags(lancamento, "DTPOSTED", "TRNAMT", "MEMO")
        linhas.append((_instante_ofx(dia).date(), descricao, _numero_ofx(quanto)))
    return Extrato(agencia, re.sub(r"\D", "", conta), _instante_ofx(gerado), _lancamentos(linhas),
                   pl.DataFrame([(_instante_ofx(em).date(), _numero_ofx(valor))], schema=SALDOS, orient="row"), 0)


def _digitos(col: pl.Expr) -> pl.Expr:
    return col.str.replace_all(r"\D", "").str.strip_chars_start("0")


def contas_do_extrato(extrato: Extrato, contas: pl.DataFrame) -> list[str]:
    """Os ids das contas BANK de cleansed.accounts (id, type, number, transfer_number) com a agência e a conta
    do cabeçalho. O transfer_number é banco/agência/conta (ou agência/conta); a conta também casa com
    `number`. Zeros à esquerda e separadores não contam."""
    partes = pl.col("transfer_number").str.split("/")
    agencia = extrato.agencia.lstrip("0")
    conta = extrato.conta.lstrip("0")
    return (
        contas.filter(pl.col("type") == "BANK")
        .with_columns(_digitos(partes.list.get(-2, null_on_oob=True)).alias("_agencia"),
                      _digitos(partes.list.get(-1, null_on_oob=True)).alias("_conta"),
                      _digitos(pl.col("number")).alias("_numero"))
        .filter((pl.col("_agencia") == agencia) & ((pl.col("_conta") == conta) | (pl.col("_numero") == conta)))
        ["id"].unique().sort().to_list()
    )


def _arquivo_dos_lancamentos(lancamentos: pl.DataFrame) -> pl.DataFrame:
    # (account_id, dia) -> o arquivo de onde vêm os lançamentos do dia: dos que trazem algum, o emitido mais
    # tarde, depois o nome (para o empate dar sempre o mesmo).
    return (
        lancamentos.select("account_id", "dia", "arquivo", "emitido_em").unique()
        .sort(["emitido_em", "arquivo"], descending=True)
        .unique(["account_id", "dia"], keep="first")
        .select("account_id", "dia", "arquivo")
    )


def _saldo_do_dia(saldos: pl.DataFrame, arquivo_dos_lancamentos: pl.DataFrame) -> pl.DataFrame:
    # (account_id, dia) -> o saldo do dia, o arquivo de onde vem e se os arquivos discordam dele. Vem do arquivo
    # dos lançamentos do dia quando ele traz o saldo, senão do emitido mais tarde, depois o nome.
    return (
        saldos.join(arquivo_dos_lancamentos.with_columns(pl.lit(True).alias("dos_lancamentos")),
                    on=["account_id", "dia", "arquivo"], how="left")
        .with_columns(pl.col("dos_lancamentos").fill_null(False),
                      (pl.col("saldo").round(2).n_unique().over("account_id", "dia") > 1).alias("divergente"))
        .sort(["dos_lancamentos", "emitido_em", "arquivo"], descending=True)
        .unique(["account_id", "dia"], keep="first")
        .select("account_id", "dia", "arquivo", pl.col("saldo").alias("saldo_do_dia"), "divergente")
    )


def juntar(lancamentos: pl.DataFrame, saldos: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Os extratos lidos -> (extrato, saldos do dia com a conferência).

    lancamentos: LANCAMENTOS de todos os arquivos, com arquivo, emitido_em e account_id de cada um.
    saldos: SALDOS de todos os arquivos, com as mesmas três colunas.
    extrato (COLUNAS): um lançamento por linha, os de cada (conta, dia) de um arquivo só, com o saldo do dia
    quando algum arquivo traz.
    saldos do dia (COLUNAS_SALDOS): um por (conta, dia com saldo); saldo_anterior é o do dia com saldo
    anterior, soma_lancamentos e n_lancamentos são os do extrato depois daquele dia até este, diferenca é
    saldo_anterior + soma_lancamentos - saldo_do_dia, e fecha diz se |diferenca| <= TOLERANCIA. O primeiro
    saldo de cada conta não tem anterior: fecha fica nulo. divergente diz se dois arquivos discordam do
    saldo do dia.
    """
    lancamentos = lancamentos.cast({**_ORIGEM, **LANCAMENTOS})
    saldos = saldos.cast({**_ORIGEM, **SALDOS})
    arquivo_dos_lancamentos = _arquivo_dos_lancamentos(lancamentos)
    saldos = _saldo_do_dia(saldos, arquivo_dos_lancamentos)
    extrato = (
        lancamentos.join(arquivo_dos_lancamentos, on=["account_id", "dia", "arquivo"], how="semi")
        .join(saldos.select("account_id", "dia", "saldo_do_dia"), on=["account_id", "dia"], how="left")
        .select(list(COLUNAS)).cast(COLUNAS)
        .sort("account_id", "dia", "ordem")
    )
    # Cada lançamento conta no primeiro dia com saldo a partir do seu (o join_asof para a frente).
    por_saldo = (
        extrato.select("account_id", "dia", "valor").sort("dia")
        .join_asof(saldos.select("account_id", pl.col("dia").alias("dia_saldo")).sort("dia_saldo"),
                   left_on="dia", right_on="dia_saldo", by="account_id", strategy="forward",
                   check_sortedness=False)
        .group_by("account_id", "dia_saldo")
        .agg(pl.col("valor").sum().alias("soma_lancamentos"), pl.len().cast(pl.Int64).alias("n_lancamentos"))
    )
    dias = (
        saldos.sort("account_id", "dia")
        .with_columns(pl.col("saldo_do_dia").shift(1).over("account_id").alias("saldo_anterior"))
        .join(por_saldo, left_on=["account_id", "dia"], right_on=["account_id", "dia_saldo"], how="left")
        .with_columns(pl.col("soma_lancamentos").fill_null(0.0), pl.col("n_lancamentos").fill_null(0))
        .with_columns((pl.col("saldo_anterior") + pl.col("soma_lancamentos") - pl.col("saldo_do_dia"))
                      .round(2).alias("diferenca"))
        .with_columns((pl.col("diferenca").abs() <= TOLERANCIA).alias("fecha"))
        .select(list(COLUNAS_SALDOS)).cast(COLUNAS_SALDOS)
    )
    return extrato, dias


def periodo(extrato: Extrato) -> tuple[date, date]:
    """O menor e o maior dia entre os lançamentos e os saldos do extrato."""
    dias = pl.concat([extrato.lancamentos["dia"], extrato.saldos["dia"]])
    if dias.is_empty():
        raise LayoutDesconhecido("extrato sem lançamentos nem saldos")
    return dias.min(), dias.max()
