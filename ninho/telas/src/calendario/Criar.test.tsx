// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { NovoItem } from './api'
import { Criar } from './Criar'
import { completarOJsdom } from './servidorFalso'

const HOJE = '2026-12-21'
const aleatorio = globalThis.crypto
let enviados: NovoItem[]
let resposta: () => Response
const aoCriar = vi.fn()

beforeEach(() => {
  completarOJsdom()
  enviados = []
  resposta = () => Response.json({ id: 'feito' }, { status: 201 })
  aoCriar.mockReset()
  // Como numa página aberta por http: sem randomUUID.
  vi.stubGlobal('crypto', { getRandomValues: (bytes: Uint8Array<ArrayBuffer>) => aleatorio.getRandomValues(bytes) })
  vi.stubGlobal('fetch', vi.fn(async (_: string, opcoes?: RequestInit) => {
    enviados.push(JSON.parse(String(opcoes?.body)) as NovoItem)
    return resposta()
  }))
  render(<Criar dia={HOJE} inicio="09:00" hoje={HOJE} aoCriar={aoCriar} aoFechar={() => undefined} />)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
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
    expect(enviado).toEqual({ id: expect.stringMatching(/^[0-9a-f]{32}$/), tipo: 'compromisso', titulo: 'Dentista', de: HOJE, ate: HOJE, inicio: '09:00', fim: '10:00' })
    await waitFor(() => expect(aoCriar).toHaveBeenCalledExactlyOnceWith({ id: 'feito' }))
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

  it('dia inteiro troca as horas por De e Até', async () => {
    escrever('Título', 'Viagem')
    escrever('Termina', '08:00')   // horas que ele não usa não mudam os dias
    diaInteiro()
    expect(screen.queryByLabelText('Começa')).toBeNull()
    escrever('Até', '2026-12-23')
    const enviado = await criar()
    expect(enviado).toMatchObject({ de: HOJE, ate: '2026-12-23' })
    expect(enviado).not.toHaveProperty('inicio')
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
    expect(screen.queryByRole('switch')).toBeNull()
    tocar('Amanhã')
    const enviado = await criar()
    expect(enviado).toMatchObject({ tipo, de: '2026-12-22', ate: '2026-12-22' })
    expect(enviado).not.toHaveProperty('fim')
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
})
