import { afterEach, describe, expect, it, vi } from 'vitest'
import { comDono, lerPainel, marcarDono, semDono, type Conta } from './api'

const resposta = (status: number, corpo?: unknown) =>
  new Response(corpo === undefined ? null : JSON.stringify(corpo), { status })

function falso(...respostas: Response[]) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => respostas.shift()!)
  vi.stubGlobal('fetch', f)
  return f
}

const conta = (account_uuid: string, pessoa_id: string | null = null): Conta =>
  ({ account_uuid, nome: `Conta ${account_uuid}`, instituicao: 'Banco Falso', tipo: 'BANK', pessoa_id })

afterEach(() => vi.unstubAllGlobals())

describe('api do painel', () => {
  it('lê as contas e as pessoas da casa', async () => {
    const f = falso(resposta(200, { contas: [conta('c1')], pendente: true }), resposta(200, { pessoas: [{ id: 'p1', nome: 'ana' }] }))
    expect(await lerPainel()).toEqual({ contas: [conta('c1')], pendente: true, pessoas: [{ id: 'p1', nome: 'ana' }] })
    expect(f.mock.calls.map(([url, opcoes]) => [url, opcoes!.method])).toEqual([
      ['api/admin/contas', 'GET'], ['api/pessoas', 'GET']])
  })

  it('marca o dono com a conta no corpo, nunca no caminho', async () => {
    const f = falso(resposta(200, { account_uuid: 'c/1', pessoa_id: 'p1' }))
    await marcarDono('c/1', 'p1')
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('api/admin/contas')
    expect(opcoes).toMatchObject({ method: 'PUT', body: JSON.stringify({ account_uuid: 'c/1', pessoa_id: 'p1' }) })
  })

  it('tira o dono com pessoa_id null', async () => {
    const f = falso(resposta(200, { account_uuid: 'c1', pessoa_id: null }))
    await marcarDono('c1', null)
    expect(f.mock.calls[0][1]).toMatchObject({ body: JSON.stringify({ account_uuid: 'c1', pessoa_id: null }) })
  })

  it('uma recusa do servidor vira erro com a mensagem dele', async () => {
    falso(resposta(404, { detail: 'essa pessoa não existe' }))
    await expect(marcarDono('c1', 'p9')).rejects.toThrow('essa pessoa não existe')
  })
})

describe('contas', () => {
  it('semDono fica com as contas sem dono, na ordem em que vieram', () => {
    expect(semDono([conta('c1'), conta('c2', 'p1'), conta('c3')]).map(c => c.account_uuid)).toEqual(['c1', 'c3'])
    expect(semDono([])).toEqual([])
  })

  it('comDono troca o dono só da conta dada', () => {
    const contas = [conta('c1'), conta('c2', 'p1')]
    expect(comDono(contas, 'c1', 'p2')).toEqual([conta('c1', 'p2'), conta('c2', 'p1')])
    expect(comDono(contas, 'c2', null)).toEqual([conta('c1'), conta('c2')])
    expect(contas).toEqual([conta('c1'), conta('c2', 'p1')])
  })
})
