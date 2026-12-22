// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Casca } from './Casca'

// A casca do calendário (df-8j22x.17) contra um servidor falso: quem entrou decide o que ela mostra.
const RUI = { id: 'p-rui', nome: 'rui', modulos: ['calendario', 'lista'], admin: false }

let quem: typeof RUI | null
let pedidos: string[]

beforeEach(() => {
  quem = RUI
  pedidos = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => {
    pedidos.push(`${opcoes?.method} ${url}`)
    if (url === '/api/eu') return quem ? Response.json(quem) : Response.json({ detail: 'sem sessão' }, { status: 401 })
    if (url === '/api/pessoas') return Response.json({ pessoas: [{ id: RUI.id, nome: RUI.nome }] })
    if (url === '/api/entrar') quem = RUI
    if (url === '/api/sair') quem = null
    return new Response(null, { status: 204 })
  }))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const abas = async () => within(await screen.findByRole('navigation', { name: 'Telas' }))
const naTela = (titulo: string) => screen.getByRole('heading', { level: 1, name: titulo })

it('abre em Hoje, com as quatro abas e a inicial de quem entrou', async () => {
  render(<Casca />)
  const barra = await abas()
  expect(barra.getAllByRole('button').map(b => b.textContent)).toEqual(['Hoje', 'Semana', 'Mês', 'Sem data'])
  expect(naTela('Hoje')).toBeTruthy()
  expect(screen.getByRole('img', { name: 'rui' }).textContent).toBe('R')
})

it('cada aba abre a sua tela, e só ela', async () => {
  render(<Casca />)
  const barra = await abas()
  for (const nome of ['Semana', 'Mês', 'Sem data', 'Hoje']) {
    fireEvent.click(barra.getByRole('button', { name: nome }))
    expect(screen.getAllByRole('heading', { level: 1 }).map(h => h.textContent)).toEqual([nome])
    expect(barra.getByRole('button', { name: nome }).getAttribute('aria-current')).toBe('page')
  }
})

it('sem sessão pergunta quem é, e um toque no nome abre as abas', async () => {
  quem = null
  render(<Casca />)
  fireEvent.click(await screen.findByRole('button', { name: 'rui' }))
  await abas()
  expect(pedidos).toContain('POST /api/entrar')
})

it('quem não tem o módulo vê um aviso, sem abas, e pode trocar de pessoa', async () => {
  quem = { ...RUI, modulos: ['lista'] }
  render(<Casca />)
  expect(await screen.findByText('rui, você ainda não tem acesso ao calendário.')).toBeTruthy()
  expect(screen.queryByRole('navigation')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Trocar de pessoa' }))
  expect(await screen.findByRole('heading', { name: 'Quem é você?' })).toBeTruthy()
  await waitFor(() => expect(pedidos).toContain('POST /api/sair'))
})

it('com o servidor fora do ar diz que não soube quem entrou, e tenta de novo', async () => {
  vi.mocked(fetch).mockImplementationOnce(async () => new Response('', { status: 503 }))
  render(<Casca />)
  fireEvent.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
  await abas()
})
