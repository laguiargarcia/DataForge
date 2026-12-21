// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Resumo as DoMes } from './api'
import { Resumo } from './Resumo'

// O detalhe de uma categoria do Resumo quando a parte relê: a releitura que falha o deixa aberto, a que não traz a
// categoria o fecha de vez.

const resumo = (...categorias: string[]): DoMes => ({
  mes: '2026-06', entrou: 100, saiu: 10, sobrou: 90, fatura: null, na_conta: null, na_conta_corrigido: false,
  na_conta_nao_fecha: false, investido: null,
  categorias: categorias.map(categoria => ({ grupo: 'Essencial', categoria, valor: 10, parcela: 0.1, largura: 1, transacoes: [] })),
})
const periodo = { de: '2026-06', ate: '2026-06' }
const detalhe = () => screen.queryByRole('region', { name: 'Detalhe de Mercado' })

beforeEach(() => vi.stubGlobal('scrollTo', vi.fn()))
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Resumo', () => {
  it('a releitura que falha deixa o detalhe aberto; a que não traz a categoria o fecha, e ela voltando não o reabre', async () => {
    let resposta: () => Promise<Response> = async () => Response.json(resumo('Mercado', 'Lazer'))
    vi.stubGlobal('fetch', vi.fn(() => resposta()))
    const { rerender } = render(<Resumo periodo={periodo} pessoa={null} aplicados={0} />)
    fireEvent.click(await screen.findByRole('button', { name: /Mercado/ }))
    expect(detalhe()).toBeTruthy()
    const reler = (aplicados: number, proxima: () => Promise<Response>) => act(async () => {
      resposta = proxima
      rerender(<Resumo periodo={periodo} pessoa={null} aplicados={aplicados} />)
    })

    await reler(1, () => Promise.reject(new TypeError('Failed to fetch')))
    expect(detalhe()).toBeTruthy()
    await reler(2, async () => Response.json(resumo('Lazer')))
    expect(await screen.findByRole('button', { name: /Lazer/ })).toBeTruthy()
    expect(detalhe()).toBeNull()
    await reler(3, async () => Response.json(resumo('Mercado', 'Lazer')))
    expect(await screen.findByRole('button', { name: /Mercado/ })).toBeTruthy()
    expect(detalhe()).toBeNull()
  })
})
