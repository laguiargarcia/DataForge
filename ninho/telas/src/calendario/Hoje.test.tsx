// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { INTERVALO } from '../dados'
import { ModuloDaTela } from '../voltar'
import { ESPERA } from './api'
import { TEMPO_DE_SAIR } from './marcar'
import { completarOJsdom, RUI, ServidorFalso } from './servidorFalso'
import { TelasComData } from './TelasComData'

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

const tela = (de: string | null) => (
  <ModuloDaTela value="hoje"><TelasComData aberta vista="hoje" eu={RUI.id} de={de} conta={null} filtro={null} aoLerPessoas={() => {}} /></ModuloDaTela>
)
const abrir = (de: string | null = null) => render(tela(de))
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
    expect(screen.getByText('Agora, 09:15')).toBeTruthy()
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
    expect(screen.queryByText(/^Agora/)).toBeNull()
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
    expect(screen.getByRole('status').textContent).toContain('Criado para dom 26 de dez de 2027')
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
    expect(screen.getByRole('status').textContent).toBe('Criado para amanhãDesfazer')
    expect(servidor.itens[0]).toMatchObject({ de: '2026-12-22', inicio: '09:00', fim: '10:00' })
  })

  it('criado noutro dia, a tela vai até ele', async () => {
    abrir()
    await screen.findByText('Dia livre')
    tocar('Criar')
    const folha = within(screen.getByRole('dialog', { name: 'Criar' }))
    fireEvent.change(folha.getByLabelText('Título'), { target: { value: 'Consulta' } })
    fireEvent.change(folha.getByLabelText('Dia'), { target: { value: '2026-12-28' } })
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

const circulo = (nome: string) => screen.getByRole('checkbox', { name: nome })
const marcado = (nome: string) => String((circulo(nome) as HTMLInputElement).checked)
const aviso = () => screen.getByRole('status').textContent
const falhas = () => screen.queryAllByRole('alert').map(a => a.textContent)
const foraDaRede = () => Promise.reject(new TypeError('sem rede'))
const PUT = 'PUT /api/calendario/itens/1/feito'
const quantos = (pedido: string) => servidor.pedidos.filter(p => p === pedido).length
/** O tempo de a linha feita encher o círculo e sair. */
const sair = () => act(() => vi.advanceTimersByTimeAsync(TEMPO_DE_SAIR + 50))

describe('o afazer feito e o atrasado', () => {
  beforeEach(() => servidor.novo({ tipo: 'afazer', titulo: 'Lixo' }))

  it('o que passou do último dia fica em hoje, em Atrasados, com a data que tinha; no dia dele, em A fazer', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Pintar', de: '2026-12-17', ate: '2026-12-20' })
    servidor.novo({ tipo: 'compromisso', titulo: 'Consulta', de: '2026-12-20', ate: '2026-12-20' })
    servidor.novo({ tipo: 'lembrete', titulo: 'Feira', de: '2026-12-20', ate: '2026-12-20' })
    abrir()
    await screen.findByText('Pintar')
    expect(screen.getAllByRole('list').map(l => l.getAttribute('aria-label'))).toEqual(['Atrasados', 'A fazer'])
    expect(linhas('Atrasados')).toEqual(['Pintarera para ontemRRemarcar'])
    expect(linhas('A fazer')).toEqual(['LixoR'])
    tocar('Dia anterior')
    expect(linhas('A fazer')).toEqual(['Pintarúltimo diaR'])
    expect(screen.queryByRole('button', { name: /^Remarcar/ })).toBeNull()
    expect(screen.getAllByRole('checkbox')).toHaveLength(1)   // o compromisso e o lembrete não têm círculo
  })

  it('à meia-noite, com a tela aberta, o de hoje passa a atrasado', async () => {
    abrir()
    await screen.findByText('Lixo')
    servidor.hoje = '2026-12-22'
    vi.setSystemTime(new Date(2026, 11, 22, 0, 0, 5))
    await act(() => vi.advanceTimersByTimeAsync(20_000))
    await waitFor(() => expect(linhas('Atrasados')).toEqual(['Lixoera para ontemRRemarcar']))
  })

  it('o toque enche o círculo antes da resposta; depois a linha vai para os Feitos, recolhidos, e Desfazer a devolve', async () => {
    abrir()
    await screen.findByText('Lixo')
    fireEvent.click(circulo('Lixo'))
    expect(marcado('Lixo')).toBe('true')
    expect(linhas('A fazer')).toEqual(['LixoR'])
    await sair()
    await waitFor(() => expect(aviso()).toBe('FeitoDesfazer'))
    expect(screen.queryByRole('list', { name: 'A fazer' })).toBeNull()
    expect(screen.getByText('Feitos (1)').closest('details')?.open).toBe(false)
    tocar('Desfazer')
    await waitFor(() => expect(linhas('A fazer')).toEqual(['LixoR']))
    expect(marcado('Lixo')).toBe('false')
    expect(screen.queryByText(/^Feitos/)).toBeNull()
  })

  it('o feito se desmarca no mesmo círculo', async () => {
    servidor.marcado('1')
    abrir()
    await screen.findByText('Feitos (1)')
    fireEvent.click(circulo('Lixo'))
    await waitFor(() => expect(aviso()).toBe('De volta ao que faltaDesfazer'))
    expect(linhas('A fazer')).toEqual(['LixoR'])
    tocar('Desfazer')
    expect(await screen.findByText('Feitos (1)')).toBeTruthy()
  })

  it('dois toques no círculo marcam uma vez', async () => {
    abrir()
    await screen.findByText('Lixo')
    fireEvent.click(circulo('Lixo'))
    fireEvent.click(circulo('Lixo'))
    await sair()
    expect(await screen.findByText('Feitos (1)')).toBeTruthy()
    expect(servidor.pedidos.filter(p => p.endsWith('/feito'))).toEqual([PUT])
  })

  it('sem rede a linha volta ao que era e a tela diz, sem estragar outra marca que foi guardada', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Pão' })
    abrir()
    await screen.findByText('Lixo')
    servidor.trocas.set(PUT, foraDaRede)
    servidor.trocas.set('GET /api/calendario/dias', foraDaRede)
    fireEvent.click(circulo('Lixo'))
    fireEvent.click(circulo('Pão'))
    expect([marcado('Lixo'), marcado('Pão')]).toEqual(['true', 'true'])
    await sair()
    await waitFor(() => expect(linhas('A fazer')).toEqual(['LixoR']))
    expect(marcado('Lixo')).toBe('false')
    expect(marcado('Pão')).toBe('true')
    expect(screen.getByText('Feitos (1)')).toBeTruthy()
  })

  it('a falha diz qual não se marcou, e o círculo aceita outro toque', async () => {
    abrir()
    await screen.findByText('Lixo')
    servidor.trocas.set(PUT, foraDaRede)
    fireEvent.click(circulo('Lixo'))
    await waitFor(() => expect(falhas()).toEqual(['Não foi possível marcar “Lixo”: sem rede']))
    servidor.trocas.clear()
    fireEvent.click(circulo('Lixo'))
    expect(falhas()).toEqual([])
    await sair()
    expect(await screen.findByText('Feitos (1)')).toBeTruthy()
  })

  it('um pedido que não volta desiste, e a linha volta ao que era', async () => {
    abrir()
    await screen.findByText('Lixo')
    const prazo = new AbortController()
    const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
    servidor.trocas.set(PUT, () => new Promise((_, recusar) => { prazo.signal.addEventListener('abort', () => recusar(new Error('abortado'))) }))
    fireEvent.click(circulo('Lixo'))
    await sair()
    expect(limite).toHaveBeenCalledExactlyOnceWith(ESPERA)
    expect(marcado('Lixo')).toBe('true')
    prazo.abort()
    await waitFor(() => expect(falhas()).toEqual(['Não foi possível marcar “Lixo”: o servidor não respondeu a tempo']))
    expect(marcado('Lixo')).toBe('false')
    limite.mockRestore()
  })

  it('uma leitura que chega com a marca no caminho não a apaga', async () => {
    abrir()
    await screen.findByText('Lixo')
    let soltar = () => {}
    servidor.trocas.set(PUT, () => new Promise<Response>(foi => { soltar = () => foi(Response.json({ op_id: 'x', mudou: true })) }))
    fireEvent.click(circulo('Lixo'))
    servidor.novo({ tipo: 'lembrete', titulo: 'Do outro celular' })
    await act(() => vi.advanceTimersByTimeAsync(INTERVALO))
    expect(await screen.findByText('Do outro celular')).toBeTruthy()
    expect(marcado('Lixo')).toBe('true')
    servidor.marcado('1')
    await act(async () => soltar())
    await waitFor(() => expect(aviso()).toBe('FeitoDesfazer'))
    expect(marcado('Lixo')).toBe('true')
  })

  it('desfazer recusado diz por quê e não se oferece de novo; sem rede, se oferece, e a mudança é a mesma', async () => {
    abrir()
    await screen.findByText('Lixo')
    fireEvent.click(circulo('Lixo'))
    await sair()
    await waitFor(() => expect(aviso()).toBe('FeitoDesfazer'))
    servidor.trocas.set('POST /api/calendario/desfazer', foraDaRede)
    tocar('Desfazer')
    await waitFor(() => expect(falhas()).toEqual(['Não foi possível desfazer: sem rede']))
    expect(aviso()).toBe('FeitoDesfazer')
    servidor.trocas.set('POST /api/calendario/desfazer', () => Response.json({ detail: 'o item mudou depois disso' }, { status: 409 }))
    tocar('Desfazer')
    await waitFor(() => expect(falhas()).toEqual(['Não foi possível desfazer: o item mudou depois disso']))
    expect(aviso()).toBe('')
    expect(new Set(servidor.ops).size).toBe(1)
    expect(screen.getByText('Feitos (1)')).toBeTruthy()
  })

  it('a falha fica à vista com o Feito de outro toque, até se fechar', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Pão' })
    abrir()
    await screen.findByText('Lixo')
    servidor.trocas.set(PUT, foraDaRede)
    fireEvent.click(circulo('Lixo'))
    fireEvent.click(circulo('Pão'))
    await sair()
    await waitFor(() => expect(aviso()).toBe('FeitoDesfazer'))
    expect(falhas()).toEqual(['Não foi possível marcar “Lixo”: sem rede'])
    await passar(INTERVALO)   // e com as releituras
    expect(falhas()).toHaveLength(1)
    tocar('Fechar')
    expect(falhas()).toEqual([])
  })

  it.each([['desmarcado', 'marcado', 'Já estava feito', 'Feitos'], ['marcado', 'desmarcado', 'Já estava no que falta', 'A fazer']] as const)(
    'o que o outro mudou antes não oferece desfazer (aqui %s, lá %s)', async (aqui, la, diz, lista) => {
      servidor[aqui]('1')
      abrir()
      await waitFor(() => expect(marcado('Lixo')).toBe(String(aqui === 'marcado')))
      servidor[la]('1')
      fireEvent.click(circulo('Lixo'))
      await sair()
      await waitFor(() => expect(aviso()).toBe(diz))
      expect(linhas(lista)).toEqual(['LixoR'])
    })

  it('criado num dia longe, Desfazer relê o dia que está na tela', async () => {
    abrir()
    await screen.findByText('Lixo')
    tocar('Criar')
    const folha = within(screen.getByRole('dialog', { name: 'Criar' }))
    fireEvent.change(folha.getByLabelText('Título'), { target: { value: 'Ceia' } })
    fireEvent.change(folha.getByLabelText('Dia'), { target: { value: '2026-12-31' } })
    fireEvent.click(folha.getByRole('button', { name: 'Criar' }))
    await screen.findByText('Ceia')
    expect(titulo()).toBe('Qui 31')
    tocar('Desfazer')
    await waitFor(() => expect(servidor.itens).toHaveLength(1))
    expect(await screen.findByText('Dia livre')).toBeTruthy()
  })

  it('o criado se desfaz', async () => {
    abrir()
    await screen.findByText('Lixo')
    tocar('Criar')
    const folha = within(screen.getByRole('dialog', { name: 'Criar' }))
    fireEvent.change(folha.getByLabelText('Título'), { target: { value: 'Dentista' } })
    fireEvent.click(folha.getByRole('button', { name: 'Criar' }))
    await screen.findByText('Dentista')
    tocar('Desfazer')
    await waitFor(() => expect(screen.queryByText('Dentista')).toBeNull())
    expect(screen.getByText('Lixo')).toBeTruthy()
  })
})

describe('o foco quando a linha sai', () => {
  const marcar = async (nome: string, comFoco = true) => {
    if (comFoco) circulo(nome).focus()
    fireEvent.click(circulo(nome))
    await sair()
    await waitFor(() => expect(aviso()).toMatch(/^(Feito|De volta)/))
  }
  const comFoco = () => document.activeElement?.getAttribute('aria-label') ?? document.activeElement?.textContent
  beforeEach(async () => {
    for (const titulo of ['Lixo', 'Pão', 'Regar']) servidor.novo({ tipo: 'afazer', titulo })
    abrir()
    await screen.findByText('Lixo')
  })

  it('vai ao círculo que ficou no lugar dela, ao último, e por fim ao título dos Feitos', async () => {
    await marcar('Pão')
    expect(comFoco()).toBe('Regar')
    await marcar('Regar')
    expect(comFoco()).toBe('Lixo')
    await marcar('Lixo')
    expect(comFoco()).toBe('Feitos (3)')
  })

  it('ao desmarcar o único feito, vai ao primeiro círculo do dia', async () => {
    await marcar('Regar', false)
    expect(document.activeElement).toBe(document.body)
    circulo('Regar').focus()
    fireEvent.click(circulo('Regar'))
    await waitFor(() => expect(screen.queryByText(/^Feitos/)).toBeNull())
    expect(comFoco()).toBe('Lixo')
  })

  it('um toque que não deixou o foco na linha não o move, nem a quem foi para outro lugar, nem trocar de dia', async () => {
    circulo('Pão').focus()
    fireEvent.click(circulo('Pão'))
    circulo('Pão').blur()
    await sair()
    expect(document.activeElement).toBe(document.body)
    circulo('Regar').focus()
    const seta = screen.getByRole('button', { name: 'Dia anterior' })
    fireEvent.click(circulo('Regar'))
    seta.focus()
    await sair()
    expect(document.activeElement).toBe(seta)
    circulo('Lixo').focus()
    tocar('Dia seguinte')
    expect(await screen.findByText('Dia livre')).toBeTruthy()
    expect(document.activeElement).toBe(document.body)
  })
})

describe('Remarcar', () => {
  const PATCH = 'PATCH /api/calendario/itens/1'
  const folha = () => within(screen.getByRole('dialog', { name: 'Remarcar' }))
  const botoes = () => folha().getAllByRole('button').map(b => b.textContent).filter(Boolean)
  const escolher = (nome: string) => fireEvent.click(folha().getByRole('button', { name: nome }))
  const abrirFolha = async () => {
    abrir()
    await screen.findByText('Pintar')
    tocar('Remarcar Pintar')
  }
  beforeEach(() => servidor.novo({ tipo: 'afazer', titulo: 'Pintar', de: '2026-12-17', ate: '2026-12-19' }))

  it('leva o atrasado a outro dia, e Desfazer o devolve com a data que tinha', async () => {
    await abrirFolha()
    expect(botoes()).toEqual(['Hoje', 'Amanhã', 'Segunda, 28', 'Sem data'])
    escolher('Amanhã')
    await waitFor(() => expect(aviso()).toBe('Foi para amanhãDesfazer'))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(await screen.findByText('Dia livre')).toBeTruthy()
    expect(servidor.itens[0]).toMatchObject({ de: '2026-12-22', ate: '2026-12-22' })
    tocar('Desfazer')
    await waitFor(() => expect(linhas('Atrasados')).toEqual(['Pintarera para sáb 19RRemarcar']))
  })

  it('Sem data tira o dia, e Desfazer o devolve', async () => {
    await abrirFolha()
    escolher('Sem data')
    await waitFor(() => expect(aviso()).toBe('Ficou sem dataDesfazer'))
    expect(await screen.findByText('Dia livre')).toBeTruthy()
    expect(servidor.itens[0]).toMatchObject({ de: null, ate: null })
    tocar('Desfazer')
    await waitFor(() => expect(linhas('Atrasados')).toEqual(['Pintarera para sáb 19RRemarcar']))
  })

  it('num domingo, a segunda já é amanhã', async () => {
    servidor.hoje = '2026-12-27'
    vi.setSystemTime(new Date(2026, 11, 27, 9, 15))
    await abrirFolha()
    expect(botoes()).toEqual(['Hoje', 'Amanhã', 'Sem data'])
  })

  it('outro dia só vai com o botão, e nunca para um que já passou', async () => {
    await abrirFolha()
    const campo = folha().getByLabelText('Outro dia')
    fireEvent.change(campo, { target: { value: '2026-12-20' } })
    expect(botoes()).toHaveLength(4)
    fireEvent.change(campo, { target: { value: '2026-12-30' } })
    expect(quantos(PATCH)).toBe(0)
    escolher('Remarcar para qua 30')
    await waitFor(() => expect(aviso()).toBe('Foi para qua 30Desfazer'))
    expect(servidor.itens[0].de).toBe('2026-12-30')
  })

  it('dois toques mandam uma vez; a falha fica na folha, e de novo vai a mesma mudança', async () => {
    await abrirFolha()
    servidor.trocas.set(PATCH, foraDaRede)
    escolher('Hoje')
    fireEvent.click(folha().getByRole('button', { name: 'Amanhã' }))
    expect((await folha().findByRole('alert')).textContent).toBe('Não foi possível remarcar: sem rede')
    expect(quantos(PATCH)).toBe(1)
    servidor.trocas.clear()
    escolher('Hoje')
    await waitFor(() => expect(linhas('A fazer')).toEqual(['PintarR']))
    expect(servidor.ops).toHaveLength(2)
    expect(new Set(servidor.ops).size).toBe(1)
  })

  it('Hoje valeu e a resposta se perdeu: depois de Amanhã, Desfazer volta à data que tinha', async () => {
    await abrirFolha()
    servidor.semResposta.add(PATCH)
    escolher('Hoje')
    await folha().findByRole('alert')
    expect(servidor.itens[0].de).toBe(HOJE)
    escolher('Amanhã')
    await waitFor(() => expect(aviso()).toBe('Foi para amanhãDesfazer'))
    tocar('Desfazer')
    await waitFor(() => expect(linhas('Atrasados')).toEqual(['Pintarera para sáb 19RRemarcar']))
    expect(servidor.itens[0]).toMatchObject({ de: '2026-12-17', ate: '2026-12-19' })
  })

  it('o mesmo dia depois de outro é outra mudança', async () => {
    await abrirFolha()
    servidor.trocas.set(PATCH, foraDaRede)
    for (const dia of ['Hoje', 'Amanhã', 'Hoje']) {
      escolher(dia)
      await folha().findByRole('alert')
    }
    expect(new Set(servidor.ops).size).toBe(3)
  })

  it('o aviso diz o dia em que o servidor deixou o item', async () => {
    await abrirFolha()
    servidor.trocas.set(PATCH, () => Response.json({ id: '1', op_id: 'x', de: '2026-12-30', ate: '2026-12-30' }))
    escolher('Amanhã')
    await waitFor(() => expect(aviso()).toBe('Foi para qua 30Desfazer'))
  })

  it('o campo de outro dia vazio diz que é para escolher', async () => {
    await abrirFolha()
    expect(folha().getByText('Escolher')).toBeTruthy()
    fireEvent.change(folha().getByLabelText('Outro dia'), { target: { value: '2026-12-30' } })
    expect(folha().queryByText('Escolher')).toBeNull()
  })
})

describe('o filtro', () => {
  beforeEach(() => {
    servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', inicio: '10:00', fim: '11:00' })
    servidor.novo({ tipo: 'compromisso', titulo: 'Reunião', inicio: '14:00', fim: '15:00', dono: 'p-lia' })
    servidor.novo({ tipo: 'afazer', titulo: 'Lixo', dono: null })
    servidor.novo({ tipo: 'lembrete', titulo: 'Feira', dono: 'p-lia' })
  })
  const listas = () => screen.getAllByRole('list', { hidden: true }).map(l => l.getAttribute('aria-label'))

  it('Meus mostra o de quem entrou e o dos dois', async () => {
    abrir(RUI.id)
    await screen.findByText('Dentista')
    expect(listas()).toEqual(['A fazer', 'Compromissos com hora'])
    expect(screen.queryByText('Reunião')).toBeNull()
    expect(screen.getByRole('heading', { name: 'Horários' })).toBeTruthy()
  })

  it('o do outro põe os horários em cima e recolhe os lembretes', async () => {
    abrir('p-lia')
    await screen.findByText('Reunião')
    expect(screen.getByRole('heading', { name: 'Horários de lia' })).toBeTruthy()
    expect(listas()).toEqual(['Compromissos com hora', 'A fazer', 'Lembretes'])
    expect(screen.getByText('1 lembrete').closest('details')?.open).toBe(false)
    expect(screen.queryByText('Dentista')).toBeNull()
    tocar('Criar')
    expect(screen.getByRole('button', { name: 'lia' }).getAttribute('aria-pressed')).toBe('true')
  })
})

describe('Ver e editar', () => {
  const PATCH = 'PATCH /api/calendario/itens/1'
  const folha = () => within(screen.getByRole('dialog', { name: 'Editar' }))
  const campo = (nome: string) => folha().getByLabelText<HTMLInputElement>(nome)
  const escrever = (nome: string, value: string) => fireEvent.change(campo(nome), { target: { value } })
  const naFolha = (nome: string) => fireEvent.click(folha().getByRole('button', { name: nome }))
  /** O que o pedido levou, fora o op_id. */
  let mandados: object[]
  const ver = () => within(screen.getByRole('dialog', { name: 'Ver' }))
  const verItem = async (nome: string) => {
    abrir()
    fireEvent.click(await screen.findByText(nome))
  }
  const abrirItem = async (nome: string) => {
    await verItem(nome)
    tocar('Editar')
  }
  beforeEach(() => {
    mandados = []
    vi.stubGlobal('fetch', (url: string, opcoes?: RequestInit) => {
      if (opcoes?.method === 'PATCH') {
        const { op_id: _, ...parte } = JSON.parse(String(opcoes.body)) as { op_id: string }
        mandados.push(parte)
      }
      return servidor.fetch(url, opcoes)
    })
  })

  it.each([
    ['compromisso com horas', { tipo: 'compromisso', inicio: '20:00', fim: '00:30', ate: '2026-12-22' }, ['Compromisso', 'seg, 21 de dezembro20:00 – amanhã 00:30', 'Meu']],
    ['compromisso de dias inteiros do outro', { tipo: 'compromisso', ate: '2026-12-23', dono: 'p-lia' }, ['Compromisso', 'seg, 21 de dezembro até qua, 23 de dezembroDia inteiro', 'lia']],
    ['afazer escondido', { tipo: 'afazer', escondido: true }, ['Afazer', 'seg, 21 de dezembro', 'MeuEscondido de lia']],
    ['lembrete dos dois', { tipo: 'lembrete', dono: null }, ['Lembrete', 'seg, 21 de dezembro', 'Nós dois']],
  ] as const)('um toque só mostra: %s', async (_, dados, esperado) => {
    servidor.novo({ titulo: 'Um item', ...dados })
    await verItem('Um item')
    expect(ver().getByRole('heading', { name: 'Um item' })).toBeTruthy()
    expect(ver().getAllByRole('definition').map(d => d.textContent)).toEqual(esperado)
    expect(ver().queryAllByRole('textbox')).toEqual([])
    expect(ver().getAllByRole('button').map(b => b.getAttribute('aria-label') ?? b.textContent)).toEqual(['Fechar', 'Editar'])
  })

  it('o feito diz que está feito, e fechar sem editar não manda nada', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Lixo' })
    servidor.marcado('1')
    await verItem('Lixo')
    expect(ver().getByText('Afazer feito')).toBeTruthy()
    tocar('Fechar')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(mandados).toEqual([])
  })

  it('Editar troca o que a mesma folha mostra, com o foco nela', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Lixo' })
    await verItem('Lixo')
    const aberta = screen.getByRole('dialog')
    tocar('Editar')
    expect(screen.getByRole('dialog', { name: 'Editar' })).toBe(aberta)
    expect(document.activeElement).toBe(aberta)
  })

  it('Editar abre o item preenchido; só vai o que mudou, e Desfazer o devolve', async () => {
    servidor.novo({ tipo: 'compromisso', titulo: 'Dentista', inicio: '10:00', fim: '11:30' })
    await abrirItem('Dentista')
    expect([campo('Título').value, campo('Dia').value, campo('Começa').value, campo('Termina').value]).toEqual(['Dentista', HOJE, '10:00', '11:30'])
    escrever('Título', 'Dentista da lia')
    naFolha('Salvar')
    expect(await screen.findByText('Dentista da lia')).toBeTruthy()
    expect(mandados).toEqual([{ titulo: 'Dentista da lia' }])
    expect(aviso()).toBe('SalvoDesfazer')
    tocar('Desfazer')
    expect(await screen.findByText('Dentista')).toBeTruthy()
  })

  it('um afazer pode ficar sem data', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Lixo' })
    await abrirItem('Lixo')
    fireEvent.click(folha().getByRole('switch', { name: 'Sem data' }))
    expect(folha().queryByLabelText('De')).toBeNull()
    naFolha('Salvar')
    await waitFor(() => expect(aviso()).toBe('Ficou sem dataDesfazer'))
    expect(mandados).toEqual([{ tipo: 'afazer', de: null, ate: null, inicio: null, fim: null }])
  })

  it('sem mudar nada, Salvar só fecha', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Lixo', ate: '2026-12-23' })
    await abrirItem('Lixo')
    naFolha('Salvar')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(mandados).toEqual([])
  })

  it.each([
    ['um jantar que passa da meia-noite', { de: HOJE, ate: '2026-12-22', inicio: '20:00', fim: '00:30' }, 'Termina no dia seguinte, ter 22.', '2026-12-23'],
    ['um de vários dias com horas', { de: HOJE, ate: '2026-12-23', inicio: '08:00', fim: '18:00' }, 'Termina qua 23.', '2026-12-24'],
  ])('%s guarda a duração ao mudar de dia', async (_, quando, diz, ate) => {
    servidor.novo({ tipo: 'compromisso', titulo: 'Longo', ...quando })
    await abrirItem('Longo')
    expect(folha().getByRole('status').textContent).toBe(diz)
    escrever('Dia', '2026-12-22')
    naFolha('Salvar')
    await waitFor(() => expect(aviso()).toBe('Foi para amanhãDesfazer'))
    expect(mandados).toEqual([{ tipo: 'compromisso', de: '2026-12-22', ate, inicio: quando.inicio, fim: quando.fim }])
  })

  it('o escondido mostra o olho riscado, e dar ao outro o mostra a ele', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Presente' })
    await abrirItem('Presente')
    fireEvent.click(folha().getByRole('switch', { name: 'Esconder de lia' }))
    naFolha('Salvar')
    expect(await screen.findByRole('img', { name: 'Escondido' })).toBeTruthy()
    fireEvent.click(screen.getByText('Presente'))
    tocar('Editar')
    naFolha('lia')
    naFolha('Salvar')
    await waitFor(() => expect(screen.queryByRole('img', { name: 'Escondido' })).toBeNull())
    expect(mandados).toEqual([{ dono: RUI.id, escondido: true }, { dono: 'p-lia', escondido: false }])
  })

  it('Apagar o tira, e Desfazer o devolve', async () => {
    servidor.novo({ tipo: 'lembrete', titulo: 'Feira' })
    await abrirItem('Feira')
    naFolha('Apagar')
    expect(await screen.findByText('Dia livre')).toBeTruthy()
    expect(aviso()).toBe('ApagadoDesfazer')
    tocar('Desfazer')
    expect(await screen.findByText('Feira')).toBeTruthy()
  })

  it('a recusa fica na folha', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Lixo' })
    await abrirItem('Lixo')
    servidor.trocas.set(PATCH, () => Response.json({ detail: 'o afazer já foi marcado como feito' }, { status: 409 }))
    escrever('De', '2026-12-22')
    naFolha('Salvar')
    expect((await folha().findByRole('alert')).textContent).toBe('Não foi possível salvar: o afazer já foi marcado como feito')
  })

  it('valeu e a resposta se perdeu: de volta ao título de antes, ele vai de novo, e Desfazer passa pelas duas', async () => {
    servidor.novo({ tipo: 'afazer', titulo: 'Lixo' })
    await abrirItem('Lixo')
    servidor.semResposta.add(PATCH)
    escrever('Título', 'Lixo e vidro')
    naFolha('Salvar')
    await folha().findByRole('alert')
    escrever('Título', 'Lixo')
    naFolha('Salvar')
    await waitFor(() => expect(aviso()).toBe('SalvoDesfazer'))
    expect(mandados).toEqual([{ titulo: 'Lixo e vidro' }, { titulo: 'Lixo' }])
    tocar('Desfazer')
    await waitFor(() => expect(quantos('POST /api/calendario/desfazer')).toBe(2))
  })
})
