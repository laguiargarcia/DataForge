import { afterEach, describe, expect, it, vi } from 'vitest'
import { PAUSA } from './aplicar'
import { registrar, TENTATIVAS } from './conectar'

// Mandar o id ao servidor: o 425 (o banco ainda não listou as contas no Pluggy) espera e manda de novo.

const ITEM = 'aaaaaaaa-0000-4000-8000-000000000001'   // inventado
const json = (status: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } })
const cedo = () => json(425, { detail: 'o banco ainda está carregando' })

afterEach(() => vi.unstubAllGlobals())

describe('registrar', () => {
  it('espera e manda de novo enquanto o servidor responde 425, e devolve o que ele guardou', async () => {
    const respostas = [cedo(), cedo(), json(200, { numero: 3, trocou: true, coleta: 'depois' })]
    const f = vi.fn(async () => respostas.shift()!)
    vi.stubGlobal('fetch', f)
    const pausas: number[] = []
    expect(await registrar(ITEM, async ms => { pausas.push(ms) })).toEqual({ numero: 3, trocou: true, coleta: 'depois' })
    expect([f.mock.calls.length, pausas]).toEqual([3, [PAUSA, PAUSA]])
  })

  it('desiste depois de TENTATIVAS, com a mensagem do servidor', async () => {
    const f = vi.fn(async () => cedo())
    vi.stubGlobal('fetch', f)
    await expect(registrar(ITEM, async () => undefined)).rejects.toThrow('o banco ainda está carregando')
    expect(f).toHaveBeenCalledTimes(TENTATIVAS)
  })

  it('outra recusa não é tentada de novo', async () => {
    const f = vi.fn(async () => json(404, { detail: 'o Pluggy não tem um item seu com esse id' }))
    vi.stubGlobal('fetch', f)
    await expect(registrar(ITEM, async () => undefined)).rejects.toThrow('o Pluggy não tem um item seu')
    expect(f).toHaveBeenCalledOnce()
  })
})
