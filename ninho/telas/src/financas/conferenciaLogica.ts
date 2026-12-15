// Conferência pelo saldo (df-8x0m.23.19.7): as regras de montar a tela. Os estados
// de cada intervalo e o motivo de cada suspeito vêm do ETL (curated.conferencia_saldo e
// curated.lancamentos_suspeitos): aqui só se ordena, agrupa e formata. Os instantes chegam em texto ISO com
// fuso (às vezes com fração de segundo) e os dias como AAAA-MM-DD; dias nunca vão para Date.
import type { Explicacao, LinhaConferencia, LinhaSuspeito } from './api'
import { brlComSinal as reaisComSinal, brlOuTraco as reais } from './formato'

export type Suspeito = { id: string; data: string; descricao: string; valor: string; conta: string; motivos: string[] }
export type Intervalo = {
  id: string
  conta: string
  de: string
  ate: string
  variacao: string
  soma: string
  lancamentos: string
  diferenca: string
  estado: string
  rotuloEstado: string
  fecha: boolean
  suspeitos: Suspeito[]
  quantos: string
  /** O fim do intervalo como veio da tabela: com a conta, é a chave para marcar como explicado. */
  ateIso: string
  /** O motivo da divergência explicada: a marca da pessoa, ou a que a tabela já traz. */
  explicacao: string | null
  /** A pessoa marcou a divergência: dá para desfazer. */
  marcada: boolean
  /** O que o próximo Aplicar vai fazer com a marca: `aplicar` (passa a valer), `desfeita` (a pessoa a
   * desfez e a tabela ainda diz explicado: deixa de valer) ou `mudou` (a diferença já não é a da marca: o
   * pipeline não a aceita). Null: nada a esperar. */
  falta: 'aplicar' | 'desfeita' | 'mudou' | null
  /** Não fecha (nao_fecha ou em_aberto) e sem marca: dá para marcar como explicado. */
  podeExplicar: boolean
}
/** A diferença acumulada de uma conta, sem os intervalos explicados (df-fjyxz). `naoFecha`: passa da TOLERANCIA. */
export type ContaAtual = { conta: string; diferenca: number; valor: string; naoFecha: boolean; ate: string; rotuloEstado: string }
export type Conferencia = { avisos: string[]; contas: ContaAtual[]; intervalos: Intervalo[]; semIntervalo: Suspeito[] }

// Os estados do ETL (ninho/financas/conferencias/conferencia_saldo.py): rótulo e se o intervalo fecha. Um estado
// desconhecido aparece como veio, entre os que não fecham.
const ESTADOS = new Map([
  ['fecha', { rotulo: 'Fecha', fecha: true, ordem: 2 }],
  ['fecha_com_vizinho', { rotulo: 'Fecha com o vizinho', fecha: true, ordem: 1 }],
  // Uma divergência que o dono marcou como explicada: não é erro, e o motivo vai junto.
  ['explicado', { rotulo: 'Explicado', fecha: true, ordem: 1 }],
  ['em_aberto', { rotulo: 'Em aberto', fecha: false, ordem: 0 }],
  ['nao_fecha', { rotulo: 'Não fecha', fecha: false, ordem: 0 }],
])

// Os motivos do ETL (ninho/financas/conferencias/lancamentos_suspeitos.py), na ordem de lá.
const MOTIVOS = new Map([
  ['sumiu_da_coleta', 'Sumiu da coleta'],
  ['pendente_que_sumiu', 'Pendente que sumiu'],
  ['aplicacao_automatica', 'Aplicação automática'],
  ['uma_coleta_so', 'Veio numa coleta só'],
])
const ORDEM_MOTIVO = [...MOTIVOS.keys()]

// Até quanto um intervalo fecha (ninho/financas/conferencias/conferencia_saldo.py::TOLERANCIA). A diferença acumulada usa a
// mesma: os intervalos que fecham somam alguns centavos de rendimento, e ao centavo ela nunca voltaria a zero.
export const TOLERANCIA = 1

// A tolerância com que o pipeline aceita uma marca (ninho/financas/conferencias/conferencia_saldo.py::TOLERANCIA_EXPLICACAO).
const TOLERANCIA_DA_MARCA = 0.005

export const SEM_CONFERENCIA = 'A conferência pelo saldo ainda não foi calculada neste workspace.'
export const SEM_SUSPEITOS = 'Os lançamentos suspeitos ainda não foram calculados neste workspace.'

// O instante na hora de Brasília: é a hora que o extrato do banco mostra.
const formatoInstante = new Intl.DateTimeFormat('pt-BR', {
  timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit', year: 'numeric',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})

// Date.parse só garante três casas de fração de segundo; a API manda até seis.
const paraMs = (iso: string) => Date.parse(iso.replace(/(\.\d{3})\d+/, '$1'))

export function rotuloInstante(iso: string | null): string {
  return iso === null ? '—' : formatoInstante.format(paraMs(iso)).replace(', ', ' ')
}

export const rotuloDia = (dia: string | null) => (dia === null ? '—' : `${dia.slice(8, 10)}/${dia.slice(5, 7)}/${dia.slice(0, 4)}`)
const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`
const chave = (conta: string, ate: string) => `${conta}|${ate}`
const estadoDe = (estado: string) => ESTADOS.get(estado) ?? { rotulo: estado, fecha: false, ordem: 0 }

// Compara códigos de caractere (não localeCompare): ids e datas AAAA-MM-DD não têm regra de idioma.
function porTexto(a: string, b: string): number {
  if (a === b) return 0
  return a < b ? -1 : 1
}

// Os que não fecham primeiro, depois os que fecham com o vizinho, depois os que fecham; em cada grupo, o
// mais novo primeiro e, no mesmo instante, pela conta.
function porEstadoDepoisMaisNovo(a: LinhaConferencia, b: LinhaConferencia): number {
  return estadoDe(a.estado).ordem - estadoDe(b.estado).ordem
    || paraMs(b.ate) - paraMs(a.ate)
    || porTexto(a.account_uuid, b.account_uuid)
}

// Um lançamento suspeito, com os códigos dos seus motivos e a chave do intervalo em que cai (ou null).
type Agrupado = { linha: LinhaSuspeito; intervalo: string | null; motivos: string[] }

const posicaoMotivo = (m: string) => (MOTIVOS.has(m) ? ORDEM_MOTIVO.indexOf(m) : ORDEM_MOTIVO.length)

function paraSuspeito({ linha, motivos }: Agrupado): Suspeito {
  return {
    id: linha.transaction_id,
    data: rotuloDia(linha.date),
    descricao: linha.description ?? '—',
    valor: reais(linha.amount),
    conta: linha.account_uuid,
    motivos: [...motivos]
      .sort((a, b) => posicaoMotivo(a) - posicaoMotivo(b) || porTexto(a, b))
      .map(m => MOTIVOS.get(m) ?? m),
  }
}

// Um suspeito por lançamento, com todos os seus motivos; mais novo primeiro e, no mesmo dia, pelo id.
function agrupar(linhas: LinhaSuspeito[]): Agrupado[] {
  const porId = new Map<string, Agrupado>()
  for (const linha of linhas) {
    const g = porId.get(linha.transaction_id)
    if (g) g.motivos.push(linha.motivo)
    else {
      const intervalo = linha.intervalo_ate === null ? null : chave(linha.account_uuid, linha.intervalo_ate)
      porId.set(linha.transaction_id, { linha, intervalo, motivos: [linha.motivo] })
    }
  }
  return [...porId.values()].sort((a, b) =>
    porTexto(b.linha.date ?? '', a.linha.date ?? '') || porTexto(a.linha.transaction_id, b.linha.transaction_id))
}

// A diferença acumulada de cada conta soma a dos seus intervalos, menos a dos explicados (df-fjyxz): a divergência
// que a pessoa já explicou não acusa mais. A diferenca_acumulada da tabela soma todos e não serve aqui.
function contasAtuais(linhas: LinhaConferencia[]): ContaAtual[] {
  const maisNovo = new Map<string, LinhaConferencia>()
  const soma = new Map<string, number>()
  for (const l of linhas) {
    const atual = maisNovo.get(l.account_uuid)
    if (!atual || paraMs(l.ate) > paraMs(atual.ate)) maisNovo.set(l.account_uuid, l)
    const parcela = l.estado === 'explicado' ? 0 : (l.diferenca ?? 0)
    soma.set(l.account_uuid, (soma.get(l.account_uuid) ?? 0) + parcela)
  }
  return [...maisNovo.values()]
    .sort((a, b) => porTexto(a.account_uuid, b.account_uuid))
    .map(l => {
      const diferenca = Math.round((soma.get(l.account_uuid) ?? 0) * 100) / 100 || 0   // || 0: sem -0
      return {
        conta: l.account_uuid,
        diferenca,
        valor: reaisComSinal(diferenca),
        naoFecha: Math.abs(diferenca) > TOLERANCIA,
        ate: rotuloInstante(l.ate),
        rotuloEstado: estadoDe(l.estado).rotulo,
      }
    })
}

/** Alguma conta com a diferença acumulada fora da tolerância: a bolinha dos Ajustes (df-fjyxz). */
export const temDiferenca = (linhas: LinhaConferencia[] | null) => contasAtuais(linhas ?? []).some(c => c.naoFecha)

// As marcas da pessoa, pela conta e pelo instante (o servidor e a tabela escrevem o mesmo instante de
// jeitos que podem diferir no texto: "+00:00" e "Z", com ou sem fração).
const chaveDaMarca = (conta: string, ate: string) => chave(conta, String(paraMs(ate)))

function faltaDaMarca(marca: Explicacao | null, l: LinhaConferencia, explicado: boolean): Intervalo['falta'] {
  if (marca === null) return explicado ? 'desfeita' : null
  if (explicado || estadoDe(l.estado).fecha) return null
  const mudou = marca.diferenca === null || l.diferenca === null || Math.abs(marca.diferenca - l.diferenca) > TOLERANCIA_DA_MARCA
  return mudou ? 'mudou' : 'aplicar'
}

export function montarConferencia(
  linhas: LinhaConferencia[] | null,
  suspeitos: LinhaSuspeito[] | null,
  explicacoes: Explicacao[] = [],
): Conferencia {
  const avisos = [
    ...(linhas === null ? [SEM_CONFERENCIA] : []),
    ...(suspeitos === null ? [SEM_SUSPEITOS] : []),
  ]
  const conferencia = linhas ?? []
  const marcas = new Map(explicacoes.map(e => [chaveDaMarca(e.conta, e.ate), e]))

  const doIntervalo = new Map<string, Suspeito[]>(conferencia.map(l => [chave(l.account_uuid, l.ate), []]))
  const semIntervalo: Suspeito[] = []
  for (const g of agrupar(suspeitos ?? [])) {
    // Sem intervalo (cartão) ou de um intervalo que a conferência não tem: à parte, para não sumir.
    const destino = (g.intervalo === null ? undefined : doIntervalo.get(g.intervalo)) ?? semIntervalo
    destino.push(paraSuspeito(g))
  }

  const intervalos = [...conferencia].sort(porEstadoDepoisMaisNovo).map((l): Intervalo => {
    const id = chave(l.account_uuid, l.ate)
    const estado = estadoDe(l.estado)
    const lista = doIntervalo.get(id) ?? []
    const marca = marcas.get(chaveDaMarca(l.account_uuid, l.ate)) ?? null
    const explicado = l.estado === 'explicado'
    const falta = faltaDaMarca(marca, l, explicado)
    return {
      id,
      conta: l.account_uuid,
      de: rotuloInstante(l.de),
      ate: rotuloInstante(l.ate),
      variacao: reais(l.variacao_saldo),
      soma: reais(l.soma_lancamentos),
      lancamentos: plural(l.n_lancamentos ?? 0, 'lançamento', 'lançamentos'),
      diferenca: reaisComSinal(l.diferenca),
      estado: l.estado,
      rotuloEstado: estado.rotulo,
      fecha: estado.fecha,
      suspeitos: lista,
      quantos: lista.length ? plural(lista.length, 'suspeito', 'suspeitos') : '',
      ateIso: l.ate,
      explicacao: marca?.motivo ?? l.explicacao ?? null,
      marcada: marca !== null,
      falta,
      podeExplicar: marca === null && (l.estado === 'nao_fecha' || l.estado === 'em_aberto'),
    }
  })

  return { avisos, contas: contasAtuais(conferencia), intervalos, semIntervalo }
}
