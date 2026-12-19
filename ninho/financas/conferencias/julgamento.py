"""julgamento.py — o juízo de cada lançamento do Pluggy (df-5exw): quais ids valem (vivos) e quais saem (saídas),
cada saída com o seu motivo e, quando é o mesmo lançamento de outro id, o id vivo por quem ela vale.

Sumir da coleta nunca tira um lançamento sozinho (R1). Os passos, nesta ordem:

0. Normalização: a versão de cada id é a da coleta mais nova; primeira_coleta e ultima_coleta são a primeira e
   a última coleta que trouxeram o id. A coleta é o ingested_at do raw (o instante, ou o dia nas coletas antigas,
   que ordena antes de qualquer instante do mesmo dia).
1. Identidade: grupos de ids que são o mesmo lançamento, por duas arestas:
   - gêmeos de conta recriada (gemeos): a conta que o Pluggy recriou traz a janela de novo sob ids novos;
   - substituição (R2): P é PENDING e parou de vir (P.ultima_coleta < a última coleta da conta); L tem qualquer
     status (cobre o pendente recriado), mesma conta e valor, apareceu depois da última coleta de P (ter vindo
     junto com P é ser outro lançamento; numa coleta antiga, só com o dia, o mesmo dia conta como depois,
     porque ela juntava as rodadas do dia) e o dia dele no fuso do banco fica entre o de P -1 e +8
     (JANELA_SUBSTITUICAO). Dos candidatos de P contam só os da primeira coleta em que aparece algum (o
     sucessor imediato: a cadeia pendente -> pendente recriado -> lançado casa elo por elo), e o par é único
     nos dois sentidos. Na dúvida, não junta: o ambíguo não casa, conta até vencer e a pessoa decide na fila.
   A substituição vem depois dos gêmeos e é entre lançamentos: os gêmeos de um são um candidato só (o que seria
   o vivo deles), com a primeira e a última coleta de todos; o lançado que a conta recriada trouxe de novo não
   "apareceu" na recriação. A terceira aresta é a da pessoa (R4): "são o mesmo" junta o lançamento a `mesmo_que`
   (só entre ids que o raw tem). O grupo é a classe de união das arestas. O vivo do grupo segue uma ordem fixa:
   o POSTED (lançado não volta a ser pendente, nem pela escolha da pessoa: Lucas, 2026-12-14); senão a escolha
   da pessoa (o id que ela disse ser o mesmo que outro só é o vivo se nenhum outro do grupo pode ser: assim o
   que depois substitui o que ela escolheu ainda o substitui); senão o da conta atual (o id veio pela conta de
   hoje, não por uma recriada); senão o visto por último (ultima_coleta mais nova: o pendente que ainda vem
   fica); senão o de primeira_coleta mais nova; empatando, o maior id. Os outros saem com vale_como = o vivo:
   MESMO_QUE um dos dois ids que a pessoa disse serem o mesmo, GEMEO_DE_CONTA o gêmeo de conta recriada (ou o
   par dele) que veio por outro id da conta que o vivo, SUBSTITUIDO o resto.
2. Decisões de existência da pessoa (R4), sobre o grupo: a decisão sobre qualquer id dele vale para o vivo, e só
   enquanto o estado do vivo (status e valor) for o que ela viu. "Não é real" tira o grupo: o vivo sai com
   NAO_E_REAL e vale_como nulo (um pendente recriado com id novo continua fora). Com o estado mudado (o pendente
   virou lançado) a decisão não vale: o vivo fica e vai para a fila (conflito_decisao). "É real" protege o grupo
   só do motivo a que respondeu (motivo_respondido é o motivo da saída que ele barra: PENDENTE_VENCIDO aqui,
   COPIA_NA_FATURA no raw2cleansed); barrado, o motivo não gera nada, e com o estado mudado ele não protege.
3. Pendente vencido: um vivo PENDING cujo grupo não vem há VENCE_DIAS dias (da última aparição de qualquer id
   do grupo até a coleta mais nova) e faltou em coletas da conta de ao menos VENCE_COLETAS dias distintos sai,
   com vale_como nulo (o lançado que ainda vem segura o pendente que a pessoa escolheu como o mesmo). É
   motivo da fila: a pessoa vê o aviso.

Invariante: toda cadeia vale_como termina num vivo ou numa saída com vale_como nulo (o grupo cujo vivo venceu
ou que a pessoa disse não ser real).
Função pura, sem I/O.
"""
import polars as pl

from ninho.financas.conferencias.veredito_extrato import dia_do_banco
from ninho.financas.regras.edicao import E_REAL, NAO_E_REAL, SAO_O_MESMO

GEMEO_DE_CONTA = "gemeo_de_conta"
SUBSTITUIDO = "substituido"
PENDENTE_VENCIDO = "pendente_vencido"
MESMO_QUE = "mesmo_que"               # o id que a pessoa disse ser o mesmo que outro
CONFLITO_DECISAO = "conflito_decisao"   # o "não é real" que deixou de valer porque o estado mudou (fila)
COPIA_NA_FATURA = "copia_na_fatura"   # a cópia que a fatura prova (copias_pela_fatura, aplicada pelo raw2cleansed)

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
    não é gêmeo, nem nenhum id que a conta atual já trouxe, nem o pendente que parou antes da última coleta da
    sua geração: ele já foi substituído ou largado, e a substituição o liga ao sucessor (df-iymta). O lançado que
    parou segue podendo ser gêmeo: o Pluggy larga lançado que o banco ainda tem (R1), a recriação o traz de novo,
    e a substituição não liga lançado. Numa geração, os ids de uma chave contam do que veio
    por último ao que parou antes e, empatando, o lançado antes do pendente e o que apareceu depois antes do que
    já vinha: o pendente que parou não leva a vez do lançado que a conta nova trouxe de novo, nem o pendente
    substituído a do recriado que veio no mesmo dia (df-3hne2). Os gêmeos de uma chave, nessa ordem, tomam cada um o seu par em
    cada geração mais nova, o que apareceu primeiro entre os que ainda não têm cópia e, empatando, o do mesmo
    status que a cópia (Lucas, 2026-12-14: o pendente da conta velha é o pendente que a recriação trouxe, não o
    lançado que veio junto); vale como o par da geração mais próxima da sua que lhe deu um, não o da
    conta atual: com três gerações, a cópia da mais velha não herda a presença do pendente da atual, e o que
    a do meio substituiu se liga pela substituição (df-mlv8r). A cópia volta na recriação, e o
    id que veio depois (um pendente recriado ou o lançado dele) é outro elo, que a substituição julga.
    """
    chave = ["accountId", "date", "amount", "description"]
    geracoes = (
        versoes.group_by("accountId", "original_account")
        .agg(pl.col("ingested_at").max().alias("ultima"))
        .with_columns((pl.col("original_account") != pl.col("accountId")).alias("velha"))
        .sort(["accountId", "velha", "ultima", "original_account"], descending=[False, False, True, False])
        .with_columns(pl.int_range(pl.len()).over("accountId").alias("geracao"))
        .select("accountId", "original_account", "geracao", "ultima")
    )
    ids = (
        versoes.with_columns(pl.col("ingested_at").min().over("id").alias("primeira_do_id"),
                             pl.col("ingested_at").max().over("id").alias("ultima_do_id"),
                             (pl.col("status") == "POSTED").any().over("id").alias("lancado"))
        .join(geracoes, on=["accountId", "original_account"], nulls_equal=True)
        .unique(["id", "geracao", *chave])
    )
    por_chave: dict[tuple, list[dict]] = {}
    for par in ids.sort("primeira_do_id", "id").iter_rows(named=True):
        por_chave.setdefault((*(par[c] for c in chave), par["geracao"]), []).append(par)
    da_conta_atual = set(ids.filter(pl.col("geracao") == 0)["id"])
    livres: dict[tuple, list[dict]] = {}   # os pares ainda sem cópia, por geração da cópia, chave e geração do par
    achados = []
    for copia in (ids.filter((pl.col("ultima_do_id") == pl.col("ultima")) | pl.col("lancado"))
                  .sort(["ultima_do_id", "lancado", "primeira_do_id", "id"], descending=[True, True, True, False])
                  .iter_rows(named=True)):
        k = tuple(copia[c] for c in chave)
        for geracao_viva in range(copia["geracao"]):
            fila = livres.setdefault((copia["geracao"], *k, geracao_viva), list(por_chave.get((*k, geracao_viva), [])))
            if not fila:
                continue
            par = next((p for p in fila if p["primeira_do_id"] == fila[0]["primeira_do_id"]
                        and p["lancado"] == copia["lancado"]), fila[0])
            fila.remove(par)
            if copia["id"] not in da_conta_atual:
                achados.append((copia["id"], geracao_viva, par["id"]))
    return (
        pl.DataFrame(achados, schema={"id": pl.Utf8, "geracao_viva": pl.Int64, "vale_como": pl.Utf8}, orient="row")
        .sort("id", "geracao_viva", "vale_como", descending=[False, True, False])
        .unique("id", keep="first", maintain_order=True)
        .select("id", "vale_como")
    )


def _substituicoes(lancamentos: pl.DataFrame, ultima_da_conta: pl.DataFrame) -> pl.DataFrame:
    # Os pares (id do pendente, id que o substituiu): entre os candidatos de P, só os que apareceram primeiro
    # depois que ele parou; e únicos nos dois sentidos.
    antes, depois = JANELA_SUBSTITUICAO
    parados = (lancamentos.filter(pl.col("status") == "PENDING").join(ultima_da_conta, on="accountId")
               .filter(pl.col("ultima_coleta") < pl.col("ultima_da_conta")))
    pares = (
        parados.select("accountId", "amount", "id", pl.col("ultima_coleta").alias("parou"), pl.col("dia").alias("dia_p"))
        .join(lancamentos.select("accountId", "amount", pl.col("id").alias("outro"), "primeira_coleta", "dia"),
              on=["accountId", "amount"])
        .filter((pl.col("outro") != pl.col("id"))
                & ((pl.col("primeira_coleta") > pl.col("parou"))
                   | ((pl.col("primeira_coleta") == pl.col("parou")) & ~pl.col("parou").str.contains("T")))
                & pl.col("dia").is_between(pl.col("dia_p") + pl.duration(days=antes),
                                           pl.col("dia_p") + pl.duration(days=depois)))
        .filter(pl.col("primeira_coleta") == pl.col("primeira_coleta").min().over("id"))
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


def julgar(versoes: pl.DataFrame, decisoes: pl.DataFrame, coleta_mais_nova: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(vivos, saidas) de todos os ids de `versoes`, disjuntos.

    `versoes` tem todas as linhas do raw (uma por id e coleta), com a conta já no id atual: id, accountId,
    original_account, date, instante (UTC), amount, description, status, ingested_at. `decisoes` são as da
    pessoa (edicao.SCHEMA_DECISOES), por transacao_id. `coleta_mais_nova` é o ingested_at da coleta mais nova, o
    "hoje" do vencido. vivos: a versão mais nova de cada id que vale, com primeira_coleta, ultima_coleta,
    protegido_de (os motivos de que um "é real" que vale protege o grupo) e conflito_decisao. saidas: id, saida
    (o motivo) e vale_como (o id vivo do grupo, ou nulo).
    """
    coletas = versoes.select("accountId", "ingested_at").unique()
    ultima_da_conta = coletas.group_by("accountId").agg(pl.col("ingested_at").max().alias("ultima_da_conta"))
    presenca = versoes.group_by("id").agg(pl.col("ingested_at").min().alias("primeira_coleta"),
                                          pl.col("ingested_at").max().alias("ultima_coleta"))
    lancamentos = (versoes.sort("ingested_at", descending=True, maintain_order=True)
                   .unique("id", keep="first", maintain_order=True)
                   .join(presenca, on="id")
                   .with_columns(dia_do_banco().alias("dia")))

    conhecidos = lancamentos["id"].implode()
    da_pessoa = decisoes.filter((pl.col("decisao") == SAO_O_MESMO) & pl.col("transacao_id").is_in(conhecidos)
                                & pl.col("mesmo_que").is_in(conhecidos))
    disse_que_sai = da_pessoa["transacao_id"].implode()
    escolhidos = da_pessoa["mesmo_que"].implode()
    ordem = [pl.col("status") == "POSTED", ~pl.col("id").is_in(disse_que_sai),
             pl.col("original_account") == pl.col("accountId"), "ultima_coleta", "primeira_coleta", "id"]
    gemeo = gemeos(versoes)
    com_gemeo = pl.concat([gemeo["id"], gemeo["vale_como"]]).implode()
    # A substituição é entre lançamentos: os gêmeos de um lançamento são um candidato só, com a presença de todos.
    classes = (lancamentos.join(_grupos(list(gemeo.iter_rows())), on="id", how="left")
               .with_columns(pl.coalesce("grupo", "id").alias("grupo")))
    presenca_da_classe = classes.group_by("grupo").agg(pl.col("primeira_coleta").min(), pl.col("ultima_coleta").max())
    por_classe = (classes.sort(ordem, descending=True).unique("grupo", keep="first", maintain_order=True)
                  .drop("primeira_coleta", "ultima_coleta").join(presenca_da_classe, on="grupo"))
    arestas = [*gemeo.iter_rows(), *_substituicoes(por_classe, ultima_da_conta).iter_rows(),
               *da_pessoa.select("transacao_id", "mesmo_que").iter_rows()]
    membros = lancamentos.join(_grupos(arestas), on="id").sort(ordem, descending=True)
    vivo_do_grupo = membros.group_by("grupo").agg(pl.col("id").first().alias("vale_como"),
                                                  pl.col("original_account").first().alias("conta_do_vivo"))
    mesmos = (membros.join(vivo_do_grupo, on="grupo").filter(pl.col("id") != pl.col("vale_como"))
              .select("id", pl.when(pl.col("id").is_in(disse_que_sai) | pl.col("id").is_in(escolhidos))
                      .then(pl.lit(MESMO_QUE))
                      .when(pl.col("id").is_in(com_gemeo) & (pl.col("original_account") != pl.col("conta_do_vivo")))
                      .then(pl.lit(GEMEO_DE_CONTA)).otherwise(pl.lit(SUBSTITUIDO)).alias("saida"), "vale_como"))
    restam = lancamentos.filter(~pl.col("id").is_in(mesmos["id"].implode()))

    # As decisões de existência, cada uma no vivo do grupo do id decidido, valem com o estado que a pessoa viu.
    vivo_do_id = pl.concat([mesmos.select("id", "vale_como"), restam.select("id", pl.col("id").alias("vale_como"))])
    decididas = (decisoes.filter(pl.col("decisao") != SAO_O_MESMO)
                 .join(vivo_do_id, left_on="transacao_id", right_on="id")
                 .join(restam.select(pl.col("id").alias("vale_como"), "status", "amount"), on="vale_como")
                 .with_columns((pl.col("status").eq_missing(pl.col("status_visto"))
                                & (pl.col("amount").round(2) == pl.col("valor_visto").round(2))).alias("vale")))
    nao_e_real = decididas.filter(pl.col("decisao") == NAO_E_REAL)
    nao_existem = nao_e_real.filter("vale")["vale_como"].unique().implode()
    em_conflito = nao_e_real.filter(~pl.col("vale_como").is_in(nao_existem))["vale_como"].implode()
    protecao = (decididas.filter((pl.col("decisao") == E_REAL) & pl.col("vale"))
                .group_by(pl.col("vale_como").alias("id")).agg(pl.col("motivo_respondido").unique().sort().alias("protegido_de")))
    restam = (restam.filter(~pl.col("id").is_in(nao_existem)).join(protecao, on="id", how="left")
              .with_columns(pl.col("protegido_de").fill_null(pl.lit([], dtype=pl.List(pl.Utf8))),
                            pl.col("id").is_in(em_conflito).alias(CONFLITO_DECISAO)))
    nao_reais = lancamentos.filter(pl.col("id").is_in(nao_existem)).select(
        "id", pl.lit(NAO_E_REAL).alias("saida"), pl.lit(None, dtype=pl.Utf8).alias("vale_como"))

    # O vencido é do lançamento: conta a última aparição de qualquer id do grupo (o vivo que a pessoa escolheu
    # pode ser um pendente parado enquanto o lançado do grupo ainda vem).
    visto_no_grupo = (mesmos.join(presenca, on="id").group_by(pl.col("vale_como").alias("id"))
                      .agg(pl.col("ultima_coleta").max().alias("do_grupo")))
    ultimo_dia = pl.col("ultima_coleta").str.slice(0, 10).str.to_date()
    faltou = (restam.filter((pl.col("status") == "PENDING") & ~pl.col("protegido_de").list.contains(PENDENTE_VENCIDO))
              .join(visto_no_grupo, on="id", how="left")
              .select("id", "accountId", pl.when(pl.col("do_grupo") > pl.col("ultima_coleta")).then("do_grupo")
                      .otherwise("ultima_coleta").alias("ultima_coleta"))
              .join(coletas, on="accountId").filter(pl.col("ingested_at") > pl.col("ultima_coleta"))
              .group_by("id", "ultima_coleta").agg(pl.col("ingested_at").str.slice(0, 10).n_unique().alias("dias_sem")))
    vencidos = (faltou.filter((pl.col("dias_sem") >= VENCE_COLETAS)
                              & ((pl.lit(coleta_mais_nova[:10]).str.to_date() - ultimo_dia).dt.total_days() >= VENCE_DIAS))
                .select("id", pl.lit(PENDENTE_VENCIDO).alias("saida"), pl.lit(None, dtype=pl.Utf8).alias("vale_como")))

    saidas = pl.concat([mesmos, nao_reais, vencidos]).cast(SAIDAS_COLUNAS).sort("id")
    vivos = restam.filter(~pl.col("id").is_in(vencidos["id"].implode())).drop("dia").sort("id")
    return vivos, saidas
