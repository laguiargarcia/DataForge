// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { AvisosDoWidget, Widget } from './conectar'
import { ConectarBanco } from './ConectarBanco'

// O Conectar um banco contra um servidor falso e um Connect de mentira: o toque, o banco guardado, a coleta seguida
// até o fim, o que o servidor recusa, e a volta do login no celular, que traz o id no endereço.

const ITEM = 'aaaaaaaa-0000-4000-8000-000000000001'   // inventado
const json = (status: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } })

type Respostas = { registro?: () => Response; andamento?: () => Response }
/** O servidor: dá o token, responde ao registro e ao andamento da rodada, e guarda cada pedido. */
function servidor({ registro = () => json(200, { numero: 1, trocou: false, coleta: { run_id: 'r1' } }),
  andamento = () => json(200, { run_id: 'r1', state: 'success', finished_at: '2026-01-01T12:00:00' }) }: Respostas = {}) {
  const pedidos: string[] = []
  vi.stubGlobal('fetch', vi.fn(async (caminho: string, opcoes?: RequestInit) => {
    pedidos.push(`${opcoes?.method ?? 'GET'} ${caminho} ${opcoes?.body ?? ''}`.trim())
    if (caminho.endsWith('bancos/token')) return json(200, { connect_token: 'token-falso' })
    return caminho.includes('aplicar/') ? andamento() : registro()
  }))
  return pedidos
}

/** Um Connect de mentira: guarda o token com que abriu e os avisos, para o teste fazer o papel da pessoa. */
function connect() {
  const aberto: { token?: string; avisos?: AvisosDoWidget } = {}
  const widget: Widget = async (token, avisos) => { Object.assign(aberto, { token, avisos }) }
  return { aberto, widget }
}

async function tocar(widget: Widget, aoMudar = vi.fn(), aoColetar = vi.fn()) {
  render(<ConectarBanco aoMudar={aoMudar} aoColetar={aoColetar} widget={widget} />)
  fireEvent.click(screen.getByRole('button', { name: 'Conectar um banco' }))
  return { aoMudar, aoColetar }
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers() })

describe('ConectarBanco', () => {
  it('o toque pede o token e abre o Connect; a conexão criada vai ao servidor e a coleta é seguida até acabar', async () => {
    let acabar = (_: Response) => undefined as void
    const pedidos = servidor({ andamento: () => new Promise<Response>(r => { acabar = r }) as unknown as Response })
    const { aberto, widget } = connect()
    const { aoMudar, aoColetar } = await tocar(widget)
    await waitFor(() => expect(aberto.token).toBe('token-falso'))
    expect(pedidos).toEqual(['POST /api/financas/bancos/token {}'])   // sem retorno: a página de teste não é HTTPS
    expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(true)

    aberto.avisos!.conectar(ITEM)
    expect((await screen.findByRole('status')).textContent).toBe('Banco conectado. Buscando os dados…')
    expect(pedidos.slice(1)).toEqual([`POST /api/financas/bancos {"item_id":"${ITEM}"}`, 'GET /api/financas/aplicar/r1?esperar=20'])
    expect([aoMudar.mock.calls.length, aoColetar.mock.calls.length]).toEqual([1, 0])   // o banco já está na lista
    aberto.avisos!.fechar()   // fechar o Connect depois de conectar não desfaz nada
    expect(screen.getByRole('status').textContent).toContain('Buscando os dados')

    acabar(json(200, { run_id: 'r1', state: 'success', finished_at: '2026-01-01T12:00:00' }))
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('Banco conectado.'))
    expect([aoMudar.mock.calls.length, aoColetar.mock.calls.length]).toEqual([2, 1])
    expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(false)
    expect(document.body.textContent).not.toContain(ITEM)
  })

  it('fechar o Connect sem conectar não muda nada', async () => {
    const pedidos = servidor()
    const { aberto, widget } = connect()
    const { aoMudar } = await tocar(widget)
    await waitFor(() => expect(aberto.avisos).toBeTruthy())
    aberto.avisos!.fechar()
    await waitFor(() => expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(false))
    expect([pedidos.length, aoMudar.mock.calls.length, screen.queryByRole('status'), screen.queryByRole('alert')]).toEqual([1, 0, null, null])
  })

  it('a recusa do servidor aparece em palavras, e nada é relido', async () => {
    servidor({ registro: () => json(409, { detail: 'essa conta já foi conectada por outra pessoa da casa' }) })
    const { aberto, widget } = connect()
    const { aoMudar } = await tocar(widget)
    await waitFor(() => expect(aberto.avisos).toBeTruthy())
    aberto.avisos!.conectar(ITEM)
    expect((await screen.findByRole('alert')).textContent).toBe('essa conta já foi conectada por outra pessoa da casa')
    expect(aoMudar).not.toHaveBeenCalled()
  })

  it.each([
    [{ numero: 2, trocou: false, coleta: 'depois' }, 'Banco conectado. Os dados entram na próxima coleta.'],
    [{ numero: 2, trocou: true, coleta: 'depois' }, 'Banco reconectado. Os dados entram na próxima coleta.'],
  ])('sem coleta agora, diz que os dados entram na próxima: %j', async (resposta, texto) => {
    const pedidos = servidor({ registro: () => json(200, resposta) })
    const { aberto, widget } = connect()
    const { aoMudar, aoColetar } = await tocar(widget)
    await waitFor(() => expect(aberto.avisos).toBeTruthy())
    aberto.avisos!.conectar(ITEM)
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe(texto))
    expect([pedidos.length, aoMudar.mock.calls.length, aoColetar.mock.calls.length]).toEqual([2, 1, 0])
  })

  it('a coleta que falha deixa o banco conectado e diz que os dados entram na próxima', async () => {
    servidor({ registro: () => json(200, { numero: 1, trocou: true, coleta: { run_id: 'r1' } }),
      andamento: () => json(200, { run_id: 'r1', state: 'failed', finished_at: '2026-01-01T12:00:00', failed_task: 'fetch' }) })
    const { aberto, widget } = connect()
    const { aoColetar } = await tocar(widget)
    await waitFor(() => expect(aberto.avisos).toBeTruthy())
    aberto.avisos!.conectar(ITEM)
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('Banco reconectado. A coleta falhou. Os dados entram na próxima coleta.'))
    expect(aoColetar).not.toHaveBeenCalled()
  })

  it('o Connect que não consegue abrir, e o token que o servidor não dá, viram um aviso', async () => {
    servidor()
    const { aberto, widget } = connect()
    await tocar(widget)
    await waitFor(() => expect(aberto.avisos).toBeTruthy())
    aberto.avisos!.falhar('o Connect não abriu')
    expect((await screen.findByRole('alert')).textContent).toBe('o Connect não abriu')
    aberto.avisos!.fechar()   // o Connect sai da frente: o aviso fica
    expect(screen.getByRole('alert').textContent).toBe('o Connect não abriu')
    expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(false)
    cleanup()
    vi.stubGlobal('fetch', vi.fn(async () => json(503, { detail: 'faltam as chaves do Pluggy' })))
    await tocar(widget)
    expect((await screen.findByRole('alert')).textContent).toBe('faltam as chaves do Pluggy')
  })
})

describe('o que não chega ao fim', () => {
  it('o banco que o servidor ainda não aceita (425 até o fim) pode ser mandado de novo, sem abrir o Connect outra vez', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let resposta = () => json(425, { detail: 'o banco ainda está carregando as contas' })
    const pedidos = servidor({ registro: () => resposta() })
    const { aberto, widget } = connect()
    await tocar(widget)
    await waitFor(() => expect(aberto.avisos).toBeTruthy())
    aberto.avisos!.conectar(ITEM)
    await vi.advanceTimersByTimeAsync(60_000)
    expect((await screen.findByRole('alert')).textContent).toBe('o banco ainda está carregando as contas')
    expect(screen.queryByRole('button', { name: 'Conectar um banco' })).toBeNull()
    resposta = () => json(200, { numero: 1, trocou: false, coleta: 'depois' })
    const antes = pedidos.length
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('Banco conectado.'))
    expect(pedidos.slice(antes)).toEqual([`POST /api/financas/bancos {"item_id":"${ITEM}"}`])
    expect(screen.getByRole('button', { name: 'Conectar um banco' })).toBeTruthy()
  })

  it('quem sai da parte enquanto o banco é guardado não relê nada nem segue a rodada', async () => {
    let responder = (_: Response) => undefined as void
    const pedidos = servidor({ registro: () => new Promise<Response>(r => { responder = r }) as unknown as Response })
    const { aberto, widget } = connect()
    const { aoMudar } = await tocar(widget)
    await waitFor(() => expect(aberto.avisos).toBeTruthy())
    aberto.avisos!.conectar(ITEM)
    await waitFor(() => expect(pedidos).toHaveLength(2))
    cleanup()
    responder(json(200, { numero: 1, trocou: false, coleta: { run_id: 'r1' } }))
    await new Promise(r => setTimeout(r, 20))
    expect([pedidos.length, aoMudar.mock.calls.length]).toEqual([2, 0])
  })
})

describe('a volta do login do banco no celular', () => {
  afterEach(() => history.replaceState(null, '', '/'))

  it('o id que veio no endereço é registrado ao abrir, uma vez só, sem toque', async () => {
    history.replaceState(null, '', `/?itemId=${ITEM}`)
    vi.resetModules()
    const { voltouDoBanco } = await import('./conectar')
    const { ConectarBanco: DaVolta } = await import('./ConectarBanco')
    expect(voltouDoBanco()).toBe(true)
    const pedidos = servidor({ registro: () => json(200, { numero: 1, trocou: false, coleta: 'depois' }) })
    const { unmount } = render(<DaVolta aoMudar={vi.fn()} />)
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('Banco conectado.'))
    expect(pedidos).toEqual([`POST /api/financas/bancos {"item_id":"${ITEM}"}`])
    expect(voltouDoBanco()).toBe(false)
    unmount()
    render(<DaVolta aoMudar={vi.fn()} />)   // a tela montada de novo não registra outra vez
    expect(pedidos).toHaveLength(1)
  })

  it('o que não é um id do Pluggy no endereço é ignorado', async () => {
    history.replaceState(null, '', '/?itemId=../../outro')
    vi.resetModules()
    expect((await import('./conectar')).voltouDoBanco()).toBe(false)
  })
})
