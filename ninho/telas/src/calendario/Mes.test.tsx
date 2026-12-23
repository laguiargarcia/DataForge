// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { completarOJsdom, RUI, ServidorFalso } from './servidorFalso'
import { TelasComData } from './TelasComData'

// A tela Mês (df-8j22x.22) contra um servidor falso: a grade com as marcas e a lista do dia tocado.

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

const tela = (de: string | null) => <TelasComData aberta vista="mes" eu={RUI.id} de={de} conta={null} filtro={null} aoLerPessoas={() => {}} />
const abrir = async (de: string | null = null) => {
  const { rerender } = render(tela(de))
  await screen.findByRole('group', { name: 'Dias do mês' })
  return { filtrar: (novo: string | null) => rerender(tela(novo)) }
}
const dias = () => within(screen.getByRole('group', { name: 'Dias do mês' })).getAllByRole('button')
const dia = (nome: RegExp) => within(screen.getByRole('group', { name: 'Dias do mês' })).getByRole('button', { name: nome })
const marcas = (nome: RegExp) => within(dia(nome)).getByTestId('marcas')
const tipos = (nome: RegExp) => [...marcas(nome).children].map(m => m.getAttribute('data-tipo'))
const tocar = (nome: string) => fireEvent.click(screen.getByRole('button', { name: nome }))
const escolhidos = () => dias().filter(d => d.getAttribute('aria-pressed') === 'true').map(d => d.getAttribute('aria-label'))
const alto = () => [screen.getByRole('heading', { level: 1 }).textContent, screen.getByRole('banner').querySelector('p')?.textContent]
const arrastar = (dx: number) => {
  fireEvent.touchStart(screen.getByRole('main'), { touches: [{ clientX: 200, clientY: 100 }] })
  fireEvent.touchEnd(screen.getByRole('main'), { changedTouches: [{ clientX: 200 + dx, clientY: 105 }] })
}

it('mostra as semanas inteiras do mês, com hoje escolhido, a data e a lista dele', async () => {
  servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', inicio: '10:00', fim: '11:00' })
  servidor.novo({ tipo: 'lembrete', titulo: 'Virada', de: '2027-01-01', ate: '2027-01-01' })
  await abrir()
  expect(alto()).toEqual(['Dezembro', '2026'])
  expect(dias()).toHaveLength(35)
  expect([dias()[0], dias()[34]].map(d => d.getAttribute('aria-label'))).toEqual(['dom, 29 de novembro', 'sáb, 2 de janeiro de 2027'])
  expect(escolhidos()).toEqual(['seg, 21 de dezembro, 1 item'])
  expect(screen.getByRole('heading', { level: 2, name: 'seg, 21 de dezembro' })).toBeTruthy()
  expect(screen.getByText('Dentista')).toBeTruthy()
  expect(tipos(/ 1 de janeiro/)).toEqual(['lembrete'])
})

it('um toque num dia mostra os itens dele sem reler; num de outro mês, leva a esse mês, de seis semanas', async () => {
  servidor.novo({ tipo: 'afazer', titulo: 'Lixo', de: '2026-12-10', ate: '2026-12-10' })
  servidor.novo({ tipo: 'compromisso', titulo: 'Virada', de: '2027-01-01', ate: '2027-01-01' })
  await abrir()
  fireEvent.click(dia(/ 10 de/))
  await act(() => vi.advanceTimersByTimeAsync(0))
  const lidas = () => servidor.pedidos.filter(p => p === 'GET /api/calendario/dias').length
  const antes = lidas()
  fireEvent.click(dia(/ 11 de/))
  fireEvent.click(dia(/ 10 de/))
  expect(screen.getByText('Lixo')).toBeTruthy()
  expect(lidas()).toBe(antes)
  fireEvent.click(dia(/ 1 de janeiro/))
  expect(alto()).toEqual(['Janeiro', '2027'])
  expect(dias()).toHaveLength(42)
  expect(await screen.findByText('Virada')).toBeTruthy()
})

it('o dedo e as setas trocam o mês: outro começa no dia 1, e o de hoje, em hoje', async () => {
  servidor.novo({ tipo: 'lembrete', titulo: 'Matrícula', de: '2027-02-01', ate: '2027-02-01' })
  await abrir()
  arrastar(-100)
  expect(alto()).toEqual(['Janeiro', '2027'])
  expect(escolhidos()).toEqual(['sex, 1 de janeiro de 2027'])
  tocar('Mês seguinte')
  expect(await screen.findByText('Matrícula')).toBeTruthy()
  arrastar(100)
  tocar('Mês anterior')
  expect(alto()).toEqual(['Dezembro', '2026'])
  await waitFor(() => expect(escolhidos()).toEqual(['seg, 21 de dezembro']))
})

it('hoje segue em vermelho na grade de outro mês', async () => {
  servidor.hoje = '2026-12-31'
  await abrir()
  const numero = () => within(dia(/ 31 de dezembro/)).getByText('31').className
  expect(numero()).toContain('text-alerta')
  tocar('Mês seguinte')
  await waitFor(() => expect(dia(/ 31 de dezembro/).getAttribute('aria-label')).toBe('qui, 31 de dezembro'))
  expect(numero()).toContain('text-alerta')
  expect(numero()).not.toContain('text-secundario')
})

it('sem o servidor, o dia que não se leu diz isso, em vez de parecer livre, e a tela tenta de novo', async () => {
  servidor.novo({ tipo: 'lembrete', titulo: 'Matrícula', de: '2027-01-20', ate: '2027-01-20' })
  await abrir()
  servidor.trocas.set('GET /api/calendario/dias', () => Response.json({ detail: 'fora do ar' }, { status: 503 }))
  tocar('Mês seguinte')
  expect((await screen.findByRole('alert')).textContent).toContain('fora do ar')
  expect(dia(/ 20 de janeiro/).getAttribute('aria-label')).toBe('qua, 20 de janeiro de 2027, ainda não lido')
  fireEvent.click(dia(/ 1 de janeiro/))   // este dia já se tinha lido em dezembro
  expect(screen.getByText('Dia livre')).toBeTruthy()
  servidor.trocas.clear()
  tocar('Tentar de novo')
  await waitFor(() => expect(tipos(/ 20 de janeiro/)).toEqual(['lembrete']))
})

it('criado noutro dia do mesmo mês, a lista vai até ele e o mostra', async () => {
  await abrir()
  fireEvent.click(dia(/ 10 de/))
  tocar('Criar')
  const folha = within(screen.getByRole('dialog', { name: 'Criar' }))
  expect(folha.getByLabelText<HTMLInputElement>('Dia').value).toBe('2026-12-10')
  fireEvent.change(folha.getByLabelText('Título'), { target: { value: 'Consulta' } })
  fireEvent.change(folha.getByLabelText('Dia'), { target: { value: '2026-12-15' } })
  fireEvent.click(folha.getByRole('button', { name: 'Criar' }))
  expect(await screen.findByText('Consulta')).toBeTruthy()
  expect(escolhidos()).toEqual(['ter, 15 de dezembro, 1 item'])
})

it('com o aparelho noutro mês, mostra o mês do hoje do servidor', async () => {
  vi.setSystemTime(new Date(2027, 0, 1, 0, 5))   // 31 de dezembro ainda está na grade de janeiro, e o mês dele não
  servidor.hoje = '2026-12-31'
  servidor.novo({ tipo: 'afazer', titulo: 'Começo', de: '2026-12-02', ate: '2026-12-02' })
  await abrir()
  expect(alto()).toEqual(['Dezembro', '2026'])
  expect(tipos(/ 2 de dezembro/)).toEqual(['afazer'])
})
