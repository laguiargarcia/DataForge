// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Historico as Dados } from './api'
import { Historico } from './Historico'

// A parte O que mudou contra um servidor falso: a lista, a casa vazia, o erro com o tentar de novo, as contas sem dono.

const DADOS: Dados = {
  historico: [
    { id: 2, quando: '2026-12-10T14:32:00', autor: 'p-ana', o_que: 'correcao', chave: 't-1', antes: null, depois: { subcategoria: 'Mercado' } },
    { id: 1, quando: '2026-12-09T09:05:00', autor: null, o_que: 'dono', chave: 'c-1', antes: null, depois: { pessoa: 'p-ana' } },
  ],
  pessoas: { 'p-ana': 'Ana' },
  contas: { 'c-1': 'Conta Falsa' },
}

const resposta = (status: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } })

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Historico', () => {
  it('mostra cada mudança com o dia, a hora e quem fez, do mais novo ao mais velho', async () => {
    const f = vi.fn(async () => resposta(200, DADOS))
    vi.stubGlobal('fetch', f)
    render(<Historico pessoa="p-beto" />)
    const linhas = await screen.findAllByRole('listitem')
    expect(linhas.map(l => l.textContent)).toEqual([
      'Corrigiu um lançamento para Mercado10/12 às 14:32 · Ana',
      'Dono de Conta Falsa: ninguém → Ana09/12 às 09:05 · o comando do servidor',
    ])
    expect(f).toHaveBeenCalledWith('/api/financas/historico?pessoa=p-beto', expect.anything())
  })

  it('diz quando nada mudou ainda', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => resposta(200, { ...DADOS, historico: [] })))
    render(<Historico pessoa={null} />)
    expect(await screen.findByText('Nenhuma mudança ainda.')).toBeTruthy()
  })

  it('mostra o erro e lê de novo ao tentar de novo', async () => {
    const f = vi.fn(async () => resposta(503, { detail: 'fora do ar' }))
    vi.stubGlobal('fetch', f)
    render(<Historico pessoa={null} />)
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível carregar o que mudou')
    f.mockImplementation(async () => resposta(200, DADOS))
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findAllByRole('listitem')).toHaveLength(2)
  })

  it('nas contas sem dono não pede nada e diz por quê', () => {
    const f = vi.fn()
    vi.stubGlobal('fetch', f)
    render(<Historico pessoa="sem-dono" />)
    expect(screen.getByText(/As contas sem dono não têm edições/)).toBeTruthy()
    expect(f).not.toHaveBeenCalled()
  })
})
