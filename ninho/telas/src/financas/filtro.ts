// Busca e filtros da lista de transações, aplicados no aparelho sobre todas as transações carregadas (df-65be2), e
// os meses que o seletor do Resumo oferece.
import type { Transacao } from './api'
import { deslocar } from './formato'

export const SEM_CATEGORIA = '(sem categoria)'
export const SEM_BANCO = '(sem banco)'

/** `de` e `ate` são dias AAAA-MM-DD (vazio: sem limite), os dois inclusive; `naoRevisadas`: só as que a pessoa ainda
 * não marcou como revisadas (df-uyqru). */
export type Filtro = { busca: string; de: string; ate: string; categoria: string | null; banco: string | null; conta: string | null; naoRevisadas: boolean }
export const SEM_FILTRO: Filtro = { busca: '', de: '', ate: '', categoria: null, banco: null, conta: null, naoRevisadas: false }

const semAcento = (texto: string) => texto.normalize('NFD').replaceAll(/\p{Diacritic}/gu, '').toLowerCase()

const categoriaDe = (t: Transacao) => t.categoria ?? SEM_CATEGORIA
const bancoDe = (t: Transacao) => t.banco ?? SEM_BANCO
const diaDe = (t: Transacao) => t.date.slice(0, 10)

/** Se as transações são de mais de um ano: aí o cabeçalho de cada dia leva o ano (df-uyqru). */
export const maisDeUmAno = (txs: Transacao[]) => new Set(txs.map(t => t.date.slice(0, 4))).size > 1

/** As transações que passam na busca (descrição, sem maiúsculas nem acentos), no período, na categoria, no banco, no
 * tipo de conta e no "só não revisadas"; a ordem é a de entrada. */
export function filtrar(txs: Transacao[], filtro: Filtro): Transacao[] {
  const busca = semAcento(filtro.busca.trim())
  return txs
    .filter(t => !filtro.de || diaDe(t) >= filtro.de)
    .filter(t => !filtro.ate || diaDe(t) <= filtro.ate)
    .filter(t => filtro.categoria === null || categoriaDe(t) === filtro.categoria)
    .filter(t => filtro.banco === null || bancoDe(t) === filtro.banco)
    .filter(t => filtro.conta === null || t.account_type === filtro.conta)
    .filter(t => !filtro.naoRevisadas || !t.revisado)
    .filter(t => !busca || semAcento(t.description_normalized).includes(busca))
}

// Os valores presentes em ordem alfabética, com o "sem" primeiro só se houver.
function presentes(txs: Transacao[], valor: (t: Transacao) => string, sem: string): string[] {
  const todos = [...new Set(txs.map(valor))].filter(v => v !== sem).sort((a, b) => a.localeCompare(b, 'pt-BR'))
  return txs.some(t => valor(t) === sem) ? [sem, ...todos] : todos
}

/** As categorias presentes, em ordem alfabética, com "(sem categoria)" primeiro. */
export const categoriasDe = (txs: Transacao[]): string[] => presentes(txs, categoriaDe, SEM_CATEGORIA)

/** Os bancos presentes, em ordem alfabética, com "(sem banco)" primeiro. */
export const bancosDe = (txs: Transacao[]): string[] => presentes(txs, bancoDe, SEM_BANCO)

/** Os tipos de conta presentes, em ordem alfabética. */
export const contasDe = (txs: Transacao[]): string[] => [...new Set(txs.map(t => t.account_type))].sort((a, b) => a.localeCompare(b))

/** Quantos filtros estão escolhidos (o período conta um, com uma ponta ou as duas): o que o botão Filtros mostra. */
export const escolhidosEm = (f: Filtro) =>
  [f.busca.trim() || null, f.de || f.ate || null, f.categoria, f.banco, f.conta, f.naoRevisadas || null].filter(v => v !== null).length

export const haFiltro = (f: Filtro) => escolhidosEm(f) > 0

/** O mês existente mais perto de `mes` no sentido pedido (-1 antes, 1 depois), ou null; `meses` são AAAA-MM. */
export function vizinho(meses: string[], mes: string, sentido: -1 | 1): string | null {
  const alvos = meses.filter(m => (sentido < 0 ? m < mes : m > mes)).sort((a, b) => a.localeCompare(b))
  return (sentido < 0 ? alvos.at(-1) : alvos[0]) ?? null
}

/** Os meses que o Resumo soma, do inicial ao final (AAAA-MM); um mês só tem os dois iguais (df-ynlyt). */
export type Periodo = Readonly<{ de: string; ate: string }>
export const umMes = (mes: string): Periodo => ({ de: mes, ate: mes })
/** O período entre dois meses tocados, em qualquer ordem. */
export const entre = (a: string, b: string): Periodo => (a <= b ? { de: a, ate: b } : { de: b, ate: a })

/** Um passo do seletor (seta ou deslizar). Um mês só anda para o vizinho; um período só aumenta: para trás recua o
 * inicial, para a frente avança o final. Sem a lista de meses (`null`) anda um mês do calendário; null: não há para onde. */
export function andar(periodo: Periodo, sentido: -1 | 1, meses: string[] | null): Periodo | null {
  const ponta = sentido < 0 ? periodo.de : periodo.ate
  const alvo = meses ? vizinho(meses, ponta, sentido) : deslocar(ponta, sentido)
  if (alvo === null) return null
  if (periodo.de === periodo.ate) return umMes(alvo)
  return sentido < 0 ? { de: alvo, ate: periodo.ate } : { de: periodo.de, ate: alvo }
}

/** A grade de meses do seletor: cada ano que as opções tocam, o mais recente primeiro, com os seus doze meses. */
export function anosDe(opcoes: string[]): { ano: string; meses: string[] }[] {
  const anos = [...new Set(opcoes.map(m => m.slice(0, 4)))].sort((a, b) => b.localeCompare(a))
  return anos.map(ano => ({ ano, meses: Array.from({ length: 12 }, (_, i) => `${ano}-${String(i + 1).padStart(2, '0')}`) }))
}

/** O que o seletor oferece: os meses que existem, do mais recente ao mais antigo, mais o mês aberto se ele não existir (a tela não o esconde). */
export const opcoesDeMes = (meses: string[], atual: string): string[] =>
  [...new Set([...meses, atual])].sort((a, b) => b.localeCompare(a))
