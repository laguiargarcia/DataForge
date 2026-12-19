"""conferencia_saldo.py — conferência pelo saldo (df-z4fh.1): o saldo da conta é o juiz dos lançamentos.

Em raw/accounts o balance de uma conta BANK é o total (conta + aplicação automática). Entre dois snapshots
seguidos (updatedAt distintos), a variação do saldo deve ser a soma dos lançamentos da conta com
de < instante <= ate. A diferença de um intervalo é variacao_saldo - soma_lancamentos: negativa quando falta
um lançamento de saída (ou sobra um de entrada), positiva no caso contrário.

Os lançamentos são os de cleansed.transactions (o conjunto que o relatório soma), menos as linhas de
aplicação/resgate automático (classificacao.eh_aplicacao_automatica, df-7twv.2): movimento interno. O instante de cada um é
a coluna `instante` de cleansed (o `date` completo da coleta mais nova do id, que o raw2cleansed lê com
instante()): sem a hora, um lançamento do fim da tarde cairia do lado errado do sync do mesmo dia. Um `date`
sem hora entra como a meia-noite UTC do dia.

Cada intervalo tem um `estado`:
- fecha: |diferenca| <= TOLERANCIA;
- fecha_com_vizinho: não fecha sozinho, mas forma par com o PRÓXIMO intervalo da conta que também não fecha
  sozinho: a soma das diferenças de um ao outro (as dos que fecham entre os dois incluídas) fica dentro da
  TOLERANCIA, isto é, a diferença acumulada volta ao que era. O banco às vezes move o saldo uma coleta antes
  da data do lançamento, e às vezes há uma coleta sem diferença no meio (df-ssrnq: o dia do saldo
  contraditório de 14/12/2026); cada intervalo entra em no máximo um par;
- em_aberto: o intervalo mais novo da conta, quando não fecha sozinho nem com o anterior que não fecha: o
  par dele ainda pode chegar;
- explicado: um intervalo nao_fecha ou em_aberto que o dono marcou como divergência explicada (df-y26v, a
  tabela explicacoes das edições, via aplicar_explicacoes), enquanto a diferença for a da marcação;
- nao_fecha: o resto.
Saldo contraditório (df-27rx1): um saldo negativo que o cheque especial usado, no mesmo registro do banco
(bankData.overdraftUsedLimit + unarrangedOverdraftAmount), não cobre não existe: o banco não deixa a conta
ficar negativa sem usar o cheque especial. Em 14/12/2026 o Pluggy mandou um saldo assim, e o banco mostrava
zero. O snapshot fica `saldo_contraditorio`, e `saldo_calculado` é o último saldo não contraditório da conta
mais os lançamentos desde ele; num snapshot que não é contraditório é o próprio saldo. Sem um saldo bom antes
(o primeiro snapshot da conta já é contraditório) é nulo, e o saldo do banco vale. Sem os dois campos do
cheque especial (outro banco, ou o registro não os traz) não se sabe, e o saldo vale como veio.

A `diferenca` crua fica sempre na linha, e `coletado_em` é o dia em que o snapshot `ate` chegou pela
primeira vez (a regra do aviso, em functions.py, olha se o snapshot mais novo da conta chegou na rodada).

Só mede: nada aqui altera lançamento nenhum (df-z4fh). Funções puras, sem I/O.
"""
import polars as pl

from ninho.financas.regras.classificacao import eh_aplicacao_automatica

# |diferenca| até aqui fecha. Medido no dado real (notas da df-z4fh.1): de junho a 08/09/2026 um intervalo
# que fecha erra no máximo 0,11 (rendimento da aplicação automática entre a data e o sync) e um par de
# horário soma no máximo 0,16; as quebras reais de setembro e outubro passam de 100. 1,00 deixa folga para
# o rendimento crescer com o saldo sem esconder uma quebra.
TOLERANCIA = 1.00

FECHA, FECHA_COM_VIZINHO, EXPLICADO, EM_ABERTO, NAO_FECHA = (
    "fecha", "fecha_com_vizinho", "explicado", "em_aberto", "nao_fecha")
ESTADOS = (FECHA, FECHA_COM_VIZINHO, EXPLICADO, EM_ABERTO, NAO_FECHA)

# Uma marca de explicado vale enquanto a diferença do intervalo for a marcada, ao centavo (df-y26v).
TOLERANCIA_EXPLICACAO = 0.005

COLUNAS = {
    "account_id": pl.String,
    "de": pl.Datetime("us", "UTC"),
    "ate": pl.Datetime("us", "UTC"),
    "coletado_em": pl.Date,
    "saldo_de": pl.Float64,
    "saldo_ate": pl.Float64,
    "variacao_saldo": pl.Float64,
    "soma_lancamentos": pl.Float64,
    "n_lancamentos": pl.Int64,
    "diferenca": pl.Float64,
    "diferenca_acumulada": pl.Float64,
    "estado": pl.String,
    "saldo_contraditorio": pl.Boolean,
    "saldo_calculado": pl.Float64,
}


def instante(col: str) -> pl.Expr:
    """O instante (UTC) de um texto ISO do Pluggy: com Z, com fuso, sem fuso (UTC) ou só o dia (meia-noite UTC).

    Formato explícito: sem ele o polars adivinha pelo primeiro valor e anula os de outro formato (df-5exw.4)."""
    texto = pl.col(col).str.replace(r"Z$", "+00:00").str.replace(" ", "T")
    com_fuso = (pl.when(texto.str.contains(r"^\d{4}-\d{2}-\d{2}$")).then(texto + "T00:00:00+00:00")
                .when(texto.str.contains(r"[+-]\d\d:\d\d$")).then(texto)
                .otherwise(texto + "+00:00"))
    return com_fuso.str.to_datetime("%Y-%m-%dT%H:%M:%S%.f%:z", time_unit="us", time_zone="UTC", strict=False)


def _campo_bank_data(campo: str) -> pl.Expr:
    # Um número de bankData, que o raw guarda como o texto do dict do Pluggy ({'campo': 1.5, ...}); nulo
    # quando o campo falta ou é None.
    return pl.col("bankData").str.extract(rf"'{campo}': (-?[0-9.]+)").cast(pl.Float64, strict=False)


def _snapshots(accounts_raw: pl.DataFrame) -> pl.DataFrame:
    # Um snapshot por (conta BANK, updatedAt): coletas que repetem o updatedAt são o mesmo snapshot. O saldo
    # é o da coleta mais nova; coletado_em é o dia da primeira coleta que o trouxe (uma coleta que só
    # repete o updatedAt não é snapshot novo). Um snapshot sem updatedAt legível ou sem saldo não tem como
    # entrar na conta.
    # O cheque especial usado vem do bankData da mesma coleta (nulo sem ele; ver saldo contraditório).
    if "bankData" not in accounts_raw.columns:
        accounts_raw = accounts_raw.with_columns(pl.lit(None, dtype=pl.String).alias("bankData"))
    return (
        accounts_raw.filter(pl.col("type") == "BANK")
        .select(
            pl.col("id").alias("account_id"),
            instante("updatedAt").alias("ate"),
            pl.col("balance").cast(pl.Float64, strict=False).alias("saldo_ate"),
            (_campo_bank_data("overdraftUsedLimit") + _campo_bank_data("unarrangedOverdraftAmount"))
            .alias("cheque_usado"),
            pl.col("ingested_at"),
            pl.col("ingested_at").str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False).alias("coletado_em"),
        )
        .drop_nulls(["ate", "saldo_ate"])
        .sort("account_id", "ate", "ingested_at")
        .group_by("account_id", "ate", maintain_order=True)
        .agg(pl.col("saldo_ate").last(), pl.col("cheque_usado").last(), pl.col("coletado_em").min())
        .with_columns(
            ((pl.col("saldo_ate") < -TOLERANCIA) & (pl.col("saldo_ate") + pl.col("cheque_usado") < -TOLERANCIA))
            .fill_null(False).alias("saldo_contraditorio"))
    )


def instantes(transactions: pl.DataFrame) -> pl.DataFrame:
    # id, account_id, instante, amount de cada lançamento de cleansed. Também diz em que intervalo cai cada
    # suspeito (lancamentos_suspeitos.py).
    return transactions.select("id", pl.col("accountId").alias("account_id"), "instante", "amount").drop_nulls()


def _estados(diferencas: list[float]) -> list[str]:
    # Os estados de uma conta, na ordem dos intervalos. Da esquerda para a direita, um intervalo que não
    # fecha sozinho forma par com o próximo que também não fecha sozinho quando a soma das diferenças de um
    # ao outro (as dos que fecham no meio incluídas) fica na tolerância.
    estados = [FECHA if abs(d) <= TOLERANCIA else NAO_FECHA for d in diferencas]
    soltos = [i for i, e in enumerate(estados) if e == NAO_FECHA]
    k = 0
    while k < len(soltos) - 1:
        i, j = soltos[k], soltos[k + 1]
        if abs(sum(diferencas[i:j + 1])) <= TOLERANCIA:
            estados[i] = estados[j] = FECHA_COM_VIZINHO
            k += 2
        else:
            k += 1
    if estados and estados[-1] == NAO_FECHA:
        estados[-1] = EM_ABERTO
    return estados


def conferencia_saldo(accounts_raw: pl.DataFrame, transactions: pl.DataFrame) -> pl.DataFrame:
    """Uma linha por (conta BANK, par de snapshots seguidos) com a diferença entre saldo e lançamentos.

    accounts_raw: raw/accounts de todas as partições (id, type, balance, updatedAt, ingested_at; texto).
    transactions: cleansed.transactions (id, accountId, instante, amount, description).
    """
    snapshots = _snapshots(accounts_raw)
    intervalos = (
        snapshots
        .with_columns(
            pl.col("ate").shift(1).over("account_id").alias("de"),
            pl.col("saldo_ate").shift(1).over("account_id").alias("saldo_de"),
            pl.col("saldo_contraditorio").shift(1).over("account_id").alias("_de_contraditorio"),
        )
        .drop_nulls("de")
    )
    if intervalos.is_empty():
        return pl.DataFrame(schema=COLUNAS)
    # Cada lançamento vai para o primeiro snapshot com ate >= instante: o anterior a ele tem de < instante.
    # O que cai no primeiro snapshot da conta (antes de toda conferência) ou depois do último fica de fora.
    # Os dois lados vão ordenados por instante (por conta, o join_asof não confere a ordem sozinho).
    # A linha de aplicação/resgate automático não entra: o saldo é o total (conta + aplicação), e ela só move
    # dinheiro entre os dois (df-7twv.2).
    somas = (
        instantes(transactions.filter(~eh_aplicacao_automatica()))
        .sort("instante")
        .join_asof(snapshots.select("account_id", "ate").sort("ate"), left_on="instante", right_on="ate",
                   by="account_id", strategy="forward", check_sortedness=False)
        .group_by("account_id", "ate")
        .agg(pl.col("amount").sum().alias("soma_lancamentos"), pl.len().cast(pl.Int64).alias("n_lancamentos"))
    )
    out = (
        intervalos.join(somas, on=["account_id", "ate"], how="left")
        .with_columns(
            pl.col("soma_lancamentos").fill_null(0.0).round(2),
            pl.col("n_lancamentos").fill_null(0),
            (pl.col("saldo_ate") - pl.col("saldo_de")).round(2).alias("variacao_saldo"),
            (pl.col("saldo_ate") - pl.col("saldo_de") - pl.col("soma_lancamentos").fill_null(0.0))
            .round(2).alias("diferenca"),
        )
        .sort("account_id", "ate")
        .with_columns(pl.col("diferenca").cum_sum().over("account_id").round(2).alias("diferenca_acumulada"))
    )
    estados, calculados = [], []
    for _, conta in out.group_by("account_id", maintain_order=True):
        estados += _estados(conta["diferenca"].to_list())
        base = None if conta["_de_contraditorio"][0] else conta["saldo_de"][0]
        calculados += _calculados(base, conta["saldo_ate"].to_list(),
                                  conta["soma_lancamentos"].to_list(), conta["saldo_contraditorio"].to_list())
    return out.with_columns(pl.Series("estado", estados, dtype=pl.String),
                            pl.Series("saldo_calculado", calculados, dtype=pl.Float64),
                            ).select(list(COLUNAS)).cast(COLUNAS)


def _calculados(base: float | None, saldos: list[float], somas: list[float],
                contraditorios: list[bool]) -> list[float | None]:
    # O saldo calculado de cada snapshot de uma conta, na ordem: o do banco quando não é contraditório; senão o
    # calculado do anterior mais os lançamentos do intervalo. O primeiro intervalo parte do saldo_de dele; sem
    # base (o primeiro snapshot da conta já é contraditório) não há o que calcular até chegar um saldo bom.
    calculados, anterior = [], base
    for saldo, soma, contraditorio in zip(saldos, somas, contraditorios, strict=True):
        if not contraditorio:
            anterior = saldo
        elif anterior is not None:
            anterior = round(anterior + soma, 2)
        calculados.append(anterior)
    return calculados


def aplicar_explicacoes(conferencia: pl.DataFrame, explicacoes: pl.DataFrame) -> pl.DataFrame:
    """A conferência com as divergências que o dono explicou (df-y26v) e a coluna `explicacao` (o motivo).

    conferencia: a de conferencia_saldo, já com account_uuid. explicacoes: edicao.ler_explicacoes (conta =
    account_uuid, ate em texto ISO UTC, diferenca da marcação, motivo).
    Um intervalo nao_fecha ou em_aberto vira explicado quando tem marca e a diferença dele ainda é a marcada
    (a até TOLERANCIA_EXPLICACAO); `explicacao` é o motivo nesse caso e nula nos outros. Uma marca de um
    intervalo que fecha, ou cuja diferença mudou, não muda nada: o dinheiro novo volta a acusar.
    """
    marcas = explicacoes.select(
        pl.col("conta").alias("account_uuid"),
        instante("ate").alias("ate"),
        pl.col("diferenca").alias("_marcada"),
        pl.col("motivo").alias("_motivo"),
    ).drop_nulls(["account_uuid", "ate"])
    vale = (pl.col("estado").is_in([NAO_FECHA, EM_ABERTO])
            & ((pl.col("diferenca") - pl.col("_marcada")).abs() <= TOLERANCIA_EXPLICACAO)).fill_null(False)
    return (
        conferencia.join(marcas, on=["account_uuid", "ate"], how="left")
        .with_columns(
            pl.when(vale).then(pl.lit(EXPLICADO)).otherwise(pl.col("estado")).alias("estado"),
            pl.when(vale).then(pl.col("_motivo")).otherwise(pl.lit(None, dtype=pl.String)).alias("explicacao"),
        )
        .drop("_marcada", "_motivo")
    )
