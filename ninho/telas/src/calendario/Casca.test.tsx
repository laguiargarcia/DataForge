// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { pedir } from '../pedido'
import { Casca } from './Casca'
import { completarOJsdom, RUI, ServidorFalso } from './servidorFalso'

// A casca do calendário (df-8j22x.17) contra um servidor falso: quem entrou decide o que ela mostra.
let servidor: ServidorFalso

beforeEach(() => {
  completarOJsdom()
  servidor = new ServidorFalso('2026-12-21')
  vi.stubGlobal('fetch', vi.fn(servidor.fetch))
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
  expect(screen.getByRole('button', { name: 'Conta de rui' }).textContent).toBe('R')
})

it('a inicial abre a conta, e dela se troca de pessoa', async () => {
  render(<Casca />)
  await abas()
  fireEvent.click(screen.getByRole('button', { name: 'Conta de rui' }))
  const conta = within(screen.getByRole('dialog', { name: 'Conta' }))
  expect(conta.getByRole('heading', { name: 'rui' })).toBeTruthy()
  fireEvent.click(conta.getByRole('button', { name: 'Trocar de pessoa' }))
  expect(await screen.findByRole('heading', { name: 'Quem é você?' })).toBeTruthy()
  await waitFor(() => expect(servidor.pedidos).toContain('POST /api/sair'))
})

it('a sessão que acaba sozinha não deixa a conta aberta nem a aba para quem entrar depois', async () => {
  render(<Casca />)
  fireEvent.click((await abas()).getByRole('button', { name: 'Semana' }))
  fireEvent.click(within(naTela('Semana').closest('header')!).getByRole('button', { name: 'Conta de rui' }))
  expect(screen.getByRole('dialog', { name: 'Conta' })).toBeTruthy()
  servidor.quem = null
  await act(() => pedir('GET', 'api/eu').catch(() => undefined))   // o 401 de um pedido qualquer
  fireEvent.click(await screen.findByRole('button', { name: 'rui' }))
  await abas()
  expect(naTela('Hoje')).toBeTruthy()
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('ir a Sem data e voltar dela começa no alto da página', async () => {
  render(<Casca />)
  const barra = await abas()
  window.scrollTo = vi.fn()
  for (const nome of ['Sem data', 'Hoje']) fireEvent.click(barra.getByRole('button', { name: nome }))
  expect(vi.mocked(window.scrollTo).mock.calls).toEqual([[0, 0], [0, 0]])
})

it('cada aba abre a sua tela, e só ela', async () => {
  render(<Casca />)
  const barra = await abas()
  await screen.findByText('seg, 21 de dezembro')   // antes de ler, o Mês não sabe que mês é
  for (const [nome, titulo] of [['Semana', 'Semana'], ['Mês', 'Dezembro'], ['Sem data', 'Sem data'], ['Hoje', 'Hoje']]) {
    fireEvent.click(barra.getByRole('button', { name: nome }))
    expect(screen.getAllByRole('heading', { level: 1 }).map(h => h.textContent)).toEqual([titulo])
    expect(barra.getByRole('button', { name: nome }).getAttribute('aria-current')).toBe('page')
  }
})

it('o dia escolhido numa tela é o das outras duas com data', async () => {
  servidor.novo({ tipo: 'lembrete', titulo: 'Lixo', de: '2026-12-10', ate: '2026-12-10' })
  render(<Casca />)
  const barra = await abas()
  await screen.findByText('Dia livre')
  fireEvent.click(barra.getByRole('button', { name: 'Mês' }))
  fireEvent.click(await screen.findByRole('button', { name: /^qui, 10 de dezembro/ }))
  expect(await screen.findByText('Lixo')).toBeTruthy()
  fireEvent.click(barra.getByRole('button', { name: 'Semana' }))
  expect(screen.getByRole('button', { name: /^qui, 10 de dezembro/ }).getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(barra.getByRole('button', { name: 'Hoje' }))
  expect(naTela('Qui 10')).toBeTruthy()
  expect(await screen.findByText('Lixo')).toBeTruthy()
})

it('um toque num dos sete dias de Sem data abre Hoje nele, e quem entra depois começa no dia de hoje', async () => {
  servidor.novo({ tipo: 'lembrete', titulo: 'Lixo', de: '2026-12-23', ate: '2026-12-23' })
  render(<Casca />)
  const barra = await abas()
  fireEvent.click(barra.getByRole('button', { name: 'Sem data' }))
  fireEvent.click(await screen.findByRole('button', { name: 'qua, 23 de dezembro, 1 item' }))
  expect(naTela('Qua 23')).toBeTruthy()
  expect(barra.getByRole('button', { name: 'Hoje' }).getAttribute('aria-current')).toBe('page')
  expect(await screen.findByText('Lixo')).toBeTruthy()
  servidor.quem = null
  await act(() => pedir('GET', 'api/eu').catch(() => undefined))
  fireEvent.click(await screen.findByRole('button', { name: 'rui' }))
  await screen.findByText('seg, 21 de dezembro')
  expect(naTela('Hoje')).toBeTruthy()
})

it('sem sessão pergunta quem é, e um toque no nome abre as abas', async () => {
  servidor.quem = null
  render(<Casca />)
  fireEvent.click(await screen.findByRole('button', { name: 'rui' }))
  await abas()
  expect(servidor.pedidos).toContain('POST /api/entrar')
})

it('quem não tem o módulo vê um aviso, sem abas, e pode trocar de pessoa', async () => {
  servidor.quem = { ...RUI, modulos: ['lista'] }
  render(<Casca />)
  expect(await screen.findByText('rui, você ainda não tem acesso ao calendário.')).toBeTruthy()
  expect(screen.queryByRole('navigation')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Trocar de pessoa' }))
  expect(await screen.findByRole('heading', { name: 'Quem é você?' })).toBeTruthy()
  await waitFor(() => expect(servidor.pedidos).toContain('POST /api/sair'))
})

it('com o servidor fora do ar diz que não soube quem entrou, e tenta de novo', async () => {
  vi.mocked(fetch).mockImplementationOnce(async () => new Response('', { status: 503 }))
  render(<Casca />)
  fireEvent.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
  expect((await abas()).getAllByRole('button')).toHaveLength(4)
})

it('o filtro fica em todas as telas com a mesma escolha, e quem entra depois começa em Todos', async () => {
  servidor.novo({ tipo: 'afazer', titulo: 'Lixo' })
  servidor.novo({ tipo: 'afazer', titulo: 'Prova', dono: 'p-lia' })
  render(<Casca />)
  const barra = await abas()
  await screen.findByText('Lixo')
  const filtro = () => within(screen.getByRole('group', { name: 'De quem' }))
  const escolhido = () => filtro().getAllByRole('button', { pressed: true }).map(b => b.textContent)
  await filtro().findByRole('button', { name: 'lia' })
  expect(filtro().getAllByRole('button').map(b => b.textContent)).toEqual(['Todos', 'Meus', 'lia'])
  fireEvent.click(filtro().getByRole('button', { name: 'lia' }))
  expect(screen.queryByText('Lixo')).toBeNull()
  expect(screen.getByText('Prova')).toBeTruthy()
  fireEvent.click(barra.getByRole('button', { name: 'Semana' }))
  expect(escolhido()).toEqual(['lia'])
  servidor.quem = null
  await act(() => pedir('GET', 'api/eu').catch(() => undefined))
  fireEvent.click(await screen.findByRole('button', { name: 'rui' }))
  await abas()
  expect(escolhido()).toEqual(['Todos'])
})
