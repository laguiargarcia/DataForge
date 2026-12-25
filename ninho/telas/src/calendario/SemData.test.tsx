// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { INTERVALO } from '../dados'
import { SemData } from './SemData'
import { completarOJsdom, RUI, ServidorFalso } from './servidorFalso'

// A tela Sem data (df-8j22x.23) contra um servidor falso: a lista, os sete dias que recebem o que se arrasta e a folha.

const HOJE = '2026-12-21'   // segunda
const PATCH = 'PATCH /api/calendario/itens/1'
let servidor: ServidorFalso
const verDia = vi.fn()

beforeEach(() => {
  completarOJsdom()
  verDia.mockClear()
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
  render(<SemData aberta eu={RUI.id} de={de} conta={null} filtro={null} aoLerPessoas={() => {}} verDia={verDia} />)
  await screen.findByRole('list', { name: 'Próximos sete dias' })
}
const dias = () => within(screen.getByRole('list', { name: 'Próximos sete dias' })).getAllByRole('button')
const ditos = () => dias().map(d => d.getAttribute('aria-label'))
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
  expect(dias().map(d => d.classList.contains('bg-marca'))).toEqual([false, false, true, false, false, false, false])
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
  fireEvent.pointerMove(window, { pointerId: 2, clientX: 9, clientY: 9 })
  expect(screen.getByTestId('fantasma').style.left).toBe('100px')
  fireEvent.pointerCancel(window, { pointerId: 1 })
  fireEvent.pointerDown(screen.getByTestId('tracinhos'), { pointerId: 2, isPrimary: false })
  fireEvent.pointerDown(screen.getByTestId('tracinhos'), { pointerId: 1, isPrimary: true, button: 2 })
  expect(screen.queryByTestId('fantasma')).toBeNull()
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

const SEM_DATA = 'GET /api/calendario/sem-data'
const foraDaRede = () => Promise.reject(new TypeError('sem rede'))
const levarA = (titulo: string, n: number) => { puxar(titulo, dias()[n]); soltar() }

it('foi, e a leitura seguinte falhou: não volta à lista, e Desfazer o devolve', async () => {
  semData('Pintar')
  await abrir()
  servidor.trocas.set(SEM_DATA, foraDaRede)
  levarA('Pintar', 2)
  await screen.findByText(/^Não foi possível reler o calendário/)
  expect(screen.queryByRole('button', { name: 'Pintar' })).toBeNull()
  servidor.trocas.clear()
  tocar('Desfazer')
  await waitFor(() => expect(aFazer()).toEqual(['PintarR']))
})

it('dois levados em seguida: o primeiro não volta à lista enquanto a leitura do segundo não chega', async () => {
  semData('Pintar')
  semData('Lixar')
  await abrir()
  const leituras: (() => void)[] = []
  servidor.trocas.set(SEM_DATA, () => new Promise(responder => {
    leituras.push(() => responder(Response.json({ hoje: HOJE, itens: [] })))
  }))
  levarA('Pintar', 1)
  await waitFor(() => expect(leituras).toHaveLength(1))
  levarA('Lixar', 2)
  await waitFor(() => expect(leituras).toHaveLength(2))
  await act(async () => leituras[0]())   // já não é a mais recente
  expect(screen.getByText('Nada sem data')).toBeTruthy()
  await act(async () => leituras[1]())
  expect(screen.getByText('Nada sem data')).toBeTruthy()
})

it.each([['o mesmo dia', 2, 1], ['outro dia', 3, 2]])('valeu sem resposta nem leitura; levado de novo, a %s, Desfazer o deixa sem data', async (_, n, mudancas) => {
  semData('Pintar')
  await abrir()
  servidor.trocas.set(SEM_DATA, foraDaRede)
  servidor.semResposta.add(PATCH)
  levarA('Pintar', 2)
  await screen.findByRole('alert')
  await waitFor(() => expect(aFazer()).toEqual(['PintarR']))
  expect(servidor.itens[0].de).toBe('2026-12-23')
  servidor.trocas.clear()
  levarA('Pintar', n)
  await waitFor(() => expect(aviso()).toMatch(/^Foi para/))
  expect(new Set(servidor.ops).size).toBe(mudancas)
  tocar('Desfazer')
  await waitFor(() => expect(servidor.itens[0].de).toBeNull())
  await waitFor(() => expect(aFazer()).toEqual(['PintarR']))
})

it('depois de uma leitura que o mostra sem data, o mesmo dia é outra mudança', async () => {
  semData('Pintar')
  await abrir()
  servidor.trocas.set(PATCH, foraDaRede)
  for (const vez of [1, 2]) {
    levarA('Pintar', 2)
    await waitFor(() => expect(servidor.ops).toHaveLength(vez))
    await waitFor(() => expect(aFazer()).toEqual(['PintarR']))
  }
  expect(new Set(servidor.ops).size).toBe(2)
})

it('um toque num dos sete dias o abre, e no de hoje abre hoje', async () => {
  await abrir()
  fireEvent.click(dias()[2])
  fireEvent.click(dias()[0])
  expect(verDia.mock.calls).toEqual([['2026-12-23'], [null]])
})

it('quem não arrasta escolhe o dia na folha do item', async () => {
  semData('Pintar')
  await abrir()
  tocar('Pintar')
  expect(within(screen.getByRole('dialog', { name: 'Ver' })).getByText('Sem data')).toBeTruthy()
  tocar('Editar')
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
  await act(() => vi.advanceTimersByTimeAsync(INTERVALO + 1000))   // a primeira volta do carimbo, que relê sempre
  servidor.hoje = '2026-12-22'
  vi.setSystemTime(new Date(2026, 11, 22, 0, 1))
  for (const ms of [20_000, 30_000]) await act(() => vi.advanceTimersByTimeAsync(ms))   // o tique do relógio, e a espera pelo dia do servidor
  await waitFor(() => expect(ditos()[0]).toBe('ter, 22 de dezembro'))
})

it('sem o servidor diz, e tenta de novo', async () => {
  servidor.trocas.set('GET /api/calendario/sem-data', () => new Response('', { status: 503 }))
  render(<SemData aberta eu={RUI.id} de={null} conta={null} filtro={null} aoLerPessoas={() => {}} verDia={verDia} />)
  await screen.findByText(/^Não foi possível carregar o calendário/)
  servidor.trocas.clear()
  tocar('Tentar de novo')
  expect(await screen.findByText('Nada sem data')).toBeTruthy()
})
