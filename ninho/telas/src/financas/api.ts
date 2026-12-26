// Cliente das rotas de finanças do servidor do ninho (ninho/servidor/app.py). A página vem do mesmo
// servidor, e a sessão de quem entrou vai num cookie que o navegador manda sozinho em cada pedido
// daqui (src/pedido.ts).

import type { Parte } from '../guarda/leitura'
import { pedir as pedirAoServidor, segmento } from '../pedido'

/** Uma linha de fact_transaction_classified, com as colunas de ninho/financas/leitura.py (COLUNAS) e o banco.
 * O dinheiro vem em reais, número JSON (Float64 da tabela): exato no centavo bem além de qualquer
 * valor desta casa; a tela só arredonda para 2 casas ao mostrar (brl em formato.ts). */
export type Transacao = {
  id: string
  date: string
  anomes_key: number
  description_normalized: string
  amount_signed: number
  account_type: string
  categoria: string | null
  subcategoria: string | null
  corrigida: boolean
  /** O banco da conta (a instituição em dim_account), ou null quando a conta não está lá. */
  banco: string | null
  /** O lançamento já foi conferido por quem é dono dele (df-8ghce.2). */
  revisado: boolean
}
export type Categoria = { subcategoria: string; categoria: string; tipo: string }
export type Correcao = { transacao_id: string; subcategoria: string }
export type Regra = { padrao: string; subcategoria: string }
export type Edicoes = {
  versao: number
  versao_aplicada: number | null
  pendente: boolean
  correcoes: Correcao[]
  categorias: Categoria[]
  regras: Regra[]
  tipos: string[]
}
/** O que uma regra recém-salva faz nas transações publicadas: quantas casam, em quantas ela é a mais
 * longa (`vence`) e quantas dessas o portão de direção barra (`barradas`). */
export type Efeito = { casa: number; vence: number; barradas: number }
/** O estado de uma execução, como o motor responde (`dataforge run-state`). */
export type Execucao = {
  run_id: string
  state: string
  finished_at?: string | null
  failed_task?: string | null
  reason?: string | null
}

const pedir = <T>(metodo: string, caminho: string, corpo?: unknown) =>
  pedirAoServidor<T>(metodo, `api/financas/${caminho}`, corpo)

/** De quem uma leitura pede as linhas: null é quem entrou (sem ?pessoa=); o admin pede o id de outra pessoa
 * ou `sem-dono` (src/financas/deQuem.ts). Só as sete leituras abaixo levam a pessoa: toda escrita vai sem. */
export type DeQuem = string | null
export function comPessoa(caminho: string, pessoa: DeQuem): string {
  if (pessoa === null) return caminho
  const juntar = caminho.includes('?') ? '&' : '?'
  return `${caminho}${juntar}pessoa=${encodeURIComponent(pessoa)}`
}

/** Todas as transações da pessoa, de todos os meses, da mais nova à mais antiga (df-65be2). */
export const lerTransacoes = (pessoa: DeQuem) =>
  pedir<{ transacoes: Transacao[] }>('GET', comPessoa('transacoes', pessoa)).then(c => c.transacoes)
export const lerMeses = (pessoa: DeQuem) => pedir<{ meses: string[] }>('GET', comPessoa('meses', pessoa)).then(c => c.meses)
export const lerEdicoes = (pessoa: DeQuem) => pedir<Edicoes>('GET', comPessoa('edicoes', pessoa))
export const corrigir = (id: string, subcategoria: string) =>
  pedir<Correcao>('PUT', 'correcoes', { transacao_id: id, subcategoria })
export const desfazer = (id: string) => pedir<void>('DELETE', 'correcoes', { transacao_id: id })
export const pedirAplicar = () => pedir<Execucao>('POST', 'aplicar')
/** A resposta de POST /coleta (ninho/financas/aplicar.py::coletar_pela_tela): a rodada a seguir pelo `andamento`, ou
 * null; `motivo` null é uma rodada pedida agora, 'recente' a de menos de 10 minutos atrás, 'ocupado' outra rodada
 * segurando o pipeline (nada entra na fila). */
export type PedidoDeColeta = { run_id: string | null; motivo: 'recente' | 'ocupado' | null }
/** A checagem que a tela de Finanças pede ao abrir: coleta só se o Pluggy tem dado novo, no máximo uma a cada 10 minutos. */
export const pedirColetaDaTela = () => pedir<PedidoDeColeta>('POST', 'coleta', { origem: 'tela' })
/** O estado da execução; com `esperar` (segundos), o servidor só responde quando ela acaba ou o tempo passa. */
export const andamento = (runId: string, esperar: number) =>
  pedir<Execucao>('GET', `aplicar/${segmento(runId)}?esperar=${esperar}`)

/** Uma transação de caixa de uma categoria do resumo; `valor` positivo é o que saiu. */
export type SaidaDoResumo = { id: string; date: string; nome: string; valor: number; conta: string }
/** Uma categoria de saída: `parcela` é a fração do que saiu (null se nada saiu) e `largura`, de 0 a 1, a fração da maior categoria. */
export type CategoriaDoResumo = {
  grupo: string
  categoria: string
  valor: number
  parcela: number | null
  largura: number
  transacoes: SaidaDoResumo[]
}
/** O resumo de um mês ou de um período, pronto do servidor (ninho/financas/leitura.py::resumo); sem dados, os números são null e a lista é vazia. */
export type Resumo = {
  mes: string
  entrou: number | null
  saiu: number | null
  sobrou: number | null
  fatura: number | null
  na_conta: number | null
  /** O na_conta conta o saldo calculado de uma conta cujo saldo o banco contradisse (df-27rx1). */
  na_conta_corrigido: boolean
  /** Um saldo do na_conta não fecha com os lançamentos e não foi corrigido: só um aviso (df-19vnu). */
  na_conta_nao_fecha: boolean
  investido: number | null
  categorias: CategoriaDoResumo[]
}
function caminhoDoResumo(de: string, ate: string, pessoa: DeQuem): string {
  const final = ate === de ? '' : `&ate=${ate}`
  return comPessoa(`resumo?mes=${de}${final}`, pessoa)
}
/** De `de` a `ate` (AAAA-MM); iguais, é o resumo de um mês. */
export const lerResumo = (de: string, ate: string, pessoa: DeQuem) => pedir<Resumo>('GET', caminhoDoResumo(de, ate, pessoa))

/** Um holding de report_investimentos_holdings (ninho/financas/leitura.py::COLUNAS_HOLDINGS): `nome` é o nome
 * publicado e `apelido` o que a pessoa gravou (aplicado ou não), ou null; o vencimento vem AAAA-MM-DD. */
export type Holding = {
  holding_uuid: string
  nome: string | null
  apelido: string | null
  instituicao: string | null
  subtipo: string | null
  vencimento: string | null
  valor: number
}
/** Os holdings ativos (contam no Investido e valem mais que zero), o maior primeiro, e a soma deles. */
export type Investimentos = { holdings: Holding[]; investido: number }
export const lerInvestimentos = (pessoa: DeQuem) => pedir<Investimentos>('GET', comPessoa('investimentos', pessoa))
// O holding vai no corpo, nunca no endereço: o registro de acessos do servidor guarda o endereço.
export const apelidar = (holding_uuid: string, apelido: string) =>
  pedir<{ holding_uuid: string; apelido: string }>('PUT', 'investimentos/apelido', { holding_uuid, apelido })
export const tirarApelido = (holding_uuid: string) => pedir<void>('DELETE', 'investimentos/apelido', { holding_uuid })

export const salvarCategoria = (antiga: string | null, c: Categoria) =>
  antiga === null ? pedir<Categoria>('POST', 'categorias', c) : pedir<Categoria>('PUT', `categorias/${segmento(antiga)}`, c)
export const apagarCategoria = (subcategoria: string) => pedir<void>('DELETE', `categorias/${segmento(subcategoria)}`)
/** A regra salva e o efeito dela (null enquanto não há tabela publicada). */
export const salvarRegra = (antigo: string | null, r: Regra) =>
  pedir<{ regra: Regra; efeito: Efeito | null }>(antigo === null ? 'POST' : 'PUT', antigo === null ? 'regras' : `regras/${segmento(antigo)}`, r)
export const apagarRegra = (padrao: string) => pedir<void>('DELETE', `regras/${segmento(padrao)}`)

/** Uma linha de curated.conferencia_saldo (ninho/financas/leitura.py::COLUNAS_CONFERENCIA): os instantes em
 * ISO com fuso, os dias AAAA-MM-DD, o dinheiro em reais. */
export type LinhaConferencia = {
  account_uuid: string
  de: string
  ate: string
  coletado_em: string | null
  saldo_de: number | null
  saldo_ate: number | null
  variacao_saldo: number | null
  soma_lancamentos: number | null
  n_lancamentos: number | null
  diferenca: number | null
  diferenca_acumulada: number | null
  estado: string
  explicacao: string | null
}
/** Uma linha de curated.lancamentos_suspeitos (COLUNAS_SUSPEITOS): uma por lançamento e motivo; o lançamento
 * fora de todo intervalo (cartão) vem com os intervalo_* nulos. */
export type LinhaSuspeito = {
  transaction_id: string
  account_uuid: string
  date: string | null
  amount: number | null
  description: string | null
  status: string | null
  motivo: string
  primeira_coleta: string | null
  ultima_coleta: string | null
  n_coletas: number | null
  intervalo_de: string | null
  intervalo_ate: string | null
  intervalo_estado: string | null
}
/** A divergência que a pessoa marcou como explicada: vale pela conta e pelo fim do intervalo. */
export type Explicacao = { conta: string; ate: string; diferenca: number | null; motivo: string }
/** A conferência de saldo; cada tabela é null enquanto o pipeline não a publicou. */
export type DadosConferencia = {
  intervalos: LinhaConferencia[] | null
  suspeitos: LinhaSuspeito[] | null
  explicacoes: Explicacao[]
}
export const lerConferencia = (pessoa: DeQuem) => pedir<DadosConferencia>('GET', comPessoa('conferencia', pessoa))
// A conta vai no corpo, nunca no endereço: o log de acesso do servidor guarda cada endereço, e o id da conta tem dígitos reais.
// O fim do intervalo é um instante ISO ("2026-09-08T15:30:00+00:00").
export const explicar = (conta: string, ate: string, motivo: string) =>
  pedir<Explicacao>('PUT', 'explicacoes', { conta, ate, motivo })
export const desfazerExplicacao = (conta: string, ate: string) => pedir<void>('DELETE', 'explicacoes', { conta, ate })

/** Um aviso que o pipeline deixou pendente (ninho/financas/avisos.py): `kind` é `data` para um dado suspeito e
 * `run` para a rodada que falhou (`tasks`: as tasks que falharam, separadas por vírgula); `key` é a mesma a cada
 * rodada que acha a mesma coisa; `count` são linhas, `date` o dia da rodada (AAAA-MM-DD). */
export type Aviso = { kind: string; key: string; check?: string; rule?: string; tasks?: string; count?: number; date?: string }
/** Os avisos pendentes e quando a última rodada boa do pipeline terminou (instante ISO com fuso; null quando
 * nenhuma foi registrada): a rodada que nem começa não deixa aviso, e é por essa data que a tela sabe a idade do dado. */
export type AvisosDoPipeline = { avisos: Aviso[]; ultima_rodada_boa: string | null }
export const lerAvisos = () => pedir<AvisosDoPipeline>('GET', 'avisos')

/** Uma mudança nas edições da pessoa (ninho/financas/regras/edicao.py::ler_historico): `autor` é o id de quem
 * mudou (null: o comando do servidor); `chave` é a subcategoria, o id do lançamento ou o account_uuid; `antes` e
 * `depois` são null quando a coisa não existia ou deixou de existir. */
export type Mudanca = {
  id: number
  quando: string
  autor: string | null
  o_que: 'categoria' | 'correcao' | 'dono'
  chave: string
  antes: Record<string, string> | null
  depois: Record<string, string> | null
}
/** O histórico, do mais novo ao mais velho, com o nome de cada pessoa e de cada conta que ele cita (quem saiu da
 * casa, ou a conta que não está mais publicada, não tem nome). */
export type Historico = { historico: Mudanca[]; pessoas: Record<string, string>; contas: Record<string, string> }
export const lerHistorico = (pessoa: DeQuem) => pedir<Historico>('GET', comPessoa('historico', pessoa))

/** Um PDF de extrato guardado: o período vem do PDF; `enviado_em` é um instante ISO com fuso; o tamanho, em bytes. */
export type ExtratoGuardado = { arquivo: string; tamanho: number; enviado_em: string; periodo: { de: string; ate: string } }
/** A resposta do envio (201): o PDF guardado e a execução do job refazer que o lê (na fila, quando outra roda). */
export type Aceite = ExtratoGuardado & { execucao: Execucao }

export const lerExtratos = () => pedir<{ arquivos: ExtratoGuardado[] }>('GET', 'extratos').then(c => c.arquivos)
/** Sobe o PDF cru (Content-Type application/pdf; o nome vai em ?nome=, o servidor não lê multipart). */
export const enviarPdf = (pdf: Blob, nome: string) => pedir<Aceite>('POST', `extratos?nome=${encodeURIComponent(nome)}`, pdf)
export const pedirJobExtrato = () => pedir<Execucao>('POST', 'extratos/job')
export const andamentoExtrato = (runId: string, esperar: number) =>
  pedir<Execucao>('GET', `extratos/${segmento(runId)}?esperar=${esperar}`)

/** Uma conexão de banco da casa (GET /api/financas/bancos, ninho/financas/bancos.py::listar; df-qrc49.7). `numero` é
 * como a tela a conhece: nenhum id do Pluggy chega aqui. `banco` é null enquanto nenhuma coleta trouxe as contas;
 * `atualizado_em`, o instante (UTC) em que o banco trouxe dado pela última vez; `link`, se a pessoa já deu o link da
 * página dele no Meu Pluggy (df-qrc49.13). */
export type EstadoDoBanco = 'atualizado' | 'parado' | 'sem_atualizar' | 'reconectar' | 'esperando'
export type ContaDoBanco = { account_uuid: string; nome: string; pessoa_id: string | null }
export type Banco = {
  numero: number
  /** Quem conectou: só ela marca como parado ou desconecta. */
  pessoa_id: string
  banco: string | null
  estado: EstadoDoBanco
  parado_aceito: boolean
  atualizado_em: string | null
  link: boolean
  contas: ContaDoBanco[]
}
/** As conexões de quem entrou (as de todos para o admin, só para ler); `atencao`: uma das dela pede atenção. */
export type Bancos = { bancos: Banco[]; atencao: boolean }
export const lerBancos = () => pedir<Bancos>('GET', 'bancos')
export const marcarParado = (numero: number, parado: boolean) => pedir<void>('PUT', `bancos/${numero}/parado`, { parado })
export const desconectarBanco = (numero: number) => pedir<void>('DELETE', `bancos/${numero}`)
/** Guarda o link da página do banco no Meu Pluggy, que a pessoa colou; `null` esquece. */
export const ligarBanco = (numero: number, link: string | null) => pedir<void>('PUT', `bancos/${numero}/conexao`, { link })
/** O endereço que leva à página do banco no Meu Pluggy (o servidor redireciona): para abrir em outra aba, nunca para ler. */
export const paginaNoPluggy = (numero: number) => `api/financas/bancos/${numero}/pluggy`
/** A coleta condicional pedida pelo Atualizar agora de um banco: sem o piso da tela de Finanças. */
export const pedirColetaDoBanco = () => pedir<PedidoDeColeta>('POST', 'coleta', { origem: 'banco' })

/** Uma conta publicada, com o dono (GET /api/admin/contas, só o admin; docs/architecture-v2/edits.md, "The owner of each
 * account"). `pessoa_do_item`: para quem a conta volta sem a marca, quem conectou o banco dela, ainda que já
 * desconectado; null quando ninguém conectou. `pendente`: algum dono ainda difere do que a última rodada publicou. */
export type ContaDaCasa = ContaDoBanco & { instituicao: string; tipo: string; pessoa_do_item: string | null }
export type Donos = { contas: ContaDaCasa[]; pendente: boolean }
const CONTAS = 'api/admin/contas'
export const lerDonos = () => pedirAoServidor<Donos>('GET', CONTAS)
/** Diz de quem é a conta; `null` tira a marca, e a conta volta a quem conectou o banco dela (sem dono, se ninguém
 * conectou). O account_uuid leva dígitos reais: vai no corpo, nunca no caminho, que o log de acesso da prod guarda. */
export const marcarDono = (account_uuid: string, pessoa_id: string | null) =>
  pedirAoServidor<Pick<ContaDaCasa, 'account_uuid' | 'pessoa_id'>>('PUT', CONTAS, { account_uuid, pessoa_id })
/** O banco que o servidor guardou: `trocou` quando ele entrou no lugar de uma conexão das mesmas contas (uma
 * reconexão); `coleta`, a rodada que busca os dados dele agora, ou 'depois' quando ele entra na próxima coleta. */
export type BancoRegistrado = { numero: number; trocou: boolean; coleta: { run_id: string } | 'depois' }
/** O token com que a tela abre o Pluggy Connect. `retorno`: o endereço HTTPS desta tela, para onde o login do banco
 * volta no celular. */
export const pedirTokenDoConnect = (retorno: string | null) =>
  pedir<{ connect_token: string }>('POST', 'bancos/token', retorno === null ? {} : { retorno }).then(c => c.connect_token)
export const registrarBanco = (itemId: string) => pedir<BancoRegistrado>('POST', 'bancos', { item_id: itemId })

/** Marca (PUT) ou tira a marca (DELETE) 'revisado' de vários lançamentos de quem entrou (df-8ghce.1); os ids vão no corpo. */
export const marcarRevisados = (ids: string[]) => pedir<void>('PUT', 'revisoes', { transacao_ids: ids })
export const desmarcarRevisados = (ids: string[]) => pedir<void>('DELETE', 'revisoes', { transacao_ids: ids })

const naCopia = (caminho: string): Parte => ({ chave: `financas/${caminho}`, versao: 1 })
/** Onde cada leitura fica na cópia local de quem entrou (src/financas/leitura.ts; df-4x4ht.15). A chave é a rota com
 * o que a leitura pede (de quem são os dados, o período): o que o admin leu olhando os dados de outra pessoa fica
 * noutra chave. A versão é a da forma do que a leitura devolve: sobe quando um campo que a tela lê muda, e a cópia
 * antiga deixa de valer. */
export const COPIA = {
  transacoes: (pessoa: DeQuem) => naCopia(comPessoa('transacoes', pessoa)),
  meses: (pessoa: DeQuem) => naCopia(comPessoa('meses', pessoa)),
  edicoes: (pessoa: DeQuem) => naCopia(comPessoa('edicoes', pessoa)),
  resumo: (de: string, ate: string, pessoa: DeQuem) => naCopia(caminhoDoResumo(de, ate, pessoa)),
  investimentos: (pessoa: DeQuem) => naCopia(comPessoa('investimentos', pessoa)),
  conferencia: (pessoa: DeQuem) => naCopia(comPessoa('conferencia', pessoa)),
  historico: (pessoa: DeQuem) => naCopia(comPessoa('historico', pessoa)),
  avisos: naCopia('avisos'),
  extratos: naCopia('extratos'),
  bancos: naCopia('bancos'),
  /** A parte Bancos lê três rotas de uma vez (as conexões, as pessoas e, o admin, os donos) e as guarda juntas. */
  parteBancos: naCopia('bancos+pessoas+donos'),
}
