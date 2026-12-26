// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { CORES } from '../listas'
import { ESPERA } from './api'
import { completarOJsdom, RUI, ServidorFalso } from './servidorFalso'
import { SemData } from './SemData'
import { TelaDeTeste } from './telaDeTeste'
import type { Vista } from './TelasComData'

// As etiquetas (df-8j22x.24) contra um servidor falso: nas folhas Criar e Editar, e a cor delas nas telas.

const HOJE = '2026-12-21'
const [AZUL, VERDE] = CORES
const CASA = { id: 'e-casa', nome: 'casa', cor: VERDE.cor }
const POST = 'POST /api/calendario/etiquetas'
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

const abrir = (vista: Vista = 'hoje') =>
  render(<TelaDeTeste vista={vista} de={null} />)
const folha = () => within(screen.getByRole('dialog'))
const tocar = (nome: string) => fireEvent.click(folha().getByRole('button', { name: nome }))
const nomear = (nome: string) => fireEvent.change(folha().getByLabelText('Nome da etiqueta'), { target: { value: nome } })
const chip = (nome: string) => within(folha().getByRole('group', { name: 'Etiqueta' })).queryByRole('button', { name: nome })
const escolhida = (nome: string) => chip(nome)?.getAttribute('aria-pressed')
const abrirItem = async (nome: string) => { abrir(); fireEvent.click(await screen.findByText(nome)); tocar('Editar') }
/** Uma cor como o jsdom a escreve. */
const rgb = (cor: string) => `rgb(${[1, 3, 5].map(k => parseInt(cor.slice(k, k + 2), 16)).join(', ')})`

it('no "+", em Mais opções, cria uma etiqueta com nome e cor; ela fica escolhida e o item nasce com a cor', async () => {
  abrir()
  fireEvent.click(await screen.findByRole('button', { name: 'Criar' }))
  fireEvent.change(folha().getByLabelText('Título'), { target: { value: 'Faxina' } })
  tocar('Mais opções')
  tocar('Nova etiqueta')
  expect(folha().getByRole<HTMLButtonElement>('button', { name: 'Criar etiqueta' }).disabled).toBe(true)
  nomear(' casa ')
  tocar('Verde')
  fireEvent.keyDown(folha().getByLabelText('Nome da etiqueta'), { key: 'Enter' })   // cria a etiqueta, e não o item
  await waitFor(() => expect(escolhida('casa')).toBe('true'))
  expect(servidor.etiquetas).toEqual([{ id: expect.stringMatching(/^[0-9a-f]{32}$/), nome: 'casa', cor: VERDE.cor }])
  expect(servidor.itens).toEqual([])
  expect(folha().queryByLabelText('Nome da etiqueta')).toBeNull()
  tocar('Criar')
  const item = await screen.findByText('Faxina')
  expect(item.closest('li')?.style.backgroundColor).toBe(rgb(VERDE.cor))
  expect(servidor.itens[0].etiqueta_id).toBe(servidor.etiquetas[0].id)
})

it('um toque na escolhida a tira, e só a etiqueta vai no pedido', async () => {
  servidor.etiquetas = [CASA]
  servidor.novo({ tipo: 'lembrete', titulo: 'Feira', etiqueta_id: CASA.id })
  const pedidos = vi.fn(servidor.fetch)
  vi.stubGlobal('fetch', pedidos)
  await abrirItem('Feira')
  expect(escolhida('casa')).toBe('true')
  tocar('casa')
  expect(escolhida('casa')).toBe('false')
  tocar('Salvar')
  await waitFor(() => expect(servidor.itens[0].etiqueta_id).toBeNull())
  const mandado = pedidos.mock.calls.find(([, opcoes]) => opcoes?.method === 'PATCH')
  expect(JSON.parse(String(mandado?.[1]?.body))).toEqual({ etiqueta_id: null, op_id: expect.any(String) })
})

it('muda a cor e o nome da escolhida, com a folha aberta, sem Desfazer', async () => {
  servidor.etiquetas = [CASA]
  servidor.novo({ tipo: 'compromisso', titulo: 'Viagem', etiqueta_id: CASA.id })
  await abrirItem('Viagem')
  const barra = () => screen.getByText('Viagem').closest('li')?.querySelector<HTMLElement>('[aria-hidden] > span')?.style.backgroundColor
  expect(barra()).toBe(rgb(VERDE.escura))
  tocar('Editar etiqueta')
  nomear('lar')
  tocar('Azul')
  tocar('Salvar etiqueta')
  await waitFor(() => expect(escolhida('lar')).toBe('true'))
  expect(barra()).toBe(rgb(AZUL.escura))
  expect(folha().getByText('Etiqueta salva')).toBeTruthy()
  expect(folha().queryByRole('button', { name: 'Desfazer' })).toBeNull()
})

it('apagar a etiqueta tira a cor do item, e Desfazer devolve as duas', async () => {
  servidor.etiquetas = [CASA]
  servidor.novo({ tipo: 'afazer', titulo: 'Lixo', etiqueta_id: CASA.id })
  await abrirItem('Lixo')
  const borda = () => screen.getByRole<HTMLElement>('checkbox', { name: 'Lixo', hidden: true }).nextElementSibling?.getAttribute('style')
  expect(borda()).toContain(rgb(VERDE.escura))
  tocar('Editar etiqueta')
  tocar('Apagar etiqueta')
  await folha().findByText('Etiqueta apagada')
  expect(chip('casa')).toBeNull()
  expect(borda() ?? '').not.toContain('rgb')
  const focoNasEtiquetas = () => waitFor(() => expect(folha().getByRole('group', { name: 'Etiqueta' }).contains(document.activeElement)).toBe(true))
  await focoNasEtiquetas()
  const botao = folha().getByRole('button', { name: 'Desfazer' })
  botao.focus()
  expect(document.activeElement).toBe(botao)
  tocar('Desfazer')
  await waitFor(() => expect(escolhida('casa')).toBe('true'))
  expect(borda()).toContain(rgb(VERDE.escura))
  await waitFor(() => expect(folha().queryByRole('button', { name: 'Desfazer' })).toBeNull())
  await focoNasEtiquetas()   // o botão sumiu, e o foco não se perde com ele
})

it('a que o outro apagou com a folha aberta não impede de salvar: o item vai sem ela', async () => {
  servidor.etiquetas = [CASA]
  abrir()
  fireEvent.click(await screen.findByRole('button', { name: 'Criar' }))
  fireEvent.change(folha().getByLabelText('Título'), { target: { value: 'Faxina' } })
  tocar('Mais opções')
  tocar('casa')
  servidor.etiquetas = []
  await vi.advanceTimersByTimeAsync(20_000)
  await waitFor(() => expect(chip('casa')).toBeNull())
  tocar('Criar')
  await screen.findByText('Faxina')
  expect(servidor.itens[0].etiqueta_id).toBeNull()
})

it('sem resposta, a folha diz, e tentar de novo não faz outra etiqueta', async () => {
  servidor.novo({ tipo: 'lembrete', titulo: 'Feira' })
  await abrirItem('Feira')
  servidor.trocas.set(POST, () => Response.json({ detail: 'fora do ar' }, { status: 503 }))
  tocar('Nova etiqueta')
  nomear('casa')
  tocar('Criar etiqueta')
  expect((await folha().findByRole('alert')).textContent).toBe('Não foi possível criar a etiqueta: fora do ar')
  servidor.trocas.clear()
  tocar('Criar etiqueta')
  await waitFor(() => expect(escolhida('casa')).toBe('true'))
  expect(new Set(servidor.ops).size).toBe(1)
})

it('apagada sem a resposta chegar, o painel fica, e tentar de novo leva ao Desfazer', async () => {
  servidor.etiquetas = [CASA]
  servidor.novo({ tipo: 'lembrete', titulo: 'Feira', etiqueta_id: CASA.id })
  await abrirItem('Feira')
  tocar('Editar etiqueta')
  servidor.semResposta.add(`DELETE /api/calendario/etiquetas/${CASA.id}`)
  tocar('Apagar etiqueta')
  await folha().findByRole('alert')
  await vi.advanceTimersByTimeAsync(20_000)
  await waitFor(() => expect(chip('casa')).toBeNull())
  tocar('Apagar etiqueta')
  await folha().findByText('Etiqueta apagada')
  tocar('Desfazer')
  await waitFor(() => expect(escolhida('casa')).toBe('true'))
})

it('a releitura que não volta solta a folha depois do prazo', async () => {
  servidor.novo({ tipo: 'lembrete', titulo: 'Feira' })
  await abrirItem('Feira')
  tocar('Nova etiqueta')
  nomear('casa')
  servidor.trocas.set('GET /api/calendario/etiquetas', () => new Promise<Response>(() => {}))
  tocar('Criar etiqueta')
  await vi.advanceTimersByTimeAsync(ESPERA + 1000)
  expect((await folha().findByRole('alert')).textContent).toContain('Não foi possível criar a etiqueta')
  expect(folha().getByRole<HTMLButtonElement>('button', { name: 'Criar etiqueta' }).disabled).toBe(false)
})

it('mudar só a cor não desfaz o nome que o outro mudou com o painel aberto', async () => {
  servidor.etiquetas = [CASA]
  servidor.novo({ tipo: 'lembrete', titulo: 'Feira', etiqueta_id: CASA.id })
  await abrirItem('Feira')
  tocar('Editar etiqueta')
  servidor.etiquetas = [{ ...CASA, nome: 'lar' }]
  tocar('Azul')
  tocar('Salvar etiqueta')
  await folha().findByText('Etiqueta salva')
  expect(servidor.etiquetas).toEqual([{ ...CASA, nome: 'lar', cor: AZUL.cor }])
})

it('a criada fica escolhida, sem Desfazer, e o foco fica nela', async () => {
  servidor.etiquetas = [CASA]
  servidor.novo({ tipo: 'lembrete', titulo: 'Feira', etiqueta_id: CASA.id })
  await abrirItem('Feira')
  tocar('Nova etiqueta')
  nomear('lar')
  tocar('Criar etiqueta')
  await waitFor(() => expect(escolhida('lar')).toBe('true'))
  await waitFor(() => expect(document.activeElement).toBe(chip('lar')))
  expect(folha().getByText('Etiqueta criada')).toBeTruthy()
  expect(folha().queryByRole('button', { name: 'Desfazer' })).toBeNull()
})

it('no Mês, a marca tem o tom escuro da etiqueta, e a de um item sem etiqueta é neutra', async () => {
  servidor.etiquetas = [CASA]
  servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', etiqueta_id: CASA.id })
  servidor.novo({ tipo: 'afazer', titulo: 'Lixo' })
  abrir('mes')
  await screen.findByText('Dentista')
  const marcas = screen.getByRole('button', { name: /^seg, 21 de dezembro/ }).querySelectorAll<HTMLElement>('[data-tipo]')
  expect([...marcas].map(m => m.style.color)).toEqual([rgb(VERDE.escura), ''])
})

it('em Sem data, o afazer tem a cor da etiqueta, a marca do dia também, e a folha as oferece', async () => {
  servidor.etiquetas = [CASA]
  servidor.novo({ tipo: 'afazer', titulo: 'Pintar', de: null, ate: null, etiqueta_id: CASA.id })
  servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', etiqueta_id: CASA.id })
  render(<SemData aberta eu={RUI.id} de={null} conta={null} filtro={null} aoLerPessoas={() => {}} verDia={() => {}} />)
  fireEvent.click(await screen.findByText('Pintar'))
  expect(folha().getByText('Etiqueta').closest('dl')?.textContent).toContain('Etiquetacasa')   // a de ver diz o nome dela
  tocar('Editar')
  expect(escolhida('casa')).toBe('true')
  expect(screen.getByRole<HTMLElement>('checkbox', { name: 'Pintar', hidden: true }).nextElementSibling?.getAttribute('style')).toContain(rgb(VERDE.escura))
  expect(document.querySelector<HTMLElement>('[data-tipo=compromisso]')?.style.color).toBe(rgb(VERDE.escura))
})

/** O contraste entre duas cores (WCAG 2). */
function contraste(a: string, b: string) {
  const [x, y] = [a, b].map(cor => {
    const [r, g, azul] = [1, 3, 5].map(k => parseInt(cor.slice(k, k + 2), 16) / 255).map(v => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * azul + 0.05
  }).sort((p, q) => q - p)
  return x / y
}

it('cada tom escuro aparece no creme e no cartão, com pelo menos 3:1', () => {
  const fundos = ['#f8f0de', '#fffbf2']   // --color-fundo e --color-cartao em src/index.css
  for (const { escura, nome } of CORES) for (const fundo of fundos) expect(contraste(escura, fundo), `${nome} em ${fundo}`).toBeGreaterThanOrEqual(3)
})
