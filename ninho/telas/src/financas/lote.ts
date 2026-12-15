// A lista das Transações em grupos por dia e a mudança de categoria de várias de uma vez (df-66255). O lote
// usa as mesmas rotas de uma linha só, uma transação por vez: o servidor não tem rota de lote, e o que foi
// gravado antes de uma falha fica gravado e pode ser desfeito.

import type { Correcao, Transacao } from './api'

/** As transações de um dia, na ordem em que vieram, e a soma delas. */
export type Dia = { dia: string; soma: number; transacoes: Transacao[] }

/** Os dias na ordem em que aparecem na lista (a rota manda o mais novo primeiro). */
export function porDia(transacoes: Transacao[]): Dia[] {
  const dias = new Map<string, Dia>()
  for (const t of transacoes) {
    const dia = t.date.slice(0, 10)
    const grupo = dias.get(dia) ?? { dia, soma: 0, transacoes: [] }
    grupo.soma += t.amount_signed
    grupo.transacoes.push(t)
    dias.set(dia, grupo)
  }
  return [...dias.values()]
}

/** Os primeiros dias até somarem pelo menos `linhas` transações, sempre inteiros (a soma do cabeçalho é a do dia
 * todo): o que a lista desenha antes de a pessoa deslizar até o fim (df-65be2). */
export function primeirosDias(dias: Dia[], linhas: number): Dia[] {
  let contadas = 0
  for (const [i, dia] of dias.entries()) {
    contadas += dia.transacoes.length
    if (contadas >= linhas) return dias.slice(0, i + 1)
  }
  return dias
}

/** A correção que uma transação passa a ter; null é nenhuma (a categoria das regras). */
export type Passo = { id: string; subcategoria: string | null }
export type Gravar = { corrigir: (id: string, subcategoria: string) => Promise<unknown>; desfazer: (id: string) => Promise<unknown> }
/** `volta`: os passos que desfazem o que foi gravado; `erro`: por que parou antes do fim, ou null. */
export type Gravado = { volta: Passo[]; erro: string | null }

/** Os passos que mudam alguma coisa: fica de fora a transação que já está nessa categoria, pela correção dela ou,
 * sem correção, pelas regras (o mesmo que o "Salvar" de uma linha só não deixa gravar). */
export const passosPara = (transacoes: Transacao[], subcategoria: string, correcoes: Correcao[]): Passo[] =>
  transacoes.filter(t => (correcoes.find(c => c.transacao_id === t.id)?.subcategoria ?? t.subcategoria) !== subcategoria)
    .map(t => ({ id: t.id, subcategoria }))

/** Grava os passos um a um e para no primeiro que falha. Desfazer é gravar a `volta`. */
export async function gravarLote(passos: Passo[], correcoes: Correcao[], api: Gravar): Promise<Gravado> {
  const volta: Passo[] = []
  for (const { id, subcategoria } of passos) {
    try {
      await (subcategoria === null ? api.desfazer(id) : api.corrigir(id, subcategoria))
    } catch (e) {
      return { volta, erro: e instanceof Error ? e.message : String(e) }
    }
    volta.push({ id, subcategoria: correcoes.find(c => c.transacao_id === id)?.subcategoria ?? null })
  }
  return { volta, erro: null }
}

const quantas = (n: number) => (n === 1 ? '1 transação mudada' : `${n} transações mudadas`)

/** O que a tela diz depois de um lote: quantas mudaram e, se parou no meio, de quantas e por quê. */
export function textoDoLote(gravado: Gravado, pedidas: number, subcategoria: string): string {
  if (gravado.erro === null) return `${quantas(pedidas)} para ${subcategoria}.`
  return `${gravado.volta.length} de ${pedidas} mudadas para ${subcategoria}: ${gravado.erro}`
}
