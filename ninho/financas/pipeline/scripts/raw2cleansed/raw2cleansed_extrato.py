# raw2cleansed_extrato.py — task `transform_extrato` (df-z4fh.5, df-5exw.8): os extratos do banco em PDF deixados
# na pasta da conexão `extratos` (ninho-dados/extratos, fora do workspace) viram cleansed.extrato (um lançamento
# por linha), cleansed.extrato_saldos (um saldo do dia por linha, com a conferência: saldo anterior + lançamentos -
# saldo do dia) e cleansed.extrato_arquivos (um PDF lido por linha, com as linhas da lista que ele ignorou), todas
# pelo id de conta do Pluggy (account_id). Roda antes do transform de transações; o dono e o account_uuid entram
# no curated (cleansed2curated_extrato.py). Flat, top-to-bottom.
# Lê os PDFs, cleansed.accounts (uma linha por conta, já pelo id atual de uma conta recriada: df-plnmm) e, quando
# um PDF lido antes fica ruim, as três tabelas que ela mesma gravou na rodada anterior; só grava essas três
# tabelas (inteiras). A leitura está em ninho/financas/conferencias/extrato.py.
# - Pasta vazia ou ausente: grava as tabelas vazias.
# - PDF na pasta e a biblioteca pypdf não instalada: avisa, não mexe nas tabelas (as que já existem ficam como
#   estão, e o que o extrato provou não volta numa rodada) e não falha.
# - Um PDF que não deu para ler (qualquer erro: cifrado, quebrado, outro layout, data impossível) ou cuja
#   agência e conta não casam com exatamente uma conta BANK de cleansed.accounts fica de fora com um aviso (um
#   achado suspicious que nomeia a posição dele); os bons são gravados e a task não falha. Um PDF enviado pela
#   tela fica na conta que o upload escolheu (financas_extratos_enviados, na conexão banco_app, só lida) quando
#   ela está entre as que casam: uma conta conjunta conectada pelas duas pessoas são duas contas BANK com a mesma
#   agência e conta, e o upload escolhe a de quem enviou (df-vbd5o).
# - Um PDF ruim que a rodada anterior leu (está no cleansed.extrato_arquivos dela) mantém a linha dele em
#   extrato_arquivos e volta à junção com os lançamentos e saldos que ganhou naquela rodada, com a mesma data de
#   emissão (df-5exw.8.1): cada dia fica, como entre dois bons, com o arquivo emitido mais tarde, então um PDF
#   bom mais novo ganha o dia e um mais velho não troca o dia pela metade. Um arquivo trocado ou um layout que o
#   leitor deixou de entender não tira da Conferência o que o extrato já provou; o achado continua. Só se a conta
#   dele ainda é uma conta BANK de cleansed.accounts (senão o curated não acharia o dono). Um PDF apagado sai.
# - Dois arquivos com saldos diferentes para o mesmo dia: fica o saldo do arquivo dos lançamentos do dia, o dia
#   sai com divergente verdadeiro em cleansed.extrato_saldos, a task avisa e não falha por isso.
# - No log e no achado, um arquivo é nomeado pela posição na pasta (na ordem do nome) e pelo período, nunca pelo
#   nome: um nome pode trazer o número da conta, e o log pode ser compartilhado. O nome fica em
#   cleansed.extrato_arquivos.
import argparse
import sys
from contextlib import closing
from pathlib import Path

import polars as pl

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.conferencias.extrato import LANCAMENTOS, SALDOS, contas_do_extrato, juntar, ler
from ninho.financas.regras.edicao import abrir_leitura

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # extratos (a pasta dos PDFs)
parser.add_argument("--target", required=True)   # cleansed
args = parser.parse_args()

pasta = _connection_root(args.source)
arquivos = sorted(f for f in pasta.iterdir() if f.is_file() and f.suffix.lower() == ".pdf") if pasta.is_dir() else []
if arquivos and PdfReader is None:
    print(f"extrato: AVISO: {len(arquivos)} PDF(s) na pasta, mas a biblioteca pypdf não está instalada neste "
          "Python: nenhum foi lido e nenhuma tabela foi mexida (é dependência do DataForge: uv sync, ou o deploy "
          "na prod)")
    sys.exit(0)
contas = read_delta_table(args.target, "accounts") if arquivos else None
# arquivo -> a conta que o upload escolheu (a tabela é do servidor, ninho/financas/extratos.py; nasce no 1º upload).
enviados = {}
if arquivos:
    with closing(abrir_leitura(_connection_root("banco_app"))) as conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'financas_extratos_enviados'").fetchone():
            enviados = dict(conn.execute("SELECT arquivo, conta_id FROM financas_extratos_enviados").fetchall())

origem = {"arquivo": pl.String, "emitido_em": pl.Datetime("us"), "account_id": pl.String}
lancamentos = [pl.DataFrame(schema={**origem, **LANCAMENTOS})]
saldos = [pl.DataFrame(schema={**origem, **SALDOS})]
lidos = []    # (arquivo, account_id, emitido_em, lançamentos, saldos, linhas ignoradas) de cada PDF bom e mantido
log = []      # uma linha por PDF bom, sem o nome dele
ruins = []    # (posição, motivo)
nomes_ruins = {}   # nome do arquivo -> posição, dos ruins
for posicao, arquivo in enumerate(arquivos, start=1):
    nome = f"arquivo {posicao} de {len(arquivos)}"
    try:
        lido = ler([pagina.extract_text() for pagina in PdfReader(arquivo).pages])
    except Exception as erro:   # noqa: BLE001 -- any error reading one PDF leaves only that file out and names it
        motivo = f"{type(erro).__name__}: {erro}".replace(str(arquivo), "<arquivo>").replace(arquivo.name, "<arquivo>")
        ruins.append((nome, f"não deu para ler: {motivo}"))
        nomes_ruins[arquivo.name] = nome
        continue
    ids = contas_do_extrato(lido, contas)
    if enviados.get(arquivo.name) in ids:
        ids = [enviados[arquivo.name]]
    if len(ids) != 1:
        ruins.append((nome, f"a agência e a conta do cabeçalho casam com {len(ids)} contas BANK de "
                            "cleansed.accounts (precisa ser 1)"))
        nomes_ruins[arquivo.name] = nome
        continue
    marca = {"arquivo": pl.lit(arquivo.name), "emitido_em": pl.lit(lido.emitido_em), "account_id": pl.lit(ids[0])}
    lancamentos.append(lido.lancamentos.with_columns(**marca))
    saldos.append(lido.saldos.with_columns(**marca))
    lidos.append((arquivo.name, ids[0], lido.emitido_em, lido.lancamentos.height, lido.saldos.height, lido.ignoradas))
    dias_do_arquivo = pl.concat([lido.lancamentos["dia"], lido.saldos["dia"]])
    log.append(f"extrato: {nome} ({dias_do_arquivo.min()} a {dias_do_arquivo.max()}): {lido.lancamentos.height} "
               f"lançamentos, {lido.saldos.height} saldos, {lido.ignoradas} linha(s) ignorada(s)")

mantidos = []
if nomes_ruins and delta_table_exists(args.target, "extrato_arquivos"):
    contas_bank = contas.filter(pl.col("type") == "BANK").select(pl.col("id").alias("account_id"))
    antes = (read_delta_table(args.target, "extrato_arquivos").filter(pl.col("arquivo").is_in(list(nomes_ruins)))
             .join(contas_bank, on="account_id", how="semi"))
    mantidos = antes["arquivo"].to_list()
    emitido = antes.select("arquivo", "emitido_em")
    lancamentos.append(read_delta_table(args.target, "extrato").join(emitido, on="arquivo")
                       .select(*origem, *LANCAMENTOS))
    saldos.append(read_delta_table(args.target, "extrato_saldos").join(emitido, on="arquivo")
                  .select(*origem, "dia", pl.col("saldo_do_dia").alias("saldo")))
    lidos.extend(antes.select("arquivo", "account_id", "emitido_em", "n_lancamentos", "n_saldos",
                              "linhas_ignoradas").rows())

extrato, dias = juntar(pl.concat(lancamentos, how="diagonal_relaxed"), pl.concat(saldos, how="diagonal_relaxed"))
por_arquivo = pl.DataFrame(lidos, orient="row", schema={
    "arquivo": pl.String, "account_id": pl.String, "emitido_em": pl.Datetime("us"), "n_lancamentos": pl.Int64,
    "n_saldos": pl.Int64, "linhas_ignoradas": pl.Int64})

validate(pl.DataFrame(ruins, orient="row", schema={"arquivo": pl.String, "motivo": pl.String}),
         "raw.extratos", EXTRATOS_RUINS_RULES, "arquivo")
validate(extrato, "cleansed.extrato", CLEANSED_EXTRATO_RULES, ["dia", "ordem"])
validate(dias, "cleansed.extrato_saldos", CLEANSED_EXTRATO_SALDOS_RULES, ["dia"])
validate(por_arquivo, "cleansed.extrato_arquivos", CLEANSED_EXTRATO_ARQUIVOS_RULES, ["arquivo"])
write_delta_overwrite(args.target, "extrato", extrato)
write_delta_overwrite(args.target, "extrato_saldos", dias)
write_delta_overwrite(args.target, "extrato_arquivos", por_arquivo)

# Contagens, posições de arquivo e dias só: nunca um valor, uma descrição, uma conta ou o nome de um arquivo,
# porque o log pode ser compartilhado. O primeiro saldo de cada conta não tem anterior (fecha nulo) e não entra
# na conta.
for linha in log:
    print(linha)
divergentes = dias.filter(pl.col("divergente"))["dia"].to_list()
if divergentes:
    print(f"extrato: AVISO: {len(divergentes)} dia(s) com saldos diferentes em arquivos diferentes (fica o saldo "
          "do arquivo dos lançamentos do dia; divergente em cleansed.extrato_saldos):"
          + "".join(f" {d}" for d in divergentes))
nao_fecham = dias.filter(~pl.col("fecha"))["dia"].to_list()
lidos_agora = len(lidos) - len(mantidos)
print(f"extrato: {lidos_agora} arquivo(s) lido(s), {extrato.height} lançamentos, {dias.height} saldos do dia, "
      f"{len(nao_fecham)} dia(s) que não fecham" + "".join(f" {d}" for d in nao_fecham))
if ruins:
    print(f"extrato: AVISO: {len(ruins)} arquivo(s) ruim(ns) ficaram de fora: "
          + "; ".join(f"{nome}: {motivo}" for nome, motivo in ruins))
if mantidos:
    print(f"extrato: AVISO: {len(mantidos)} desses arquivo(s) ruim(ns) já tinham sido lidos e mantêm as linhas da "
          "rodada anterior, nos dias em que são os emitidos mais tarde: "
          + ", ".join(nome for arquivo, nome in nomes_ruins.items() if arquivo in mantidos))
