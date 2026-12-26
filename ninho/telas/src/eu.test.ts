// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { entrar, lerEuOuNinguem, permitidos, sair, telaAberta, trocarNome } from './eu'
import { aoFicarSemSessao, SemResposta } from './pedido'

const CASCA = [{ id: 'financas' }, { id: 'lista' }]
const ANA = { id: 'p1', nome: 'ana', modulos: ['lista'], admin: false }

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  localStorage.clear()
})

/** Um servidor de mentira: guarda os pedidos, na ordem, e responde a cada um o que `responder` disser. */
function servidor(responder: (pedido: string) => Response | Promise<Response>) {
  const pedidos: string[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => {
    const pedido = `${opcoes?.method} ${url}`
    pedidos.push(pedido)
    return responder(pedido)
  }))
  return pedidos
}
const semRede = () => Promise.reject(new TypeError('Failed to fetch'))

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
    expect(fetchFalso).toHaveBeenCalledWith('/api/eu', expect.objectContaining({ method: 'GET' }))
  })
  it('sai com prazo, e o servidor que não responde nele é SemResposta', async () => {
    const prazo = new AbortController()
    const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
    vi.stubGlobal('fetch', vi.fn((_: string, opcoes: RequestInit) => new Promise((_, recusar) => {
      opcoes.signal?.addEventListener('abort', () => recusar(opcoes.signal!.reason))
    })))
    const leitura = lerEuOuNinguem()
    prazo.abort()
    await expect(leitura).rejects.toBeInstanceOf(SemResposta)
    expect(limite).toHaveBeenCalledExactlyOnceWith(4000)
  })
  it('sem rede é SemResposta', async () => {
    servidor(semRede)
    await expect(lerEuOuNinguem()).rejects.toBeInstanceOf(SemResposta)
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
  it('pede POST api/sair, e respondido não deixa nada pendente', async () => {
    const pedidos = servidor(pedido => (pedido === 'POST /api/sair' ? new Response(null, { status: 204 }) : new Response('{}', { status: 401 })))
    await sair()
    expect(await lerEuOuNinguem()).toBeNull()
    expect(pedidos).toEqual(['POST /api/sair', 'GET /api/eu'])
  })

  it('sem rede a saída fica pendente e vai antes da próxima pergunta de quem entrou: quem saiu não entra de novo', async () => {
    servidor(semRede)
    await expect(sair()).rejects.toBeInstanceOf(SemResposta)
    // A rede volta. O cookie de quem saiu segue valendo até a saída chegar ao servidor.
    let sessao = true
    const pedidos = servidor(pedido => {
      if (pedido === 'POST /api/sair') {
        sessao = false
        return new Response(null, { status: 204 })
      }
      return sessao ? new Response(JSON.stringify(ANA)) : new Response('{}', { status: 401 })
    })
    expect(await lerEuOuNinguem()).toBeNull()
    expect(pedidos).toEqual(['POST /api/sair', 'GET /api/eu'])
    // Entregue, a saída não vai de novo.
    expect(await lerEuOuNinguem()).toBeNull()
    expect(pedidos).toEqual(['POST /api/sair', 'GET /api/eu', 'GET /api/eu'])
  })

  it('enquanto a saída pendente não chega, a pergunta de quem entrou nem sai: fica sem resposta', async () => {
    servidor(semRede)
    await sair().catch(() => undefined)
    const pedidos = servidor(pedido => (pedido === 'POST /api/sair' ? new Response('', { status: 502 }) : new Response(JSON.stringify(ANA))))
    await expect(lerEuOuNinguem()).rejects.toMatchObject({ status: 502 })
    expect(pedidos).toEqual(['POST /api/sair'])
  })

  it('quem entra depois de sair sem rede não é derrubado pela saída pendente', async () => {
    servidor(semRede)
    await sair().catch(() => undefined)
    const pedidos = servidor(pedido => (pedido === 'POST /api/entrar' ? new Response(null, { status: 204 }) : new Response(JSON.stringify(ANA))))
    expect(await entrar('ana')).toBe(true)
    expect(await lerEuOuNinguem()).toEqual(ANA)
    expect(pedidos).toEqual(['POST /api/entrar', 'GET /api/eu'])
  })

  it('num navegador que recusa o localStorage, sair ainda pede a saída ao servidor', async () => {
    const recusa = () => { throw new DOMException('recusado', 'SecurityError') }
    vi.stubGlobal('localStorage', { getItem: recusa, setItem: recusa, removeItem: recusa })
    const pedidos = servidor(() => new Response(null, { status: 204 }))
    await sair()
    expect(pedidos).toEqual(['POST /api/sair'])
  })
})
