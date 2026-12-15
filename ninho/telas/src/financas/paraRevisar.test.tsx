// @vitest-environment jsdom
import { cleanup, render, renderHook, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Avisos } from './Avisos'
import { textoParaRevisar, useParaRevisar } from './paraRevisar'

// A contagem "N para revisar" contra um servidor falso, e como o Avisos a mostra na linha de quando é o dado.

const resposta = (status: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } })
const AVISOS = { avisos: [], ultima_rodada_boa: null }

const servidor = (revisoes: () => Response) => {
  const f = vi.fn(async (url: string) => (url.startsWith('api/financas/revisoes') ? revisoes() : resposta(200, AVISOS)))
  vi.stubGlobal('fetch', f)
  return f
}

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('textoParaRevisar', () => {
  it('diz o número depois de um ponto; com zero não diz nada', () => {
    expect(textoParaRevisar(3)).toBe('· 3 para revisar')
    expect(textoParaRevisar(0)).toBe('')
  })
})

describe('useParaRevisar', () => {
  it('traz a contagem da pessoa de quem entrou', async () => {
    const f = servidor(() => resposta(200, { para_revisar: 3 }))
    const { result } = renderHook(() => useParaRevisar(null, 0, false))
    await waitFor(() => expect(result.current).toBe(3))
    expect(f).toHaveBeenCalledWith('api/financas/revisoes', expect.anything())
  })

  it('o admin olhando outra pessoa manda o id dela e vê a contagem dela', async () => {
    const f = servidor(() => resposta(200, { para_revisar: 5 }))
    const { result } = renderHook(() => useParaRevisar('p-beto', 0, false))
    await waitFor(() => expect(result.current).toBe(5))
    expect(f).toHaveBeenCalledWith('api/financas/revisoes?pessoa=p-beto', expect.anything())
  })

  it('uma leitura que falha dá zero', async () => {
    const f = servidor(() => resposta(500, { detail: 'falhou' }))
    const { result } = renderHook(() => useParaRevisar(null, 0, false))
    await waitFor(() => expect(f).toHaveBeenCalled())
    expect(result.current).toBe(0)
  })

  it('"Sem dono" dá zero e nem lê', () => {
    const f = servidor(() => resposta(200, { para_revisar: 9 }))
    const { result } = renderHook(() => useParaRevisar('sem-dono', 0, false))
    expect(result.current).toBe(0)
    expect(f).not.toHaveBeenCalledWith('api/financas/revisoes?pessoa=sem-dono', expect.anything())
  })
})

describe('useParaRevisar esperando a lista de pessoas', () => {
  it('não lê enquanto a escolha do endereço não foi conferida', () => {
    const f = servidor(() => resposta(200, { para_revisar: 9 }))
    const { result } = renderHook(() => useParaRevisar('id-que-ninguem-tem', 0, true))
    expect(result.current).toBe(0)
    expect(f).not.toHaveBeenCalled()
  })
})

describe('Avisos com a contagem', () => {
  it('põe "N para revisar" na linha de quando é o dado, sem outra região de status', async () => {
    servidor(() => resposta(200, { para_revisar: 3 }))
    render(<Avisos aplicados={0} paraRevisar={3} />)
    expect(await screen.findByText('· 3 para revisar')).toBeTruthy()
    expect(screen.getByText(/^Ainda sem registro[^·]*$/).tagName).toBe('P')
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('com zero a linha fica como era', async () => {
    servidor(() => resposta(200, { para_revisar: 0 }))
    render(<Avisos aplicados={0} paraRevisar={0} />)
    expect(await screen.findByText(/Ainda sem registro/)).toBeTruthy()
    expect(screen.queryByText(/para revisar/)).toBeNull()
  })
})
