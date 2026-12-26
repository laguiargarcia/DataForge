// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Eu } from '../eu'
import { pedir } from '../pedido'
import { enfileirar, pendentes } from './fila'
import { useEnvio, useEsperam, useSemRede } from './rede'

// O servidor de mentira: se há rede, o status com que responde, e os pedidos de mudança que chegaram.
const servidor = { rede: true, status: 200, corpo: '{}', mudancas: [] as string[] }
// Cada teste com uma pessoa nova: o banco de cada uma é um aparelho vazio.
let pessoas = 0
let eu: Eu

beforeEach(() => {
  Object.assign(servidor, { rede: true, status: 200, corpo: '{}', mudancas: [] })
  eu = { id: `r${++pessoas}`, nome: 'Ana', modulos: ['lista'], admin: false }
  vi.stubGlobal('fetch', vi.fn((url: string, opcoes: RequestInit) => new Promise<Response>((responder, falhar) => {
    opcoes.signal?.addEventListener('abort', () => falhar(new DOMException('o prazo estourou', 'TimeoutError')))
    if (!servidor.rede) return   // mudo: só o prazo de quem pediu o encerra
    if (url === '/api/eu') return responder(new Response(JSON.stringify(eu)))
    if (opcoes.method !== 'GET') servidor.mudancas.push(`${opcoes.method} ${url}`)
    responder(new Response(servidor.status === 204 ? null : servidor.corpo, { status: servidor.status }))
  })))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const pedidosDeQuemEntrou = () => vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/eu').length
const pedido = () => pedir('GET', 'api/lista/itens', undefined, 20).catch(() => undefined)
const PAO = { metodo: 'POST', rota: 'api/lista/itens', corpo: { id: 'a'.repeat(32), texto: 'pão' }, descricao: 'Acrescentar pão' }

describe('useSemRede', () => {
  // O que os pedidos disseram fica no módulo: cada teste começa de um pedido respondido.
  beforeEach(pedido)

  it('vira verdade depois de um pedido sem resposta e volta a falso depois de um respondido', async () => {
    const tela = renderHook(() => useSemRede())
    expect(tela.result.current).toBe(false)
    servidor.rede = false
    await act(pedido)
    expect(tela.result.current).toBe(true)
    servidor.rede = true
    await act(pedido)
    expect(tela.result.current).toBe(false)
  })

  it('um 5xx é falta de resposta (um deploy parou o servidor); uma recusa é resposta', async () => {
    const tela = renderHook(() => useSemRede())
    servidor.status = 502
    await act(pedido)
    expect(tela.result.current).toBe(true)
    servidor.status = 404
    await act(pedido)
    expect(tela.result.current).toBe(false)
  })

  it('um 5xx com o motivo do ninho é resposta dele: o Pluggy fora do ar não é falta de rede', async () => {
    const tela = renderHook(() => useSemRede())
    servidor.rede = false
    await act(pedido)
    expect(tela.result.current).toBe(true)
    Object.assign(servidor, { rede: true, status: 502, corpo: JSON.stringify({ detail: 'O Pluggy não respondeu.' }) })
    await act(pedido)
    expect(tela.result.current).toBe(false)
  })

  it('uma resposta que a tela não entende (um corpo que não é JSON) ainda é resposta do servidor', async () => {
    const tela = renderHook(() => useSemRede())
    servidor.rede = false
    await act(pedido)
    expect(tela.result.current).toBe(true)
    Object.assign(servidor, { rede: true, corpo: '<html>' })
    await act(pedido)
    expect(tela.result.current).toBe(false)
  })

  it('o pedido que saiu antes da última resposta e só depois fica sem resposta não diz nada', async () => {
    const tela = renderHook(() => useSemRede())
    servidor.rede = false
    const pendurado = pedir('GET', 'api/financas/resumo', undefined, 60).catch(() => 'sem resposta')
    servidor.rede = true
    await act(pedido)
    expect(await act(() => pendurado)).toBe('sem resposta')
    expect(tela.result.current).toBe(false)
  })

  it('a resposta que para no meio do caminho, sem prazo nenhum, é falta de resposta', async () => {
    const tela = renderHook(() => useSemRede())
    vi.mocked(fetch).mockResolvedValueOnce(new Response(new ReadableStream({ start: fluxo => fluxo.error(new TypeError('terminated')) })))
    await act(() => pedir('GET', 'api/financas/transacoes').catch(() => undefined))
    expect(tela.result.current).toBe(true)
  })

  it('a resposta que chega pela metade e estoura o prazo é falta de resposta', async () => {
    const tela = renderHook(() => useSemRede())
    vi.mocked(fetch as unknown as (url: string, opcoes: RequestInit) => Promise<Response>).mockImplementationOnce(async (_url, opcoes) => new Response(new ReadableStream({
      start(fluxo) {
        opcoes.signal?.addEventListener('abort', () => fluxo.error(new DOMException('o prazo estourou', 'TimeoutError')))
      },
    })))
    await act(pedido)
    expect(tela.result.current).toBe(true)
  })

  it('o offline do navegador diz que não há rede; o online só pergunta ao servidor, e vale a resposta dele', async () => {
    const tela = renderHook(() => useSemRede())
    act(() => { globalThis.dispatchEvent(new Event('offline')) })
    expect(tela.result.current).toBe(true)
    // A Tailscale segue desligada: o navegador diz que há rede, e o servidor não responde.
    servidor.rede = false
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    act(() => { globalThis.dispatchEvent(new Event('online')) })
    await act(() => vi.advanceTimersByTimeAsync(5000))
    vi.useRealTimers()
    expect(pedidosDeQuemEntrou()).toBe(1)
    expect(tela.result.current).toBe(true)
    servidor.rede = true
    act(() => { globalThis.dispatchEvent(new Event('online')) })
    await waitFor(() => expect(tela.result.current).toBe(false))
    expect(pedidosDeQuemEntrou()).toBe(2)
  })

  it('com rede, o online não pergunta nada, e três telas montadas fazem uma pergunta só', async () => {
    const telas = [1, 2, 3].map(() => renderHook(() => useSemRede()))
    act(() => { globalThis.dispatchEvent(new Event('online')) })
    expect(pedidosDeQuemEntrou()).toBe(0)
    act(() => { globalThis.dispatchEvent(new Event('offline')) })
    act(() => { globalThis.dispatchEvent(new Event('online')) })
    await waitFor(() => expect(telas.map(tela => tela.result.current)).toEqual([false, false, false]))
    expect(pedidosDeQuemEntrou()).toBe(1)
  })

  it('a tela que monta depois de a rede cair já sabe', async () => {
    servidor.rede = false
    await pedido()
    expect(renderHook(() => useSemRede()).result.current).toBe(true)
  })
})

describe('useEnvio', () => {
  it('com alguém dentro o envio da fila está ligado, e ao sair ele para', async () => {
    servidor.status = 204
    const casca = renderHook(({ dentro }: { dentro: Eu | null }) => useEnvio(dentro), { initialProps: { dentro: eu as Eu | null } })
    await enfileirar(eu.id, PAO)
    await waitFor(async () => expect(await pendentes(eu.id)).toEqual([]))
    expect(servidor.mudancas).toEqual(['POST /api/lista/itens'])
    casca.rerender({ dentro: null })
    await enfileirar(eu.id, { ...PAO, corpo: { id: 'b'.repeat(32), texto: 'café' }, descricao: 'Acrescentar café' })
    globalThis.dispatchEvent(new Event('online'))
    await new Promise(passou => setTimeout(passou, 30))
    expect((await pendentes(eu.id)).map(m => m.descricao)).toEqual(['Acrescentar café'])
    expect(servidor.mudancas).toEqual(['POST /api/lista/itens'])
  })

  it('sem ninguém dentro nada é enviado', async () => {
    renderHook(() => useEnvio(null))
    await enfileirar(eu.id, PAO)
    await new Promise(passou => setTimeout(passou, 30))
    expect(servidor.mudancas).toEqual([])
  })
})

describe('useEsperam', () => {
  it('conta as mudanças da pessoa que esperam o envio, e conta de novo quando a fila muda', async () => {
    servidor.rede = false
    const tela = renderHook(() => useEsperam(eu.id))
    expect(tela.result.current).toBe(0)
    await act(() => enfileirar(eu.id, PAO))
    await waitFor(() => expect(tela.result.current).toBe(1))
    await act(() => enfileirar(eu.id, { ...PAO, corpo: { id: 'b'.repeat(32), texto: 'café' } }))
    await waitFor(() => expect(tela.result.current).toBe(2))
  })

  it('a fila de quem estava dentro não é a de quem entrou; sem ninguém, zero', async () => {
    servidor.rede = false
    await enfileirar(eu.id, PAO)
    const tela = renderHook(({ pessoa }: { pessoa: string | null }) => useEsperam(pessoa), { initialProps: { pessoa: eu.id as string | null } })
    await waitFor(() => expect(tela.result.current).toBe(1))
    tela.rerender({ pessoa: 'outra-pessoa' })
    expect(tela.result.current).toBe(0)
    tela.rerender({ pessoa: null })
    expect(tela.result.current).toBe(0)
  })
})
