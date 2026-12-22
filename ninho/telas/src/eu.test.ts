import { afterEach, describe, expect, it, vi } from 'vitest'
import { entrar, lerEuOuNinguem, permitidos, sair, telaAberta, trocarNome } from './eu'
import { aoFicarSemSessao } from './pedido'

const CASCA = [{ id: 'financas' }, { id: 'lista' }]

afterEach(() => vi.unstubAllGlobals())

describe('permitidos', () => {
  it('fica só com os módulos da pessoa, na ordem da casca', () => {
    expect(permitidos(CASCA, { id: 'id-ana', nome: 'ana', modulos: ['lista', 'financas'], admin: false })).toEqual(CASCA)
    expect(permitidos(CASCA, { id: 'id-beto', nome: 'beto', modulos: ['lista'], admin: false })).toEqual([{ id: 'lista' }])
  })
  it('ignora um módulo que a casca não conhece e aceita pessoa sem módulo', () => {
    expect(permitidos(CASCA, { id: 'id-ana', nome: 'ana', modulos: ['inexistente'], admin: false })).toEqual([])
    expect(permitidos(CASCA, { id: 'id-ana', nome: 'ana', modulos: [], admin: false })).toEqual([])
  })
  it('um módulo que junta módulos do servidor aparece para quem tem algum deles', () => {
    const casca = [{ id: 'financas' }, { id: 'listas', de: ['lista', 'desejos'] }]
    expect(permitidos(casca, { id: 'id-ana', nome: 'ana', modulos: ['desejos'], admin: false })).toEqual([casca[1]])
    expect(permitidos(casca, { id: 'id-ana', nome: 'ana', modulos: ['financas'], admin: false })).toEqual([casca[0]])
  })
  it('um módulo só de admin aparece para quem tem a marca, com ou sem módulos', () => {
    const casca = [...CASCA, { id: 'admin', soAdmin: true }]
    expect(permitidos(casca, { id: 'id-ana', nome: 'ana', modulos: ['financas'], admin: true }))
      .toEqual([{ id: 'financas' }, { id: 'admin', soAdmin: true }])
    expect(permitidos(casca, { id: 'id-ana', nome: 'ana', modulos: [], admin: true })).toEqual([{ id: 'admin', soAdmin: true }])
    expect(permitidos(casca, { id: 'id-beto', nome: 'beto', modulos: ['lista', 'admin'], admin: false })).toEqual([{ id: 'lista' }])
  })
})

describe('telaAberta', () => {
  it('abre a pedida quando a pessoa a tem', () => {
    expect(telaAberta(CASCA, 'lista')).toBe('lista')
  })
  it('cai na primeira que a pessoa tem quando a pedida não é dela ou não existe', () => {
    expect(telaAberta([{ id: 'lista' }], 'financas')).toBe('lista')
    expect(telaAberta(CASCA, null)).toBe('financas')
    expect(telaAberta(CASCA, 'outra')).toBe('financas')
  })
  it('sem nenhum módulo não há tela', () => {
    expect(telaAberta([], 'lista')).toBeNull()
  })
})

describe('lerEuOuNinguem', () => {
  it('pede api/eu e devolve quem entrou', async () => {
    const fetchFalso = vi.fn(async () => new Response(JSON.stringify({ id: 'p1', nome: 'ana', modulos: ['lista'], admin: false })))
    vi.stubGlobal('fetch', fetchFalso)
    expect(await lerEuOuNinguem()).toEqual({ id: 'p1', nome: 'ana', modulos: ['lista'], admin: false })
    expect(fetchFalso).toHaveBeenCalledWith('/api/eu', { method: 'GET' })
  })
  it('sem sessão (401) não é erro: é ninguém', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'sem sessão' }), { status: 401 })))
    expect(await lerEuOuNinguem()).toBeNull()
  })
  it('qualquer outra recusa segue sendo erro', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 503 })))
    await expect(lerEuOuNinguem()).rejects.toThrow('HTTP 503')
  })
})

describe('entrar', () => {
  it('manda só o nome em JSON a api/entrar e diz que entrou no 204', async () => {
    const fetchFalso = vi.fn(async (_url: string, _opcoes?: RequestInit) => new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchFalso)
    expect(await entrar('ana')).toBe(true)
    const [url, opcoes] = fetchFalso.mock.calls[0]
    expect([url, opcoes!.method, opcoes!.body]).toEqual(['/api/entrar', 'POST', JSON.stringify({ nome: 'ana' })])
    expect(new Headers(opcoes!.headers).get('content-type')).toBe('application/json')
  })
  it.each([401, 422])('um %i é um nome que ninguém tem, e não avisa que a sessão caiu', async status => {
    const aviso = vi.fn()
    const parar = aoFicarSemSessao(aviso)
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status })))
    expect(await entrar('ana')).toBe(false)
    expect(aviso).not.toHaveBeenCalled()
    parar()
  })
  it('servidor fora do ar é erro, não um nome que ninguém tem', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 503 })))
    await expect(entrar('ana')).rejects.toThrow('HTTP 503')
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('sem rede') }))
    await expect(entrar('ana')).rejects.toThrow('sem rede')
  })
})

describe('trocarNome', () => {
  it('manda o nome novo a api/eu/nome e devolve quem a pessoa passa a ser', async () => {
    const nova = { id: 'p1', nome: 'Ana Clara', modulos: ['lista'], admin: false }
    const fetchFalso = vi.fn(async (_url: string, _opcoes?: RequestInit) => new Response(JSON.stringify(nova)))
    vi.stubGlobal('fetch', fetchFalso)
    expect(await trocarNome('Ana Clara')).toEqual(nova)
    const [url, opcoes] = fetchFalso.mock.calls[0]
    expect([url, opcoes!.method, opcoes!.body]).toEqual(['/api/eu/nome', 'PUT', JSON.stringify({ nome: 'Ana Clara' })])
  })
  it('a recusa do servidor chega com o motivo dele', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'já existe alguém com o nome beto' }), { status: 409 })))
    await expect(trocarNome('beto')).rejects.toThrow('já existe alguém com o nome beto')
  })
})

describe('sair', () => {
  it('pede POST api/sair', async () => {
    const fetchFalso = vi.fn(async () => new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchFalso)
    await sair()
    expect(fetchFalso).toHaveBeenCalledWith('/api/sair', { method: 'POST' })
  })
})
