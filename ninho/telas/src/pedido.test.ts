import { afterEach, describe, expect, it, vi } from 'vitest'
import { aoFicarSemSessao, ErroPedido, pedir, segmento, SemResposta, semResposta, sessaoMudou } from './pedido'

function falso(resposta: Response) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => resposta)
  vi.stubGlobal('fetch', f)
  return f
}

afterEach(() => vi.unstubAllGlobals())

describe('pedido', () => {
  it('sem corpo, manda só o método ao endereço dado', async () => {
    const f = falso(new Response(JSON.stringify({ a: 1 }), { status: 200 }))
    expect(await pedir('GET', 'api/x')).toEqual({ a: 1 })
    expect(f.mock.calls[0]).toEqual(['/api/x', { method: 'GET' }])
  })

  it('o endereço é da raiz do servidor: numa página de outra pasta (/calendario/) o pedido é o mesmo', async () => {
    const f = falso(new Response('{}', { status: 200 }))
    await pedir('GET', 'api/x?y=1')
    expect(new URL(f.mock.calls[0][0], 'http://ninho/calendario/').href).toBe('http://ninho/api/x?y=1')
  })

  it('com corpo, manda JSON', async () => {
    const f = falso(new Response(JSON.stringify({}), { status: 201 }))
    await pedir('POST', 'api/x', { texto: 'pão' })
    const opcoes = f.mock.calls[0][1]!
    expect(opcoes).toMatchObject({ method: 'POST', body: JSON.stringify({ texto: 'pão' }) })
    expect(new Headers(opcoes.headers).get('content-type')).toBe('application/json')
  })

  it('um Blob vai cru, com o tipo que traz', async () => {
    const f = falso(new Response(JSON.stringify({}), { status: 201 }))
    const pdf = new Blob(['%PDF-falso'], { type: 'application/pdf' })
    await pedir('POST', 'api/x', pdf)
    const opcoes = f.mock.calls[0][1]!
    expect(opcoes.body).toBe(pdf)
    expect(new Headers(opcoes.headers).get('content-type')).toBe('application/pdf')
  })

  it('um 204 não tem corpo', async () => {
    falso(new Response(null, { status: 204 }))
    await expect(pedir('DELETE', 'api/x')).resolves.toBeUndefined()
  })

  it('a recusa traz a mensagem do servidor e o status', async () => {
    falso(new Response(JSON.stringify({ detail: 'não pode' }), { status: 422 }))
    const erro = await pedir('POST', 'api/x', {}).catch((e: ErroPedido) => e) as ErroPedido
    expect(erro).toBeInstanceOf(ErroPedido)
    expect([erro.message, erro.status]).toEqual(['não pode', 422])
  })

  it('sem mensagem do servidor, ou com uma que não é texto, diz o status', async () => {
    falso(new Response('<html>', { status: 502 }))
    await expect(pedir('GET', 'api/x')).rejects.toThrow('Falha no pedido: HTTP 502')
    falso(new Response(JSON.stringify({ detail: [{ msg: 'x' }] }), { status: 422 }))
    await expect(pedir('GET', 'api/x')).rejects.toThrow('Falha no pedido: HTTP 422')
  })

  it('um 401 avisa quem ouve que não há sessão, e ainda recusa o pedido', async () => {
    const aviso = vi.fn()
    const parar = aoFicarSemSessao(aviso)
    falso(new Response(JSON.stringify({ detail: 'sem sessão' }), { status: 401 }))
    await expect(pedir('GET', 'api/x')).rejects.toMatchObject({ message: 'sem sessão', status: 401 })
    expect(aviso).toHaveBeenCalledTimes(1)
    parar()
    falso(new Response('{}', { status: 401 }))
    await expect(pedir('GET', 'api/x')).rejects.toThrow('HTTP 401')
    expect(aviso).toHaveBeenCalledTimes(1)
  })

  it('as outras recusas e as respostas boas não avisam', async () => {
    const aviso = vi.fn()
    const parar = aoFicarSemSessao(aviso)
    for (const status of [403, 404, 422, 503]) {
      falso(new Response('{}', { status }))
      await expect(pedir('GET', 'api/x')).rejects.toBeInstanceOf(ErroPedido)
    }
    falso(new Response('{}', { status: 200 }))
    await pedir('GET', 'api/x')
    expect(aviso).not.toHaveBeenCalled()
    parar()
  })

  it('parar de ouvir não tira quem passou a ouvir depois', async () => {
    const [velho, novo] = [vi.fn(), vi.fn()]
    const pararVelho = aoFicarSemSessao(velho)
    aoFicarSemSessao(novo)
    pararVelho()
    falso(new Response('{}', { status: 401 }))
    await expect(pedir('GET', 'api/x')).rejects.toBeInstanceOf(ErroPedido)
    expect([velho.mock.calls.length, novo.mock.calls.length]).toEqual([0, 1])
  })

  it('o 401 de um pedido feito antes de a sessão mudar não avisa: é da sessão velha', async () => {
    const aviso = vi.fn()
    const parar = aoFicarSemSessao(aviso)
    let responder!: (r: Response) => void
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(r => { responder = r })))
    const velho = pedir('GET', 'api/x')
    sessaoMudou()   // alguém entrou enquanto o pedido estava em voo
    responder(new Response('{}', { status: 401 }))
    await expect(velho).rejects.toMatchObject({ status: 401 })
    expect(aviso).not.toHaveBeenCalled()
    falso(new Response('{}', { status: 401 }))
    await expect(pedir('GET', 'api/x')).rejects.toBeInstanceOf(ErroPedido)   // um pedido da sessão nova avisa
    expect(aviso).toHaveBeenCalledTimes(1)
    parar()
  })

  it('com prazo, um servidor que não responde vira uma recusa que se lê; sem prazo, espera', async () => {
    const prazo = new AbortController()
    const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
    vi.stubGlobal('fetch', vi.fn((_: string, opcoes: RequestInit) => new Promise((_, recusar) => {
      opcoes.signal?.addEventListener('abort', () => recusar(opcoes.signal!.reason))
    })))
    const pedido = pedir('POST', 'api/x', {}, 5000)
    prazo.abort()
    await expect(pedido).rejects.toThrow('o servidor não respondeu a tempo')
    expect(limite).toHaveBeenCalledExactlyOnceWith(5000)
    const f = falso(new Response('{}', { status: 200 }))
    await pedir('POST', 'api/x', {})
    expect(f.mock.calls[0][1]?.signal).toBeUndefined()
    limite.mockRestore()
  })

  it('com prazo, a recusa do servidor e a falta de rede seguem dizendo o que são', async () => {
    falso(new Response(JSON.stringify({ detail: 'não pode' }), { status: 422 }))
    await expect(pedir('POST', 'api/x', {}, 5000)).rejects.toMatchObject({ message: 'não pode', status: 422 })
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))))
    await expect(pedir('POST', 'api/x', {}, 5000)).rejects.toThrow('Failed to fetch')
  })

  it('semResposta: o fetch rejeitado, o prazo estourado e um 5xx', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))))
    expect(semResposta(await pedir('GET', 'api/x').catch((e: unknown) => e))).toBe(true)

    const prazo = new AbortController()
    const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
    vi.stubGlobal('fetch', vi.fn((_: string, opcoes: RequestInit) => new Promise((_, recusar) => {
      opcoes.signal?.addEventListener('abort', () => recusar(opcoes.signal!.reason))
    })))
    const pedido = pedir('GET', 'api/x', undefined, 5000).catch((e: unknown) => e)
    prazo.abort()
    expect(semResposta(await pedido)).toBe(true)
    limite.mockRestore()

    for (const status of [500, 502, 503]) {
      falso(new Response('<html>', { status }))
      expect(semResposta(await pedir('GET', 'api/x').catch((e: unknown) => e))).toBe(true)
    }
  })

  it('semResposta: uma recusa do servidor é resposta', async () => {
    for (const status of [401, 403, 404, 409, 422]) {
      falso(new Response(JSON.stringify({ detail: 'não pode' }), { status }))
      const erro = await pedir('GET', 'api/x').catch((e: unknown) => e)
      expect(erro).toBeInstanceOf(ErroPedido)
      expect(semResposta(erro)).toBe(false)
    }
  })

  it('semResposta: um corpo que não é JSON e um defeito de quem chamou não são falta de rede', async () => {
    falso(new Response('<html>', { status: 200 }))
    const erro = await pedir('GET', 'api/x').catch((e: unknown) => e)
    expect(erro).toBeInstanceOf(SyntaxError)
    expect(semResposta(erro)).toBe(false)
    expect(semResposta(new TypeError('x is undefined'))).toBe(false)
  })

  it('a resposta boa cujo corpo para no meio do caminho é falta de resposta, com ou sem prazo', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: () => Promise.reject(new TypeError('terminated')) })))
    const semPrazo = await pedir('GET', 'api/x').catch((e: unknown) => e)
    expect(semPrazo).toBeInstanceOf(SemResposta)
    expect(semResposta(semPrazo)).toBe(true)
    expect(semResposta(await pedir('GET', 'api/x', undefined, 1000).catch((e: unknown) => e))).toBe(true)
  })

  it('a recusa cujo status chegou dentro do prazo segue sendo a recusa, mesmo sem o corpo dela chegar', async () => {
    const prazo = new AbortController()
    const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
    const corpoQueNaoChega = () => new Promise((_, recusar) => {
      prazo.signal.addEventListener('abort', () => recusar(prazo.signal.reason))
    })
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, status: 422, json: corpoQueNaoChega })))
    const pedido = pedir('POST', 'api/x', {}, 5000).catch((e: unknown) => e)
    await new Promise(depois => setTimeout(depois))   // o status chegou, e o pedido espera o corpo
    prazo.abort()
    const erro = await pedido
    expect(erro).toMatchObject({ status: 422 })
    expect(semResposta(erro)).toBe(false)
    limite.mockRestore()
  })

  it('segmento troca "/" e "."', () => {
    expect(segmento('../x')).toBe('%2E%2E%2Fx')
  })
})
