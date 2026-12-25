import { afterEach, describe, expect, it, vi } from 'vitest'
import { apagar, criar, desfazer, lerCarimbo, lerDias, marcar, mudar, type Item, type ItemDoDia } from './api'

const resposta = (status: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status })

function falso(r: Response) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => r)
  vi.stubGlobal('fetch', f)
  return f
}

const item: Item = {
  id: 'i1', tipo: 'compromisso', titulo: 'dentista', de: '2026-03-10', ate: '2026-03-10', inicio: '09:00', fim: '10:00',
  dono: null, etiqueta_id: null, escondido: false,
}

afterEach(() => vi.unstubAllGlobals())

describe('api do calendário', () => {
  it('lê os dias do intervalo, com o hoje da casa', async () => {
    const corpo = { hoje: '2026-03-10', dias: [{ dia: '2026-03-10', itens: [{ ...item, ocorrencia: '2026-03-10', feito: false }] }], atrasados: [] }
    const f = falso(resposta(200, corpo))
    expect(await lerDias('2026-03-10', '2026-03-10')).toEqual(corpo)
    expect(f.mock.calls[0][0]).toBe('/api/calendario/dias?de=2026-03-10&ate=2026-03-10')
    expect(f.mock.calls[0][1]).toEqual({ method: 'GET' })
  })

  it('cria um item só com o que foi dito, em JSON', async () => {
    const f = falso(resposta(201, item))
    const novo = { tipo: 'compromisso', titulo: 'dentista', de: '2026-03-10', inicio: '09:00', fim: '10:00', dono: null } as const
    expect(await criar(novo)).toEqual(item)
    expect(f.mock.calls[0][0]).toBe('/api/calendario/itens')
    expect(f.mock.calls[0][1]).toMatchObject({ method: 'POST', body: JSON.stringify(novo) })
  })

  it('marca, desmarca, muda, apaga e desfaz, cada um com o id da mudança', async () => {
    const f = falso(resposta(200, { op_id: 'o1' }))
    vi.mocked(f).mockImplementation(async () => resposta(200, { op_id: 'o1' }))
    const afazer: ItemDoDia = { ...item, tipo: 'afazer', ocorrencia: '2026-03-09', feito: false }
    await marcar(afazer, true, 'o1')
    await marcar(afazer, false, 'o2')
    await mudar('i1', { de: '2026-03-12' }, 'o3')
    await apagar('i1', 'o4')
    await desfazer(['o3'])
    await marcar({ ...afazer, ocorrencia: null }, true, 'o5')
    await marcar({ ...afazer, ocorrencia: null }, false, 'o6')
    expect(f.mock.calls.map(([url, opcoes]) => [opcoes?.method, url, opcoes?.body])).toEqual([
      ['PUT', '/api/calendario/itens/i1/feito', '{"ocorrencia":"2026-03-09","op_id":"o1"}'],
      ['DELETE', '/api/calendario/itens/i1/feito?ocorrencia=2026-03-09&op_id=o2', undefined],
      ['PATCH', '/api/calendario/itens/i1', '{"de":"2026-03-12","op_id":"o3"}'],
      ['DELETE', '/api/calendario/itens/i1?op_id=o4', undefined],
      ['POST', '/api/calendario/desfazer', '{"op_id":"o3"}'],
      ['PUT', '/api/calendario/itens/i1/feito', '{"ocorrencia":null,"op_id":"o5"}'],
      ['DELETE', '/api/calendario/itens/i1/feito?op_id=o6', undefined],
    ])
  })

  it('desfaz da última à primeira: pula a que não chegou, e para na recusada ou na que ficou sem resposta', async () => {
    const respostas: Record<string, number> = {}
    const pedidas: string[] = []
    vi.stubGlobal('fetch', async (_url: string, opcoes: RequestInit) => {
      const { op_id } = JSON.parse(opcoes.body as string) as { op_id: string }
      pedidas.push(op_id)
      return resposta(respostas[op_id] ?? 200, { op_id, detail: `não deu: ${op_id}` })
    })
    const tentar = async (status: Record<string, number>) => {
      Object.assign(respostas, { o1: 200, o2: 200, o3: 200 }, status)
      pedidas.length = 0
      const falha = await desfazer(['o1', 'o2', 'o3']).then(() => null, (e: Error) => e.message)
      return [pedidas.join(' '), falha]
    }
    expect(await tentar({})).toEqual(['o3 o2 o1', null])
    expect(await tentar({ o2: 404 })).toEqual(['o3 o2 o1', null])
    expect(await tentar({ o2: 409 })).toEqual(['o3 o2', 'não deu: o2'])
    expect(await tentar({ o2: 500 })).toEqual(['o3 o2', 'não deu: o2'])
    expect(await tentar({ o3: 404 })).toEqual(['o3', 'não deu: o3'])   // esta foi respondida: já não há o que desfazer
  })

  it('lê o carimbo', async () => {
    const f = falso(resposta(200, { carimbo: 'a1' }))
    expect(await lerCarimbo()).toBe('a1')
    expect(f.mock.calls[0][0]).toBe('/api/calendario/carimbo')
  })

  it('a recusa traz a mensagem do servidor', async () => {
    falso(resposta(422, { detail: 'só um compromisso tem horas' }))
    await expect(criar({ tipo: 'afazer', titulo: 'x', inicio: '09:00' })).rejects.toThrow('só um compromisso tem horas')
  })
})
