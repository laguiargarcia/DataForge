import { describe, expect, it, vi } from 'vitest'
import type { Correcao, Transacao } from './api'
import { gravarLote, passosPara, porDia, primeirosDias, textoDoLote, type Passo } from './lote'

const t = (id: string, date: string, amount_signed: number): Transacao => ({
  id, date, anomes_key: 202606, description_normalized: id, amount_signed, account_type: 'BANK',
  categoria: null, subcategoria: null, corrigida: false, banco: null, revisado: true,
})

describe('porDia', () => {
  it('junta as transações de cada dia, na ordem da lista, com a soma do dia', () => {
    const dias = porDia([t('a', '2026-06-30', -10), t('b', '2026-06-30', 4.5), t('c', '2026-06-29', -1)])
    expect(dias.map(d => [d.dia, d.soma, d.transacoes.map(x => x.id)])).toEqual([
      ['2026-06-30', -5.5, ['a', 'b']],
      ['2026-06-29', -1, ['c']],
    ])
  })

  it('uma data com hora cai no dia dela, e nenhuma transação não dá nenhum dia', () => {
    expect(porDia([t('a', '2026-06-30T12:00:00', 1), t('b', '2026-06-30', 2)]).map(d => d.dia)).toEqual(['2026-06-30'])
    expect(porDia([])).toEqual([])
  })
})

describe('primeirosDias', () => {
  const dias = porDia([t('a', '2026-06-30', 1), t('b', '2026-06-30', 1), t('c', '2026-06-29', 1),
    t('d', '2026-06-28', 1), t('e', '2026-06-28', 1)])
  const ids = (l: ReturnType<typeof porDia>) => l.flatMap(d => d.transacoes.map(x => x.id))

  it('para no dia em que as linhas chegam ao limite, sem cortar o dia', () => {
    expect(ids(primeirosDias(dias, 1))).toEqual(['a', 'b'])
    expect(ids(primeirosDias(dias, 2))).toEqual(['a', 'b'])
    expect(ids(primeirosDias(dias, 3))).toEqual(['a', 'b', 'c'])
    expect(ids(primeirosDias(dias, 4))).toEqual(['a', 'b', 'c', 'd', 'e'])
  })

  it('com o limite acima do total, todos os dias', () => {
    expect(primeirosDias(dias, 99)).toEqual(dias)
    expect(primeirosDias([], 40)).toEqual([])
  })
})

const correcoes: Correcao[] = [{ transacao_id: 'b', subcategoria: 'Mercado' }]

describe('passosPara', () => {
  const a = t('a', '2026-06-30', -10), b = { ...t('b', '2026-06-30', -1), subcategoria: 'Saúde' }

  it('deixa de fora a transação que já está nessa categoria, pela correção ou pelas regras', () => {
    expect(passosPara([a, b], 'Mercado', correcoes)).toEqual([{ id: 'a', subcategoria: 'Mercado' }])
    // A correção vale mais que a categoria publicada: b está em Mercado, e mudá-la para Saúde é uma mudança.
    expect(passosPara([a, b], 'Saúde', correcoes)).toHaveLength(2)
    expect(passosPara([{ ...a, subcategoria: 'Saúde' }], 'Saúde', [])).toEqual([])
  })
})

function api(falhaEm?: string) {
  const feito: string[] = []
  const gravar = (texto: string, id: string) => (id === falhaEm ? Promise.reject(new Error('recusada')) : Promise.resolve(feito.push(texto)))
  return {
    feito,
    corrigir: vi.fn((id: string, subcategoria: string) => gravar(`${id}=${subcategoria}`, id)),
    desfazer: vi.fn((id: string) => gravar(`${id}=`, id)),
  }
}

describe('gravarLote', () => {
  const passos: Passo[] = [{ id: 'a', subcategoria: 'Saúde' }, { id: 'b', subcategoria: 'Saúde' }]

  it('grava cada passo na ordem, e a volta devolve a cada transação a correção que ela tinha', async () => {
    const ida = api()
    const gravado = await gravarLote(passos, correcoes, ida)
    expect(ida.feito).toEqual(['a=Saúde', 'b=Saúde'])
    expect(gravado).toEqual({ volta: [{ id: 'a', subcategoria: null }, { id: 'b', subcategoria: 'Mercado' }], erro: null })

    // Desfazer é gravar a volta: quem não tinha correção fica sem, quem tinha volta a ela.
    const volta = api()
    await gravarLote(gravado.volta, [], volta)
    expect(volta.feito).toEqual(['a=', 'b=Mercado'])
  })

  it('para no primeiro passo que falha: a volta só tem o que foi gravado', async () => {
    const ida = api('b')
    const gravado = await gravarLote([...passos, { id: 'c', subcategoria: 'Saúde' }], correcoes, ida)
    expect(gravado).toEqual({ volta: [{ id: 'a', subcategoria: null }], erro: 'recusada' })
    expect(ida.feito).toEqual(['a=Saúde'])
  })
})

describe('textoDoLote', () => {
  it('diz quantas mudaram e, se parou no meio, de quantas e por quê', () => {
    expect(textoDoLote({ volta: [], erro: null }, 1, 'Saúde')).toBe('1 transação mudada para Saúde.')
    expect(textoDoLote({ volta: [], erro: null }, 3, 'Saúde')).toBe('3 transações mudadas para Saúde.')
    expect(textoDoLote({ volta: [{ id: 'a', subcategoria: null }], erro: 'recusada' }, 3, 'Saúde')).toBe('1 de 3 mudadas para Saúde: recusada')
  })
})
