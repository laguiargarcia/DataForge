// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { completarOJsdom, RUI, ServidorFalso } from './servidorFalso'
import { TelasComData } from './TelasComData'

// A tela Semana (df-8j22x.22) contra um servidor falso: os sete dias com as marcas e a lista do dia tocado.

const HOJE = '2026-12-21'   // segunda
let servidor: ServidorFalso

beforeEach(() => {
  completarOJsdom()
  vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date(2026, 11, 21, 9, 15) })
  servidor = new ServidorFalso(HOJE)
  vi.stubGlobal('fetch', servidor.fetch)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

const tela = (de: string | null) => <TelasComData aberta vista="semana" eu={RUI.id} de={de} conta={null} filtro={null} aoLerPessoas={() => {}} />
const abrir = async (de: string | null = null) => {
  const { rerender } = render(tela(de))
  await screen.findByRole('group', { name: 'Dias da semana' })
  return { filtrar: (novo: string | null) => rerender(tela(novo)) }
}
const dias = () => within(screen.getByRole('group', { name: 'Dias da semana' })).getAllByRole('button')
const dia = (nome: RegExp) => within(screen.getByRole('group', { name: 'Dias da semana' })).getByRole('button', { name: nome })
const marcas = (nome: RegExp) => within(dia(nome)).getByTestId('marcas')
const tipos = (nome: RegExp) => [...marcas(nome).children].map(m => m.getAttribute('data-tipo'))
const tocar = (nome: string) => fireEvent.click(screen.getByRole('button', { name: nome }))
const escolhidos = () => dias().filter(d => d.getAttribute('aria-pressed') === 'true').map(d => d.getAttribute('aria-label'))
const alto = () => [screen.getByRole('heading', { level: 1 }).textContent, screen.getByRole('banner').querySelector('p')?.textContent]

it('mostra de domingo a sábado, com hoje escolhido e a lista dele, com os horários em linhas', async () => {
  servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', inicio: '10:00', fim: '11:00' })
  servidor.novo({ tipo: 'compromisso', titulo: 'Feriado' })
  servidor.novo({ tipo: 'afazer', titulo: 'Pintar', de: '2026-12-18', ate: '2026-12-18' })
  await abrir()
  expect(alto()).toEqual(['Semana', '20 a 26 de dezembro'])
  expect(dias().map(d => d.textContent)).toEqual(['dom20', 'seg21', 'ter22', 'qua23', 'qui24', 'sex25', 'sáb26'])
  expect(escolhidos()).toEqual(['seg, 21 de dezembro, 2 itens'])
  expect(dia(/^seg/).getAttribute('aria-current')).toBe('date')
  expect(screen.getAllByRole('list').map(l => l.getAttribute('aria-label'))).toEqual(['Atrasados', 'Horários'])
  expect(within(screen.getByRole('list', { name: 'Horários' })).getAllByRole('listitem').map(l => l.textContent))
    .toEqual(['Feriadodia inteiroR', 'Dentista10:00 – 11:00R'])
  expect(screen.queryByRole('button', { name: /^Criar às/ })).toBeNull()
})

it('cada tipo tem a sua marca, até quatro por dia, sem o que já se fez, e o de vários dias está em todos', async () => {
  servidor.novo({ tipo: 'compromisso', titulo: 'Viagem', de: '2026-12-22', ate: '2026-12-24' })
  servidor.novo({ tipo: 'afazer', titulo: 'Lixo', de: '2026-12-23', ate: '2026-12-23' })
  servidor.novo({ tipo: 'lembrete', titulo: 'Feira', de: '2026-12-23', ate: '2026-12-23' })
  servidor.novo({ tipo: 'afazer', titulo: 'Feito', de: '2026-12-25', ate: '2026-12-25' })
  servidor.marcado('4')
  for (const titulo of ['A', 'B', 'C', 'D', 'E']) servidor.novo({ tipo: 'lembrete', titulo, de: '2026-12-26', ate: '2026-12-26' })
  await abrir()
  expect(tipos(/^ter/)).toEqual(['compromisso'])
  expect(tipos(/^qua/)).toEqual(['compromisso', 'afazer', 'lembrete'])
  expect(tipos(/^qui/)).toEqual(['compromisso'])
  expect(tipos(/^sex/)).toEqual([])
  expect(tipos(/^sáb/)).toHaveLength(4)
  expect(dia(/^sáb/).getAttribute('aria-label')).toBe('sáb, 26 de dezembro, 5 itens')
})

it('um toque num dia mostra o que há nele, e o filtro vale para as marcas e a lista', async () => {
  servidor.novo({ tipo: 'afazer', titulo: 'Lixo', de: '2026-12-24', ate: '2026-12-24' })
  servidor.novo({ tipo: 'lembrete', titulo: 'Prova', de: '2026-12-24', ate: '2026-12-24', dono: 'p-lia' })
  const { filtrar } = await abrir()
  expect(screen.queryByText('Lixo')).toBeNull()
  fireEvent.click(dia(/^qui/))
  expect(escolhidos()).toEqual(['qui, 24 de dezembro, 2 itens'])
  expect(screen.getByText('Lixo')).toBeTruthy()
  expect(screen.getByText('Prova')).toBeTruthy()
  filtrar(RUI.id)
  expect(tipos(/^qui/)).toEqual(['afazer'])
  expect(screen.queryByText('Prova')).toBeNull()
  tocar('Hoje')
  expect(escolhidos()).toEqual(['seg, 21 de dezembro'])
})

it('as setas trocam a semana, com o mesmo dia dela, e passam do ano', async () => {
  servidor.novo({ tipo: 'lembrete', titulo: 'Longe', de: '2027-01-11', ate: '2027-01-11' })
  await abrir()
  tocar('Semana seguinte')
  expect(alto()).toEqual(['Semana', '27 de dezembro a 2 de janeiro de 2027'])
  expect(escolhidos()).toEqual(['seg, 28 de dezembro'])
  tocar('Semana seguinte')
  tocar('Semana seguinte')
  expect(await screen.findByText('Longe')).toBeTruthy()
  for (let i = 0; i < 4; i++) tocar('Semana anterior')
  expect(alto()).toEqual(['Semana', '13 a 19 de dezembro'])
})

it('marcar um afazer tira a marca do dia no toque', async () => {
  servidor.novo({ tipo: 'afazer', titulo: 'Lixo' })
  await abrir()
  expect(tipos(/^seg/)).toEqual(['afazer'])
  fireEvent.click(screen.getByRole('checkbox', { name: 'Lixo' }))
  expect(tipos(/^seg/)).toEqual([])
  await act(() => vi.advanceTimersByTimeAsync(1000))
  expect(screen.getByRole('status').textContent).toContain('Feito')
})
