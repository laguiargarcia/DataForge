// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Canto } from '../Canto'
import type { Eu } from '../eu'
import { pedir } from '../pedido'
import { enfileirar, enviar, recusadas, type Mudanca } from './fila'
import { Recusadas } from './Recusadas'
import { Esperam } from './rede'

// O servidor de mentira: se há rede, e o que responde a cada mudança da fila (o status e o motivo).
const servidor = { rede: true, recusa: null as { status: number; detail: string } | null }
// Cada teste com uma pessoa nova: o banco de cada uma é um aparelho vazio.
let pessoas = 0
let eu: Eu

beforeEach(async () => {
  Object.assign(servidor, { rede: true, recusa: null })
  eu = { id: `q${++pessoas}`, nome: 'Ana', modulos: ['lista'], admin: false }
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (!servidor.rede) throw new TypeError('Failed to fetch')
    if (url === '/api/eu') return new Response(JSON.stringify(eu))
    if (servidor.recusa) return new Response(JSON.stringify({ detail: servidor.recusa.detail }), { status: servidor.recusa.status })
    return new Response(null, { status: 204 })
  }))
  await pedir('GET', 'api/eu')   // o que os pedidos disseram fica no módulo: cada teste começa com rede
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const MARCAR = { metodo: 'PATCH', rota: 'api/lista/itens/leite', corpo: { comprado: true }, descricao: 'Marcar Leite como comprado' }
const TROCAR = { metodo: 'PATCH', rota: 'api/lista/itens/pao', corpo: { texto: 'pão francês' }, descricao: 'Trocar Pão por pão francês' }

// A fila manda a mudança e o servidor a recusa.
async function recusar(mudanca: Mudanca, status: number, detail: string) {
  servidor.recusa = { status, detail }
  await enfileirar(eu.id, mudanca)
  await enviar(eu)
  servidor.recusa = null
}

const semRede = async () => {
  servidor.rede = false
  await pedir('GET', 'api/eu').catch(() => undefined)
}

// O logo fica no cabeçalho, invisível, enquanto o aviso está por cima dele.
const logoAVista = () => screen.getByAltText('ninho').closest('.invisible') === null

describe('o aviso de sem rede, no canto do cabeçalho', () => {
  it('com rede, o canto mostra o logo e nenhum aviso', () => {
    render(<Esperam value={2}><Canto /></Esperam>)
    expect(logoAVista()).toBe(true)
    expect(screen.queryByText(/Sem rede/)).toBeNull()
  })

  it('sem rede, o aviso toma o lugar do logo e mostra quantas mudanças esperam', async () => {
    await semRede()
    render(<Esperam value={2}><Canto /></Esperam>)
    expect(logoAVista()).toBe(false)
    expect(screen.getByText('Sem rede')).toBeTruthy()
    expect(screen.getByText('2 a enviar')).toBeTruthy()
    expect(screen.getByText('Sem rede. 2 mudanças esperam o envio.').getAttribute('aria-live')).toBe('polite')
  })

  it.each([
    [0, 'Sem rede.'],
    [1, 'Sem rede. 1 mudança espera o envio.'],
  ])('sem rede e com %i à espera, quem ouve a tela ouve "%s"', async (esperam, falado) => {
    await semRede()
    render(<Esperam value={esperam}><Canto /></Esperam>)
    expect(screen.getByText(falado)).toBeTruthy()
    expect(screen.queryByText(/a enviar/) !== null).toBe(esperam > 0)
  })

  it('o aviso entra e sai com a rede, na tela já montada', async () => {
    render(<Canto />)
    await act(semRede)
    expect(screen.getByText('Sem rede')).toBeTruthy()
    servidor.rede = true
    await act(() => pedir('GET', 'api/eu'))
    expect(screen.queryByText(/Sem rede/)).toBeNull()
    expect(logoAVista()).toBe(true)
  })
})

it('fora do canto só a tela de entrada, onde ninguém entrou, desenha o logo: o aviso de sem rede entra no lugar dele', () => {
  const fontes: Record<string, string> = import.meta.glob(['../**/*.tsx', '!../**/*.test.tsx'], { query: '?raw', import: 'default', eager: true })
  const comLogo = Object.keys(fontes).filter(arquivo => fontes[arquivo].includes('<Logo'))
  expect(comLogo.sort()).toEqual(['../Canto.tsx', '../Entrar.tsx'])
})

describe('Recusadas', () => {
  it('sem recusadas e com rede, nada aparece', async () => {
    await enfileirar(eu.id, MARCAR)
    await enviar(eu)   // aceita: não é recusada
    render(<><Recusadas eu={eu} /><Canto /></>)
    await act(async () => { await recusadas(eu.id) })
    expect(screen.queryByRole('button', { name: 'Dispensar' })).toBeNull()
    expect(screen.queryByText(/Não foi feito/)).toBeNull()
    expect(screen.queryByText(/Sem rede/)).toBeNull()
  })

  it('uma recusada aparece com a descrição e o motivo do servidor, e some ao ser dispensada', async () => {
    await recusar(MARCAR, 404, 'Item não encontrado')
    render(<Recusadas eu={eu} />)
    expect(await screen.findByText('Marcar Leite como comprado')).toBeTruthy()
    expect(screen.getByText('Não foi feito: Item não encontrado')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Dispensar' }))
    await waitFor(() => expect(screen.queryByText('Marcar Leite como comprado')).toBeNull())
    expect(await recusadas(eu.id)).toEqual([])
  })

  it('duas recusadas: a mais antiga primeiro, dizendo que há mais uma, e a seguinte quando a primeira é dispensada', async () => {
    await recusar(MARCAR, 404, 'Item não encontrado')
    await recusar(TROCAR, 422, 'O texto é longo demais')
    render(<Recusadas eu={eu} />)
    expect(await screen.findByText('Marcar Leite como comprado')).toBeTruthy()
    expect(screen.getByText('E mais 1.')).toBeTruthy()
    expect(screen.queryByText('Trocar Pão por pão francês')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Dispensar' }))
    expect(await screen.findByText('Trocar Pão por pão francês')).toBeTruthy()
    expect(screen.getByText('Não foi feito: O texto é longo demais')).toBeTruthy()
    expect(screen.queryByText(/E mais/)).toBeNull()
  })

  it('a recusa que chega com a tela aberta aparece, e a região que a anuncia já estava lá', async () => {
    const { container } = render(<Recusadas eu={eu} />)
    expect(container.querySelector('[aria-live="assertive"]')?.textContent).toBe('')
    await act(() => recusar(MARCAR, 403, 'Você não tem mais a lista'))
    expect(await screen.findByText('Não foi feito: Você não tem mais a lista')).toBeTruthy()
    expect(container.querySelector('[aria-live="assertive"]')?.textContent).toContain('Marcar Leite como comprado')
  })

  it('a recusada de outra pessoa não aparece', async () => {
    await recusar(MARCAR, 404, 'Item não encontrado')
    render(<Recusadas eu={{ ...eu, id: 'outra-pessoa' }} />)
    await act(async () => { await recusadas('outra-pessoa') })
    expect(screen.queryByText('Marcar Leite como comprado')).toBeNull()
  })
})
