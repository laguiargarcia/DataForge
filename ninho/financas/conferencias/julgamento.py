"""julgamento.py — o juízo de cada lançamento do Pluggy (df-5exw): quais ids valem (vivos) e quais saem (saídas),
cada saída com o seu motivo e, quando é o mesmo lançamento de outro id, o id vivo por quem ela vale.

Sumir da coleta nunca tira um lançamento sozinho (R1). Os passos, nesta ordem:

0. Normalização: a versão de cada id é a da coleta mais nova; primeira_coleta e ultima_coleta são a primeira e
   a última coleta que trouxeram o id. A coleta é o ingested_at do raw (o instante, ou o dia nas coletas antigas,
   que ordena antes de qualquer instante do mesmo dia).
1. Identidade: grupos de ids que são o mesmo lançamento, por duas arestas:
   - gêmeos de conta recriada (gemeos): a conta que o Pluggy recriou traz a janela de novo sob ids novos;
   - substituição (R2): P é PENDING e parou de vir (P.ultima_coleta < a última coleta da conta); L tem qualquer
     status (cobre o pendente recriado), mesma conta e valor, apareceu quando P já não vinha
     (L.primeira_coleta >= P.ultima_coleta) e o dia dele no fuso do banco fica entre o de P -1 e +8
     (JANELA_SUBSTITUICAO); o par é único nos dois sentidos (o ambíguo não casa e, parado, acaba vencendo).
   O grupo é a classe de união das arestas. O vivo do grupo segue uma ordem fixa: o da conta atual (o id veio
   pela conta de hoje, não por uma recriada); senão o POSTED; senão o de primeira_coleta mais nova; empatando,
   o maior id. Os outros saem com vale_como = o vivo: GEMEO_DE_CONTA o que veio por outro id da conta,
   SUBSTITUIDO o que veio pelo mesmo.
2. Pendente vencido: um vivo PENDING que não vem há VENCE_DIAS dias (da última aparição até a coleta mais
   nova) e faltou em ao menos VENCE_COLETAS coletas da conta sai, com vale_como nulo. É motivo da fila: a
   pessoa vê o aviso.

Invariante: toda cadeia vale_como termina num vivo ou numa saída com vale_como nulo (o grupo cujo vivo venceu).
Função pura, sem I/O.
"""
import polars as pl

from ninho.financas.conferencias.veredito_extrato import FUSO

GEMEO_DE_CONTA = "gemeo_de_conta"
SUBSTITUIDO = "substituido"
PENDENTE_VENCIDO = "pendente_vencido"

# O lançado cai no dia do pendente até 8 dias depois; -1 porque o pendente pode levar o dia seguinte.
JANELA_SUBSTITUICAO = (-1, 8)
VENCE_DIAS = 8
VENCE_COLETAS = 2

SAIDAS_COLUNAS = {"id": pl.Utf8, "saida": pl.Utf8, "vale_como": pl.Utf8}


def gemeos(versoes: pl.DataFrame) -> pl.DataFrame:
    """Os lançamentos que são uma segunda cópia de outro depois que o Pluggy recriou a conta (df-plnmm), cada um
    com o id que ele copia (id, vale_como).

    `versoes` tem todas as linhas do raw de cada id: id, accountId (o id atual da conta), original_account (o id
    da conta com que a linha veio), date, amount, description, status, ingested_at. Cada id de conta que a conta
    já teve é uma geração: a atual primeiro, depois as outras da coleta mais nova para trás. Um lançamento é
    gêmeo quando uma geração mais nova tem, ou já teve, um de mesmo dia, valor e descrição; repetições contam,
    então duas compras iguais no mesmo dia sob o id velho e uma sob o novo deixam uma das velhas. Toda versão do
    raw conta, não só a mais nova: quando o Pluggy reescreve depois a descrição do id novo, a cópia velha continua
    gêmea. O que só o id velho tem (os dias antes da janela nova, ou uma linha que o Pluggy não trouxe de novo)
    não é gêmeo, nem nenhum id que a conta atual já trouxe. Numa geração, os ids de uma chave contam do que veio
    por último ao que parou antes e, empatando, o lançado antes do pendente: o pendente que parou não leva a vez
    do lançado que a conta nova trouxe de novo. O n-ésimo gêmeo de uma chave vale como o n-ésimo da geração mais
    nova que tem n da mesma chave, que por isso nunca é gêmeo.
    """
    chave = ["accountId", "date", "amount", "description"]
    geracoes = (
        versoes.group_by("accountId", "original_account")
        .agg(pl.col("ingested_at").max().alias("ultima"))
        .with_columns((pl.col("original_account") != pl.col("accountId")).alias("velha"))
        .sort(["accountId", "velha", "ultima", "original_account"], descending=[False, False, True, False])
        .with_columns(pl.int_range(pl.len()).over("accountId").alias("geracao"))
        .select("accountId", "original_account", "geracao")
    )
    contados = (
        versoes.with_columns(pl.col("ingested_at").max().over("id").alias("ultima_do_id"),
                             (pl.col("status") == "POSTED").any().over("id").alias("lancado"))
        .join(geracoes, on=["accountId", "original_account"], nulls_equal=True)
        .unique(["id", "geracao", *chave])
        .sort(["ultima_do_id", "lancado", "id"], descending=[True, True, False])
        .with_columns((pl.int_range(pl.len()).over([*chave, "geracao"]) + 1).alias("n"))
    )
    da_conta_atual = contados.filter(pl.col("geracao") == 0)["id"]
    return (
        contados.join(contados.select(*chave, "n", pl.col("geracao").alias("geracao_viva"),
                                      pl.col("id").alias("vale_como")),
                      on=[*chave, "n"], nulls_equal=True)
        .filter((pl.col("geracao_viva") < pl.col("geracao")) & ~pl.col("id").is_in(da_conta_atual.implode()))
        .sort("id", "geracao_viva", "vale_como")
        .unique("id", keep="first", maintain_order=True)
        .select("id", "vale_como")
    )


def _dia_do_banco() -> pl.Expr:
    # Um instante à meia-noite UTC é um lançamento só com o dia: o dia é o date.
    meia_noite = pl.col("date").cast(pl.Datetime("us")).dt.replace_time_zone("UTC")
    return (pl.when(pl.col("instante") == meia_noite).then(pl.col("date"))
            .otherwise(pl.col("instante").dt.convert_time_zone(FUSO).dt.date()))


def _substituicoes(lancamentos: pl.DataFrame, ultima_da_conta: pl.DataFrame) -> pl.DataFrame:
    # Os pares (id do pendente, id que o substituiu), únicos nos dois sentidos.
    antes, depois = JANELA_SUBSTITUICAO
    parados = (lancamentos.filter(pl.col("status") == "PENDING").join(ultima_da_conta, on="accountId")
               .filter(pl.col("ultima_coleta") < pl.col("ultima_da_conta")))
    pares = (
        parados.select("accountId", "amount", "id", pl.col("ultima_coleta").alias("parou"), pl.col("dia").alias("dia_p"))
        .join(lancamentos.select("accountId", "amount", pl.col("id").alias("outro"), "primeira_coleta", "dia"),
              on=["accountId", "amount"])
        .filter((pl.col("outro") != pl.col("id")) & (pl.col("primeira_coleta") >= pl.col("parou"))
                & pl.col("dia").is_between(pl.col("dia_p") + pl.duration(days=antes),
                                           pl.col("dia_p") + pl.duration(days=depois)))
    )
    return pares.filter((pl.len().over("id") == 1) & (pl.len().over("outro") == 1)).select("id", "outro")


def _grupos(arestas: list[tuple[str, str]]) -> pl.DataFrame:
    # Cada id de alguma aresta com a raiz da sua classe de união (id, grupo).
    pai: dict[str, str] = {}

    def raiz(x: str) -> str:
        while pai.setdefault(x, x) != x:
            x = pai[x]
        return x

    for a, b in arestas:
        pai[raiz(a)] = raiz(b)
    return pl.DataFrame({"id": list(pai), "grupo": [raiz(x) for x in pai]}, schema={"id": pl.Utf8, "grupo": pl.Utf8})


def julgar(versoes: pl.DataFrame, coleta_mais_nova: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(vivos, saidas) de todos os ids de `versoes`, disjuntos.

    `versoes` tem todas as linhas do raw (uma por id e coleta), com a conta já no id atual: id, accountId,
    original_account, date, instante (UTC), amount, description, status, ingested_at. `coleta_mais_nova` é o
    ingested_at da coleta mais nova, o "hoje" do vencido. vivos: a versão mais nova de cada id que vale, com
    primeira_coleta e ultima_coleta. saidas: id, saida (o motivo) e vale_como (o id vivo do grupo, ou nulo).
    """
    coletas = versoes.select("accountId", "ingested_at").unique()
    ultima_da_conta = coletas.group_by("accountId").agg(pl.col("ingested_at").max().alias("ultima_da_conta"))
    presenca = versoes.group_by("id").agg(pl.col("ingested_at").min().alias("primeira_coleta"),
                                          pl.col("ingested_at").max().alias("ultima_coleta"))
    lancamentos = (versoes.sort("ingested_at", descending=True, maintain_order=True)
                   .unique("id", keep="first", maintain_order=True)
                   .join(presenca, on="id")
                   .with_columns(_dia_do_banco().alias("dia")))

    arestas = [*gemeos(versoes).iter_rows(), *_substituicoes(lancamentos, ultima_da_conta).iter_rows()]
    ordem = [pl.col("original_account") == pl.col("accountId"), pl.col("status") == "POSTED", "primeira_coleta", "id"]
    membros = lancamentos.join(_grupos(arestas), on="id").sort(ordem, descending=True)
    vivo_do_grupo = membros.group_by("grupo").agg(pl.col("id").first().alias("vale_como"),
                                                  pl.col("original_account").first().alias("conta_do_vivo"))
    mesmos = (membros.join(vivo_do_grupo, on="grupo").filter(pl.col("id") != pl.col("vale_como"))
              .select("id", pl.when(pl.col("original_account") != pl.col("conta_do_vivo")).then(pl.lit(GEMEO_DE_CONTA))
                      .otherwise(pl.lit(SUBSTITUIDO)).alias("saida"), "vale_como"))

    restam = lancamentos.filter(~pl.col("id").is_in(mesmos["id"].implode()))
    ultimo_dia = pl.col("ultima_coleta").str.slice(0, 10).str.to_date()
    faltou = (restam.filter(pl.col("status") == "PENDING").select("id", "accountId", "ultima_coleta")
              .join(coletas, on="accountId").filter(pl.col("ingested_at") > pl.col("ultima_coleta"))
              .group_by("id", "ultima_coleta").agg(pl.len().alias("coletas_sem")))
    vencidos = (faltou.filter((pl.col("coletas_sem") >= VENCE_COLETAS)
                              & ((pl.lit(coleta_mais_nova[:10]).str.to_date() - ultimo_dia).dt.total_days() >= VENCE_DIAS))
                .select("id", pl.lit(PENDENTE_VENCIDO).alias("saida"), pl.lit(None, dtype=pl.Utf8).alias("vale_como")))

    saidas = pl.concat([mesmos, vencidos]).cast(SAIDAS_COLUNAS).sort("id")
    vivos = restam.filter(~pl.col("id").is_in(vencidos["id"].implode())).drop("dia").sort("id")
    return vivos, saidas
