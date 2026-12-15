// Busca e filtros da lista de transações, aplicados no aparelho sobre o mês carregado, e os meses que
// o seletor oferece.
import type { Transacao } from './api'

export const SEM_CATEGORIA = '(sem categoria)'

export type Filtro = { busca: string; categoria: string | null; conta: string | null; naoRevisadas: boolean }
export const SEM_FILTRO: Filtro = { busca: '', categoria: null, conta: null, naoRevisadas: false }

const semAcento = (texto: string) => texto.normalize('NFD').replaceAll(/\p{Diacritic}/gu, '').toLowerCase()

const categoriaDe = (t: Transacao) => t.categoria ?? SEM_CATEGORIA

/** As transações que passam na busca (descrição, sem maiúsculas nem acentos), na categoria e no tipo de conta; a ordem é a de entrada. */
export function filtrar(txs: Transacao[], filtro: Filtro): Transacao[] {
  const busca = semAcento(filtro.busca.trim())
  return txs
    .filter(t => filtro.categoria === null || categoriaDe(t) === filtro.categoria)
    .filter(t => filtro.conta === null || t.account_type === filtro.conta)
    .filter(t => !filtro.naoRevisadas || !t.revisado)
    .filter(t => !busca || semAcento(t.description_normalized).includes(busca))
}

/** As categorias presentes, em ordem alfabética, com "(sem categoria)" primeiro. */
export function categoriasDe(txs: Transacao[]): string[] {
  const todas = [...new Set(txs.map(categoriaDe))].filter(c => c !== SEM_CATEGORIA).sort((a, b) => a.localeCompare(b, 'pt-BR'))
  return txs.some(t => t.categoria === null) ? [SEM_CATEGORIA, ...todas] : todas
}

/** Os tipos de conta presentes, em ordem alfabética. */
export const contasDe = (txs: Transacao[]): string[] => [...new Set(txs.map(t => t.account_type))].sort((a, b) => a.localeCompare(b))

export const haFiltro = (f: Filtro) => f.busca.trim() !== '' || f.categoria !== null || f.conta !== null || f.naoRevisadas
// Quantos dos filtros atrás do botão Filtros estão escolhidos (a busca fica à vista e não conta).
export const escolhidosEm = (f: Filtro) => [f.categoria, f.conta].filter(v => v !== null).length

/** O mês existente mais perto de `mes` no sentido pedido (-1 antes, 1 depois), ou null; `meses` são AAAA-MM. */
export function vizinho(meses: string[], mes: string, sentido: -1 | 1): string | null {
  const alvos = meses.filter(m => (sentido < 0 ? m < mes : m > mes)).sort((a, b) => a.localeCompare(b))
  return (sentido < 0 ? alvos.at(-1) : alvos[0]) ?? null
}

/** O que o seletor oferece: os meses que existem, do mais recente ao mais antigo, mais o mês aberto se ele não existir (a tela não o esconde). */
export const opcoesDeMes = (meses: string[], atual: string): string[] =>
  [...new Set([...meses, atual])].sort((a, b) => b.localeCompare(a))
