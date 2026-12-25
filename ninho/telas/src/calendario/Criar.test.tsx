// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ESPERA, type NovoItem } from './api'
import { Criar } from './Criar'
import { completarOJsdom } from './servidorFalso'

const HOJE = '2026-12-21'
const aleatorio = globalThis.crypto
const PESSOAS = [{ id: 'p-rui', nome: 'rui' }, { id: 'p-lia', nome: 'lia' }]
const abrir = (dono = 'p-rui') =>
  render(<Criar dia={HOJE} inicio="09:00" dono={dono} eu="p-rui" pessoas={PESSOAS} etiquetas={[]} relerEtiquetas={async () => {}} aoCriar={aoCriar} aoFechar={aoFechar} />)
let enviados: NovoItem[]
let resposta: (opcoes?: RequestInit) => Response | Promise<Response>
const aoCriar = vi.fn()
const aoFechar = vi.fn()

beforeEach(() => {
  completarOJsdom()
  enviados = []
  resposta = () => Response.json({ id: 'feito' }, { status: 201 })
  aoCriar.mockReset()
  aoFechar.mockReset()
  // Como numa página aberta por http: sem randomUUID.
  vi.stubGlobal('crypto', { getRandomValues: (bytes: Uint8Array<ArrayBuffer>) => aleatorio.getRandomValues(bytes) })
  vi.stubGlobal('fetch', vi.fn(async (_: string, opcoes?: RequestInit) => {
    enviados.push(JSON.parse(String(opcoes?.body)) as NovoItem)
    return resposta(opcoes)
  }))
  abrir()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const campo = (nome: string) => screen.getByLabelText<HTMLInputElement>(nome)
const escrever = (nome: string, value: string) => fireEvent.change(campo(nome), { target: { value } })
const tocar = (nome: string) => fireEvent.click(screen.getByRole('button', { name: nome }))
const diaInteiro = () => fireEvent.click(screen.getByRole('switch', { name: 'Dia inteiro' }))
async function criar() {
  const antes = enviados.length
  tocar('Criar')
  await waitFor(() => expect(enviados).toHaveLength(antes + 1))
  return enviados[antes]
}

describe('Criar', () => {
  it('abre num compromisso de uma hora, com o foco no título, e só cria com um título', async () => {
    expect(document.activeElement).toBe(campo('Título'))
    const botao = screen.getByRole<HTMLButtonElement>('button', { name: 'Criar' })
    expect(botao.disabled).toBe(true)
    escrever('Título', '   ')
    expect(botao.disabled).toBe(true)
    escrever('Título', ' Dentista ')
    const enviado = await criar()
    expect(enviado).toEqual({ id: expect.stringMatching(/^[0-9a-f]{32}$/), tipo: 'compromisso', titulo: 'Dentista', de: HOJE, ate: HOJE, inicio: '09:00', fim: '10:00', dono: 'p-rui', etiqueta_id: null, escondido: false })
    await waitFor(() => expect(aoCriar).toHaveBeenCalledExactlyOnceWith({ id: 'feito' }))
  })

  it('o foco não rola a tela, e a folha já está no lugar quando o teclado abre', () => {
    cleanup()
    const focar = vi.spyOn(HTMLElement.prototype, 'focus')
    const animados: Element[] = []
    vi.stubGlobal('matchMedia', () => ({ matches: false }))
    HTMLElement.prototype.animate = function () { animados.push(this); return { finished: Promise.resolve() } as unknown as Animation }
    try {
      abrir()
    } finally {
      Reflect.deleteProperty(HTMLElement.prototype, 'animate')
    }
    expect(focar.mock.contexts).toEqual([campo('Título')])
    expect(focar).toHaveBeenCalledWith({ preventScroll: true })
    expect(animados).toEqual([screen.getByRole('button', { name: 'Fechar' })])   // só o véu
  })

  it.each([['00:30'], ['00:00'], ['20:00']])('das 20:00 às %s termina no dia seguinte, e a tela diz', async fim => {
    escrever('Título', 'Jantar')
    escrever('Começa', '20:00')
    escrever('Termina', '21:00')
    expect(screen.getByRole('status').textContent).toBe('')
    escrever('Termina', fim)
    expect(screen.getByRole('status').textContent).toBe('Termina no dia seguinte, ter 22.')
    expect(await criar()).toMatchObject({ de: HOJE, ate: '2026-12-22', inicio: '20:00', fim })
  })

  it('mudar só o início leva o fim junto e guarda a duração, também passando da meia-noite', async () => {
    const horas = () => [campo('Começa').value, campo('Termina').value, screen.getByRole('status').textContent]
    escrever('Título', 'Dentista')
    escrever('Começa', '14:00')
    expect(horas()).toEqual(['14:00', '15:00', ''])
    escrever('Termina', '15:30')
    escrever('Começa', '23:00')
    expect(horas()).toEqual(['23:00', '00:30', 'Termina no dia seguinte, ter 22.'])
    escrever('Começa', '20:00')
    expect(horas()).toEqual(['20:00', '21:30', ''])
    expect(await criar()).toMatchObject({ de: HOJE, ate: HOJE, inicio: '20:00', fim: '21:30' })
  })

  it('um compromisso de um dia inteiro de horas segue assim quando o início muda', () => {
    escrever('Termina', '09:00')
    escrever('Começa', '14:00')
    expect([campo('Termina').value, screen.getByRole('status').textContent]).toEqual(['14:00', 'Termina no dia seguinte, ter 22.'])
  })

  it('dia inteiro troca as horas por De e Até', async () => {
    escrever('Título', 'Viagem')
    escrever('Termina', '08:00')   // horas que ele não usa não mudam os dias
    diaInteiro()
    expect(screen.queryByLabelText('Começa')).toBeNull()
    escrever('Até', '2026-12-23')
    const enviado = await criar()
    expect(enviado).toMatchObject({ de: HOJE, ate: '2026-12-23', inicio: null, fim: null })
  })

  it('o Até nunca fica antes do De, e anda com ele', () => {
    diaInteiro()
    escrever('Até', '2026-12-23')
    escrever('De', '2026-12-30')
    expect(campo('Até').value).toBe('2027-01-01')
    escrever('Até', '2026-12-01')
    expect(campo('Até').value).toBe('2026-12-30')
  })

  it.each([['Afazer', 'afazer'], ['Lembrete', 'lembrete']])('%s tem dias e não tem horas', async (rotulo, tipo) => {
    escrever('Título', 'Lixo')
    tocar(rotulo)
    expect(screen.queryByRole('switch', { name: 'Dia inteiro' })).toBeNull()
    escrever('De', '2026-12-22')
    escrever('Até', '2026-12-22')
    const enviado = await criar()
    expect(enviado).toMatchObject({ tipo, de: '2026-12-22', ate: '2026-12-22', inicio: null, fim: null })
  })

  it('Mais opções diz de quem é, e só esconde o que é só de quem cria', async () => {
    escrever('Título', 'Presente')
    expect(screen.queryByRole('switch', { name: 'Esconder de lia' })).toBeNull()
    tocar('Mais opções')
    fireEvent.click(screen.getByRole('switch', { name: 'Esconder de lia' }))
    tocar('Nós dois')
    expect(screen.queryByRole('switch', { name: 'Esconder de lia' })).toBeNull()
    expect(await criar()).toMatchObject({ dono: null, escondido: false })
  })

  it('escondido vai escondido, também depois de passar por outro dono', async () => {
    escrever('Título', 'Presente')
    tocar('Mais opções')
    fireEvent.click(screen.getByRole('switch', { name: 'Esconder de lia' }))
    tocar('lia')
    tocar('Meu')
    expect(await criar()).toMatchObject({ dono: 'p-rui', escondido: true })
  })

  it('com o filtro no outro, o item já nasce dele, e a folha o mostra', async () => {
    cleanup()
    abrir('p-lia')
    expect(screen.getByRole('button', { name: 'lia' }).getAttribute('aria-pressed')).toBe('true')
    escrever('Título', 'Médico')
    expect(await criar()).toMatchObject({ dono: 'p-lia' })
  })

  it('sem resposta, diz e deixa tentar: o mesmo item vai com o mesmo id, e um mudado com outro', async () => {
    resposta = () => Response.json({ detail: 'fora do ar' }, { status: 503 })
    escrever('Título', 'Dentista')
    const primeiro = await criar()
    expect((await screen.findByRole('alert')).textContent).toBe('Não foi possível criar: fora do ar')
    expect((await criar()).id).toBe(primeiro.id)
    await screen.findByRole('alert')
    escrever('Título', 'Dentista da lia')
    expect((await criar()).id).not.toBe(primeiro.id)
    expect(aoCriar).not.toHaveBeenCalled()
  })

  it('tocar na escolha que já está feita, ou ir e voltar, não faz outro item', async () => {
    resposta = () => Response.json({ detail: 'fora do ar' }, { status: 503 })
    escrever('Título', 'Dentista')
    const primeiro = await criar()
    await screen.findByRole('alert')
    tocar('Compromisso')
    expect((await criar()).id).toBe(primeiro.id)
    await screen.findByRole('alert')
    diaInteiro()
    diaInteiro()
    expect((await criar()).id).toBe(primeiro.id)
  })

  it('dois toques em Criar fazem um pedido só', async () => {
    let responder = (_: Response) => {}
    resposta = () => new Promise(r => { responder = r })
    escrever('Título', 'Dentista')
    const botao = screen.getByRole('button', { name: 'Criar' })
    fireEvent.click(botao)
    fireEvent.click(botao)
    fireEvent.submit(botao.closest('form')!)
    responder(Response.json({ id: 'feito' }, { status: 201 }))
    await waitFor(() => expect(aoCriar).toHaveBeenCalled())
    expect(enviados).toHaveLength(1)
  })

  it('enquanto envia, a folha não fecha nem muda; sem resposta a tempo, diz, e a nova tentativa leva o mesmo id', async () => {
    const prazo = new AbortController()
    const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
    resposta = opcoes => new Promise((_, recusar) => {
      opcoes?.signal?.addEventListener('abort', () => recusar(new DOMException('signal timed out', 'TimeoutError')))
    })
    escrever('Título', 'Dentista')
    const primeiro = await criar()
    expect(limite).toHaveBeenCalledExactlyOnceWith(ESPERA)
    expect(screen.getByRole('button', { name: 'Criando…' })).toBeTruthy()
    tocar('Fechar')
    escrever('Título', 'Outra coisa')
    await Promise.resolve()
    expect(aoFechar).not.toHaveBeenCalled()
    prazo.abort()
    expect((await screen.findByRole('alert')).textContent).toBe('Não foi possível criar: o servidor não respondeu a tempo')
    expect(campo('Título').value).toBe('Dentista')
    expect(await criar()).toEqual(primeiro)
    limite.mockRestore()
  })
})
