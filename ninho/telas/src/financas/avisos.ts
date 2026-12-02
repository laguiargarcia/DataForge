import type { Aviso } from './api'
import { diaMes } from './formato'

// Os textos do aviso do pipeline no topo das telas de finanças (df-8x0m.23.68). O arquivo de avisos traz a
// checagem, a regra, a contagem e o dia da rodada, nunca um valor do dado; a tela só os põe em frase.

const DATA = /^\d{4}-\d{2}-\d{2}/

const dia = (data?: string) => (data && DATA.test(data) ? diaMes(data) : null)

/** ", rodada de 15/01" quando o aviso traz o dia; nada quando não traz ou o texto não é uma data. */
const daRodada = (data?: string) => (dia(data) ? `, rodada de ${dia(data)}` : '')

/** "A rodada de 16/01 falhou: fetch, transform"; sem o dia ou sem as tasks, a frase fica sem eles. */
function textoFalha(aviso: Aviso): string {
  const rodada = dia(aviso.date) ? `A rodada de ${dia(aviso.date)} falhou` : 'A rodada falhou'
  return aviso.tasks ? `${rodada}: ${aviso.tasks}` : rodada
}

/** A frase de um aviso. O de dado diz a checagem e a regra; o da rodada que falhou, as tasks; o de outro
 * tipo, a chave como veio. */
export function textoAviso(aviso: Aviso): string {
  if (aviso.kind === 'run') return textoFalha(aviso)
  if (aviso.kind !== 'data') return `${aviso.key}${daRodada(aviso.date)}`
  const onde = aviso.check && aviso.rule ? `${aviso.check}: ${aviso.rule}` : aviso.key
  const quantos = aviso.count === undefined ? '' : ` (${aviso.count})`
  return `Dado suspeito em ${onde}${quantos}${daRodada(aviso.date)}`
}

/** O título do bloco: quantos avisos há. */
export const tituloAvisos = (n: number) => (n === 1 ? '1 aviso do pipeline' : `${n} avisos do pipeline`)
