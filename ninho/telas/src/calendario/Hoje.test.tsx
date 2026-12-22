// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { INTERVALO } from '../dados'
import { ModuloDaTela } from '../voltar'
import { Hoje } from './Hoje'
import { completarOJsdom, ServidorFalso } from './servidorFalso'

const HOJE = '2026-12-21'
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

const abrir = () => render(<ModuloDaTela value="hoje"><Hoje aberta conta={null} /></ModuloDaTela>)
const titulo = () => screen.getByRole('heading', { level: 1 }).textContent
const tocar = (nome: string) => fireEvent.click(screen.getByRole('button', { name: nome }))
const linhas = (rotulo: string) =>
  within(screen.getByRole('list', { name: rotulo })).getAllByRole('listitem').map(l => l.textContent)

/** Anda o relógio aos poucos: dentro de um act, a tela só muda no fim dele. */
async function passar(ms: number) {
  for (let resta = ms; resta > 0; resta -= INTERVALO) await act(() => vi.advanceTimersByTimeAsync(INTERVALO))
}

describe('Hoje', () => {
  it('mostra os lembretes, o que há a fazer e os horários, com o dia inteiro acima das horas', async () => {
    servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', inicio: '10:00', fim: '11:00' })
    servidor.novo({ tipo: 'compromisso', titulo: 'Viagem', de: '2026-12-20', ate: '2026-12-22', dono: null })
    servidor.novo({ tipo: 'afazer', titulo: 'Lixo', ate: '2026-12-23' })
    servidor.novo({ tipo: 'lembrete', titulo: 'Feira na rua' })
    abrir()
    await screen.findByText('Dentista')
    expect(screen.getByText('seg, 21 de dezembro')).toBeTruthy()
    expect(screen.getAllByRole('list').map(l => l.getAttribute('aria-label')))
      .toEqual(['Lembretes', 'A fazer', 'Dia inteiro', 'Compromissos com hora'])
    expect(linhas('A fazer')).toEqual(['Lixoaté qua 23R'])
    expect(linhas('Dia inteiro')).toEqual(['Viagemdia inteiro · até amanhãRL'])
    expect(linhas('Compromissos com hora')).toEqual(['Dentista10:00 – 11:00R'])
    expect(screen.getByRole('img', { name: 'Nós dois' })).toBeTruthy()
    expect(screen.getByRole('img', { name: 'Agora, 09:15' })).toBeTruthy()
  })

  it('um dia sem nada é um dia livre', async () => {
    abrir()
    expect(await screen.findByText('Dia livre')).toBeTruthy()
  })

  it('as setas e o dedo para o lado trocam o dia, e Hoje volta', async () => {
    servidor.novo({ tipo: 'compromisso', titulo: 'Jantar', ate: '2026-12-22', inicio: '20:00', fim: '00:30' })
    abrir()
    expect(await screen.findByText('20:00 – amanhã 00:30')).toBeTruthy()
    tocar('Dia seguinte')
    expect(titulo()).toBe('Amanhã')
    expect(screen.getByText('hoje 20:00 – 00:30')).toBeTruthy()
    expect(screen.queryByRole('img', { name: /Agora/ })).toBeNull()
    fireEvent.touchStart(screen.getByRole('main'), { touches: [{ clientX: 300, clientY: 100 }] })
    fireEvent.touchEnd(screen.getByRole('main'), { changedTouches: [{ clientX: 200, clientY: 105 }] })
    expect(titulo()).toBe('Qua 23')
    tocar('Hoje')
    expect(titulo()).toBe('Hoje')
    tocar('Dia anterior')
    expect(titulo()).toBe('Ontem')
  })

  it('um dia longe é lido do servidor', async () => {
    servidor.novo({ tipo: 'lembrete', titulo: 'Longe', de: '2026-12-31', ate: '2026-12-31' })
    abrir()
    await screen.findByText('Dia livre')
    for (let i = 0; i < 10; i++) tocar('Dia seguinte')
    expect(await screen.findByText('Longe')).toBeTruthy()
    expect(titulo()).toBe('Qui 31')
  })

  it('que dia é hoje quem diz é o servidor, também com o relógio do aparelho muito errado', async () => {
    vi.setSystemTime(new Date(2026, 5, 1, 9, 15))
    servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', inicio: '09:00', fim: '10:00' })
    abrir()
    expect(await screen.findByText('Dentista')).toBeTruthy()
    expect(titulo()).toBe('Hoje')
    expect(screen.getByText('seg, 21 de dezembro')).toBeTruthy()
  })

  it('à meia-noite a tela passa ao dia novo', async () => {
    abrir()
    await screen.findByText('seg, 21 de dezembro')
    servidor.hoje = '2026-12-22'
    vi.setSystemTime(new Date(2026, 11, 22, 0, 0, 5))
    await act(() => vi.advanceTimersByTimeAsync(20_000))
    expect(await screen.findByText('ter, 22 de dezembro')).toBeTruthy()
    expect(titulo()).toBe('Hoje')
  })

  it('com o servidor atrás do aparelho, a virada do dia espera por ele e relê sem parar de mostrar o dia', async () => {
    abrir()
    await screen.findByText('seg, 21 de dezembro')
    vi.setSystemTime(new Date(2026, 11, 22, 0, 0, 5))   // o servidor está mais de um minuto atrás
    await passar(60_000)
    expect(screen.getByText('seg, 21 de dezembro')).toBeTruthy()
    servidor.hoje = '2026-12-22'
    await passar(30_000)
    expect(await screen.findByText('ter, 22 de dezembro')).toBeTruthy()
    expect(titulo()).toBe('Hoje')
  })

  it('com o relógio do aparelho sempre errado, relê devagar', async () => {
    vi.setSystemTime(new Date(2026, 5, 1, 9, 15))
    abrir()
    await screen.findByText('seg, 21 de dezembro')
    const leituras = () => servidor.pedidos.filter(p => p === 'GET /api/pessoas').length
    await passar(INTERVALO)   // a primeira volta do carimbo, que relê sempre
    const antes = leituras()
    await passar(5 * 60_000)
    expect(leituras() - antes).toBeGreaterThan(0)
    expect(leituras() - antes).toBeLessThanOrEqual(10)
  })

  it('o que acaba às 00:00 não está no dia que começa', async () => {
    servidor.novo({ tipo: 'compromisso', titulo: 'Festa', ate: '2026-12-22', inicio: '20:00', fim: '00:00' })
    abrir()
    expect(await screen.findByText('Festa')).toBeTruthy()
    tocar('Dia seguinte')
    expect(screen.getByText('Dia livre')).toBeTruthy()
  })

  it('noutro ano, o título, a data e o aviso dizem o ano', async () => {
    abrir()
    await screen.findByText('Dia livre')
    tocar('Criar')
    const folha = within(screen.getByRole('dialog', { name: 'Criar' }))
    fireEvent.change(folha.getByLabelText('Título'), { target: { value: 'Consulta' } })
    fireEvent.change(folha.getByLabelText('Dia'), { target: { value: '2027-12-26' } })
    fireEvent.click(folha.getByRole('button', { name: 'Criar' }))
    expect(await screen.findByText('Consulta')).toBeTruthy()
    expect(titulo()).toBe('Dom 26, 2027')
    expect(screen.getByText('dom, 26 de dezembro de 2027')).toBeTruthy()
    expect(screen.getByRole('status').textContent).toBe('Criado para dom 26 de dez de 2027')
  })

  it('o que o outro cria aparece sem recarregar, quando o carimbo muda', async () => {
    abrir()
    await screen.findByText('Dia livre')
    await act(() => vi.advanceTimersByTimeAsync(INTERVALO))
    servidor.novo({ tipo: 'lembrete', titulo: 'Do outro celular' })
    await act(() => vi.advanceTimersByTimeAsync(INTERVALO))
    expect(await screen.findByText('Do outro celular')).toBeTruthy()
  })

  it('o "+" cria no dia à vista, e o item aparece com um aviso', async () => {
    abrir()
    await screen.findByText('Dia livre')
    tocar('Dia seguinte')
    tocar('Criar')
    const folha = within(screen.getByRole('dialog', { name: 'Criar' }))
    fireEvent.change(folha.getByLabelText('Título'), { target: { value: 'Dentista' } })
    fireEvent.click(folha.getByRole('button', { name: 'Criar' }))
    expect(await screen.findByText('Dentista')).toBeTruthy()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('status').textContent).toBe('Criado para amanhã')
    expect(servidor.itens[0]).toMatchObject({ de: '2026-12-22', inicio: '09:00', fim: '10:00' })
  })

  it('criado noutro dia, a tela vai até ele', async () => {
    abrir()
    await screen.findByText('Dia livre')
    tocar('Criar')
    const folha = within(screen.getByRole('dialog', { name: 'Criar' }))
    fireEvent.change(folha.getByLabelText('Título'), { target: { value: 'Consulta' } })
    fireEvent.click(folha.getByRole('button', { name: 'Em 7 dias' }))
    fireEvent.click(folha.getByRole('button', { name: 'Criar' }))
    expect(await screen.findByText('Consulta')).toBeTruthy()
    expect(titulo()).toBe('Seg 28')
  })

  it('uma hora vazia cria a partir dela', async () => {
    servidor.novo({ tipo: 'compromisso', titulo: 'Tarde', inicio: '21:00', fim: '22:00' })
    abrir()
    await screen.findByText('Tarde')
    tocar('Criar às 23:00')
    expect(screen.getByLabelText<HTMLInputElement>('Começa').value).toBe('23:00')
    expect(screen.getByLabelText<HTMLInputElement>('Termina').value).toBe('00:00')
    expect(screen.getByText('Termina no dia seguinte, ter 22.')).toBeTruthy()
  })

  it('um compromisso com horas que toma o dia inteiro fica acima da faixa', async () => {
    servidor.novo({ tipo: 'compromisso', titulo: 'Viagem', de: '2026-12-20', ate: '2026-12-22', inicio: '08:00', fim: '18:00' })
    abrir()
    await screen.findByText('Viagem')
    expect(linhas('Dia inteiro')).toEqual(['Viagemontem 08:00 – amanhã 18:00R'])
    expect(screen.queryByRole('list', { name: 'Compromissos com hora' })).toBeNull()
  })

  it('sem o servidor diz, e tenta de novo; num dia fora da mão também', async () => {
    const fora = () => Response.json({ detail: 'fora do ar' }, { status: 503 })
    servidor.trocas.set('GET /api/calendario/dias', fora)
    abrir()
    expect(await screen.findByText('Não foi possível carregar o calendário: fora do ar')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Criar' })).toBeNull()
    servidor.trocas.clear()
    tocar('Tentar de novo')
    await screen.findByText('Dia livre')
    servidor.trocas.set('GET /api/calendario/dias', fora)
    for (let i = 0; i < 9; i++) tocar('Dia seguinte')
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('Não foi possível reler o calendário: fora do ar'))
    servidor.trocas.clear()
    tocar('Tentar de novo')
    expect(await screen.findByText('Dia livre')).toBeTruthy()
    expect(titulo()).toBe('Qua 30')
  })
})
