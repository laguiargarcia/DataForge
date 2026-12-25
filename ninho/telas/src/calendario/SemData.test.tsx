// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { SemData } from './SemData'
import { completarOJsdom, RUI, ServidorFalso } from './servidorFalso'

// A tela Sem data (df-8j22x.23) contra um servidor falso: a lista, os sete dias que recebem o que se arrasta e a folha.

const HOJE = '2026-12-21'   // segunda
const PATCH = 'PATCH /api/calendario/itens/1'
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

const semData = (titulo: string, resto = {}) => servidor.novo({ tipo: 'afazer', titulo, de: null, ate: null, ...resto })
const abrir = async (de: string | null = null) => {
  render(<SemData aberta eu={RUI.id} de={de} conta={null} filtro={null} aoLerPessoas={() => {}} />)
  await screen.findByRole('list', { name: 'Próximos sete dias' })
}
const dias = () => within(screen.getByRole('list', { name: 'Próximos sete dias' })).getAllByRole('listitem')
const ditos = () => dias().map(d => d.querySelector('.sr-only')?.textContent)
const aFazer = () => within(screen.getByRole('list', { name: 'A fazer' })).getAllByRole('listitem').map(l => l.textContent)
const sub = () => screen.getByRole('banner').querySelector('p')?.textContent
const aviso = () => screen.getByRole('status').textContent
const tocar = (nome: string) => fireEvent.click(screen.getByRole('button', { name: nome }))

/** O dedo pousa nos tracinhos do item e anda até `destino`, sem soltar. O jsdom não sabe o que está embaixo do dedo. */
function puxar(titulo: string, destino: Element) {
  document.elementFromPoint = () => destino
  const linha = screen.getByRole('button', { name: titulo }).closest('li')!
  fireEvent.pointerDown(within(linha).getByTestId('tracinhos'), { pointerId: 1, isPrimary: true, clientX: 300, clientY: 400 })
  fireEvent.pointerMove(window, { pointerId: 1, clientX: 100, clientY: 100 })
}
const soltar = (pointerId = 1) => fireEvent.pointerUp(window, { pointerId, clientX: 100, clientY: 100 })

it('mostra os afazeres sem dia e, no alto, os próximos sete dias com o que têm', async () => {
  semData('Pintar')
  semData('Consertar a gaveta')
  servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', de: '2026-12-23', ate: '2026-12-23' })
  await abrir()
  expect(aFazer()).toEqual(['PintarR', 'Consertar a gavetaR'])
  expect(sub()).toBe('2 afazeres')
  expect(ditos()).toHaveLength(7)
  expect(ditos().slice(0, 3)).toEqual(['seg, 21 de dezembro', 'ter, 22 de dezembro', 'qua, 23 de dezembro, 1 item'])
  expect(ditos()[6]).toBe('dom, 27 de dezembro')
  expect(screen.queryByText('Dentista')).toBeNull()
})

it('sem nenhum, diz que não há', async () => {
  await abrir()
  expect(screen.getByText('Nada sem data')).toBeTruthy()
})

it('o filtro vale para a lista e para as marcas dos dias', async () => {
  semData('Pintar')
  semData('Prova', { dono: 'p-lia' })
  servidor.novo({ tipo: 'lembrete', titulo: 'Feira' })
  await abrir('p-lia')
  expect(aFazer()).toEqual(['ProvaL'])
  expect(sub()).toBe('1 afazer')
  expect(ditos()[0]).toBe('seg, 21 de dezembro')
})

it('arrastado até um dia, sai daqui e fica nele, e Desfazer o devolve', async () => {
  semData('Pintar')
  await abrir()
  puxar('Pintar', dias()[2].lastElementChild!)
  expect(screen.getByTestId('fantasma').textContent).toBe('Pintar')
  expect(dias().map(d => d.className.includes('bg-marca'))).toEqual([false, false, true, false, false, false, false])
  soltar()
  expect(screen.queryByTestId('fantasma')).toBeNull()
  expect(screen.getByText('Nada sem data')).toBeTruthy()   // antes da resposta
  await waitFor(() => expect(aviso()).toBe('Foi para qua 23Desfazer'))
  expect(servidor.itens[0]).toMatchObject({ de: '2026-12-23', ate: '2026-12-23' })
  await waitFor(() => expect(ditos()[2]).toBe('qua, 23 de dezembro, 1 item'))
  tocar('Desfazer')
  await waitFor(() => expect(aFazer()).toEqual(['PintarR']))
  expect(servidor.itens[0].de).toBeNull()
})

it('solto fora dos dias, cancelado ou com outro dedo, não muda nada', async () => {
  semData('Pintar')
  await abrir()
  puxar('Pintar', document.body)
  soltar()
  expect(screen.queryByTestId('fantasma')).toBeNull()
  puxar('Pintar', dias()[2])
  fireEvent.pointerCancel(window, { pointerId: 1 })
  expect(screen.queryByTestId('fantasma')).toBeNull()
  puxar('Pintar', dias()[2])
  soltar(2)
  expect(screen.getByTestId('fantasma')).toBeTruthy()
  expect(servidor.pedidos).not.toContain(PATCH)
})

it('sem rede, volta à lista e a tela diz qual não foi', async () => {
  semData('Pintar')
  await abrir()
  servidor.trocas.set(PATCH, () => Promise.reject(new TypeError('sem rede')))
  puxar('Pintar', dias()[1])
  soltar()
  expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível levar “Pintar” para amanhã')
  await waitFor(() => expect(aFazer()).toEqual(['PintarR']))
})

it('quem não arrasta escolhe o dia na folha do item', async () => {
  semData('Pintar')
  await abrir()
  tocar('Pintar')
  const folha = within(screen.getByRole('dialog', { name: 'Editar' }))
  const chave = folha.getByRole('switch', { name: 'Sem data' })
  expect(chave.getAttribute('aria-checked')).toBe('true')
  fireEvent.click(chave)
  expect(folha.getByLabelText<HTMLInputElement>('De').value).toBe(HOJE)
  fireEvent.change(folha.getByLabelText('De'), { target: { value: '2026-12-24' } })
  fireEvent.click(folha.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(aviso()).toBe('Foi para qui 24Desfazer'))
  expect(servidor.itens[0]).toMatchObject({ de: '2026-12-24', ate: '2026-12-24' })
  expect(await screen.findByText('Nada sem data')).toBeTruthy()
})

it('marcado, vai para os Feitos, sem os tracinhos, e Desfazer o devolve', async () => {
  semData('Pintar')
  await abrir()
  fireEvent.click(screen.getByRole('checkbox', { name: 'Pintar' }))
  expect(await screen.findByText('Feitos (1)')).toBeTruthy()
  expect(screen.queryByTestId('tracinhos')).toBeNull()
  expect(sub()).toBe('0 afazeres')
  tocar('Desfazer')
  await waitFor(() => expect(aFazer()).toEqual(['PintarR']))
})

it('o "+" cria aqui um afazer sem data; com data, ele vai para o dia', async () => {
  await abrir()
  const criar = (titulo: string, preencher = (_: ReturnType<typeof within>) => {}) => {
    tocar('Criar')
    const folha = within(screen.getByRole('dialog', { name: 'Criar' }))
    fireEvent.change(folha.getByLabelText('Título'), { target: { value: titulo } })
    preencher(folha)
    fireEvent.click(folha.getByRole('button', { name: 'Criar' }))
  }
  criar('Pintar')
  await waitFor(() => expect(aviso()).toBe('Criado sem dataDesfazer'))
  await waitFor(() => expect(aFazer()).toEqual(['PintarR']))
  criar('Dentista', folha => fireEvent.click(folha.getByRole('button', { name: 'Compromisso' })))
  await waitFor(() => expect(aviso()).toBe('Criado para hojeDesfazer'))
  await waitFor(() => expect(ditos()[0]).toBe('seg, 21 de dezembro, 1 item'))
  expect(aFazer()).toEqual(['PintarR'])
})

it('à meia-noite os sete dias passam a contar do dia novo', async () => {
  await abrir()
  servidor.hoje = '2026-12-22'
  vi.setSystemTime(new Date(2026, 11, 22, 0, 1))
  await vi.advanceTimersByTimeAsync(20_000)
  await waitFor(() => expect(ditos()[0]).toBe('ter, 22 de dezembro'))
})

it('sem o servidor diz, e tenta de novo', async () => {
  servidor.trocas.set('GET /api/calendario/sem-data', () => new Response('', { status: 503 }))
  render(<SemData aberta eu={RUI.id} de={null} conta={null} filtro={null} aoLerPessoas={() => {}} />)
  await screen.findByText(/^Não foi possível carregar o calendário/)
  servidor.trocas.clear()
  tocar('Tentar de novo')
  expect(await screen.findByText('Nada sem data')).toBeTruthy()
})
