import { afterEach, describe, expect, it, vi } from 'vitest'
import { criar, lerCarimbo, lerDias, type Item } from './api'

const resposta = (status: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status })

function falso(r: Response) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => r)
  vi.stubGlobal('fetch', f)
  return f
}

const item: Item = {
  id: 'i1', tipo: 'compromisso', titulo: 'dentista', de: '2026-03-10', ate: '2026-03-10', inicio: '09:00', fim: '10:00',
  dono: null, escondido: false,
}

afterEach(() => vi.unstubAllGlobals())

// O começo do endereço (relativo ou não à página) é do pedido.ts: aqui só o da rota.
describe('api do calendário', () => {
  it('lê os dias do intervalo, com o hoje da casa', async () => {
    const corpo = { hoje: '2026-03-10', dias: [{ dia: '2026-03-10', itens: [{ ...item, ocorrencia: '2026-03-10' }] }] }
    const f = falso(resposta(200, corpo))
    expect(await lerDias('2026-03-10', '2026-03-10')).toEqual(corpo)
    expect(f.mock.calls[0][0]).toMatch(/(^|\/)api\/calendario\/dias\?de=2026-03-10&ate=2026-03-10$/)
    expect(f.mock.calls[0][1]).toEqual({ method: 'GET' })
  })

  it('cria um item só com o que foi dito, em JSON', async () => {
    const f = falso(resposta(201, item))
    const novo = { tipo: 'compromisso', titulo: 'dentista', de: '2026-03-10', inicio: '09:00', fim: '10:00', dono: null } as const
    expect(await criar(novo)).toEqual(item)
    expect(f.mock.calls[0][0]).toMatch(/(^|\/)api\/calendario\/itens$/)
    expect(f.mock.calls[0][1]).toMatchObject({ method: 'POST', body: JSON.stringify(novo) })
  })

  it('lê o carimbo', async () => {
    const f = falso(resposta(200, { carimbo: 'a1' }))
    expect(await lerCarimbo()).toBe('a1')
    expect(f.mock.calls[0][0]).toMatch(/(^|\/)api\/calendario\/carimbo$/)
  })

  it('a recusa traz a mensagem do servidor', async () => {
    falso(resposta(422, { detail: 'só um compromisso tem horas' }))
    await expect(criar({ tipo: 'afazer', titulo: 'x', inicio: '09:00' })).rejects.toThrow('só um compromisso tem horas')
  })
})
