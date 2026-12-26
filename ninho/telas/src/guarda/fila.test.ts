// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { IDBFactory } from 'fake-indexeddb'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Eu } from '../eu'

let fila: typeof import('./fila')

// Uma página recém-aberta: os módulos começam do zero, e o que está no IndexedDB do aparelho fica.
async function abrirPagina() {
  vi.resetModules()
  fila = await import('./fila')
}

const ANA: Eu = { id: 'a1', nome: 'Ana', modulos: ['lista'], admin: false }
const BIA: Eu = { id: 'b2', nome: 'Bia', modulos: ['lista'], admin: false }

type Pedido = { metodo: string; url: string; corpo: unknown }

/** O servidor de mentira. `rede` falso: nenhum pedido chega. `sessao`: quem o cookie diz que entrou. `responder`
 * decide a resposta de cada mudança; sem ele, todas são aceitas. Guarda as mudanças que chegaram, na ordem. */
const servidor = {
  rede: true,
  sessao: ANA as Eu | null,
  mudancas: [] as Pedido[],
  perguntasDeQuemEntrou: 0,
  responder: (_: Pedido): Response | Promise<Response> => new Response(null, { status: 204 }),
}

const recusa = (status: number, detail?: string) => new Response(JSON.stringify(detail ? { detail } : {}), { status })

beforeEach(async () => {
  Object.assign(servidor, { rede: true, sessao: ANA, mudancas: [], perguntasDeQuemEntrou: 0, responder: () => new Response(null, { status: 204 }) })
  vi.stubGlobal('indexedDB', new IDBFactory())   // cada teste num aparelho vazio
  vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes: RequestInit) => {
    if (!servidor.rede) throw new TypeError('Failed to fetch')
    if (url === '/api/eu') {
      servidor.perguntasDeQuemEntrou += 1
      return servidor.sessao ? new Response(JSON.stringify(servidor.sessao)) : recusa(401)
    }
    const pedido = { metodo: opcoes.method!, url, corpo: typeof opcoes.body === 'string' ? JSON.parse(opcoes.body) : undefined }
    servidor.mudancas.push(pedido)
    return servidor.responder(pedido)
  }))
  await abrirPagina()
})

afterEach(() => vi.unstubAllGlobals())

const marcar = (texto: string) => ({ metodo: 'PATCH', rota: `api/lista/itens/${texto}`, corpo: { comprado: true }, descricao: `Marcar ${texto} como comprado` })
const urls = () => servidor.mudancas.map(m => m.url)
const descricoes = async (quem: Eu) => (await fila.pendentes(quem.id)).map(m => m.descricao)

describe('novoId', () => {
  it('é um UUID em 32 dígitos hexadecimais, um a cada vez', () => {
    const [a, b] = [fila.novoId(), fila.novoId()]
    expect(a).toMatch(/^[0-9a-f]{32}$/)
    expect(b).not.toBe(a)
  })
})

describe('a fila', () => {
  it('a mudança feita sem rede fica guardada, com quem a fez, quando e um op_id, também depois de reabrir a página', async () => {
    servidor.rede = false
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-25T12:00:00Z'))
    await fila.enfileirar(ANA.id, marcar('leite'))
    vi.useRealTimers()
    await abrirPagina()
    const [guardada, ...resto] = await fila.pendentes(ANA.id)
    expect(resto).toEqual([])
    expect(guardada).toEqual({ ...marcar('leite'), op_id: expect.stringMatching(/^[0-9a-f]{32}$/), pessoa: ANA.id, feitaEm: '2026-12-25T12:00:00.000Z' })
    expect(await fila.pendentes(BIA.id)).toEqual([])
  })

  it('o op_id de uma criação é o id que o item leva no corpo', async () => {
    servidor.rede = false
    await fila.enfileirar(ANA.id, { metodo: 'POST', rota: 'api/lista/itens', corpo: { id: 'feito-no-celular', texto: 'pão' }, descricao: 'Acrescentar pão' })
    await fila.enfileirar(ANA.id, { metodo: 'PATCH', rota: 'api/lista/itens/x', corpo: { id: 'outro', texto: 'pão' }, descricao: 'Mudar pão' })
    const [criacao, mudanca] = await fila.pendentes(ANA.id)
    expect(criacao.op_id).toBe('feito-no-celular')
    expect(mudanca.op_id).toMatch(/^[0-9a-f]{32}$/)
  })

  it('volta a rede e elas saem na ordem em que foram feitas, uma de cada vez', async () => {
    servidor.rede = false
    for (const texto of ['leite', 'pão', 'café']) await fila.enfileirar(ANA.id, marcar(texto))
    servidor.rede = true
    let emVoo = 0
    let maisDeUma = false
    servidor.responder = async () => {
      emVoo += 1
      maisDeUma ||= emVoo > 1
      await new Promise(pronto => setTimeout(pronto, 5))
      emVoo -= 1
      return new Response(null, { status: 204 })
    }
    await Promise.all([fila.enviar(ANA), fila.enviar(ANA)])   // dois pedidos de envio ao mesmo tempo
    expect(urls()).toEqual(['/api/lista/itens/leite', '/api/lista/itens/pão', '/api/lista/itens/café'])
    expect(maisDeUma).toBe(false)
    expect(await fila.pendentes(ANA.id)).toEqual([])
  })

  it('a mudança posta na fila enquanto um envio corre sai no mesmo envio, depois das que já estavam', async () => {
    await fila.enfileirar(ANA.id, marcar('leite'))
    let solta = () => {}
    servidor.responder = () => new Promise(pronto => { solta = () => pronto(new Response(null, { status: 204 })) })
    const envio = fila.enviar(ANA)
    await vi.waitFor(() => expect(servidor.mudancas).toHaveLength(1))
    await fila.enfileirar(ANA.id, marcar('pão'))
    servidor.responder = () => new Response(null, { status: 204 })
    solta()
    await envio
    expect(urls()).toEqual(['/api/lista/itens/leite', '/api/lista/itens/pão'])
  })

  it('o pedido de envio que chega com um em curso não se perde: faz mais uma passada depois dele', async () => {
    await fila.enfileirar(ANA.id, marcar('leite'))
    // A primeira passada pergunta quem entrou e ouve que é a Bia; antes de a resposta chegar, a Ana entra e pede outro envio.
    let responderBia = () => {}
    vi.mocked(fetch).mockImplementationOnce(() => new Promise<Response>(pronto => { responderBia = () => pronto(new Response(JSON.stringify(BIA))) }))
    const primeiro = fila.enviar(ANA)
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
    const segundo = fila.enviar(ANA)
    responderBia()
    await Promise.all([primeiro, segundo])
    expect(urls()).toEqual(['/api/lista/itens/leite'])
  })

  it('a que perdeu a resposta sai de novo com o mesmo op_id', async () => {
    await fila.enfileirar(ANA.id, marcar('leite'))
    servidor.responder = () => Promise.reject(new TypeError('Failed to fetch'))   // chegou ao servidor, e a resposta se perdeu
    await fila.enviar(ANA)
    expect(await descricoes(ANA)).toEqual(['Marcar leite como comprado'])
    servidor.responder = () => new Response(null, { status: 204 })
    await fila.enviar(ANA)
    const [primeira, segunda] = servidor.mudancas.map(m => (m.corpo as { op_id: string }).op_id)
    expect(primeira).toMatch(/^[0-9a-f]{32}$/)
    expect(segunda).toBe(primeira)
    expect(await fila.pendentes(ANA.id)).toEqual([])
  })

  it('cada mudança sai com prazo, e a que não tem resposta nele fica na fila', async () => {
    const prazo = new AbortController()
    const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
    await fila.enfileirar(ANA.id, marcar('leite'))
    servidor.responder = () => new Promise((_, recusar) => prazo.signal.addEventListener('abort', () => recusar(prazo.signal.reason)))
    const envio = fila.enviar(ANA)
    await vi.waitFor(() => expect(servidor.mudancas).toHaveLength(1))
    expect(limite).toHaveBeenCalledWith(15_000)
    prazo.abort()
    await envio
    expect(await descricoes(ANA)).toEqual(['Marcar leite como comprado'])
    limite.mockRestore()
  })

  it('a pergunta de quem está na sessão também sai com prazo: um servidor mudo não prende a fila', async () => {
    const prazo = new AbortController()
    const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
    await fila.enfileirar(ANA.id, marcar('leite'))
    // O /api/eu só acaba quando o prazo dele acaba: sem prazo, este teste não terminaria.
    vi.mocked(fetch).mockImplementationOnce((_, opcoes) => new Promise<Response>((_, recusar) => {
      opcoes?.signal?.addEventListener('abort', () => recusar(opcoes.signal!.reason))
    }))
    const envio = fila.enviar(ANA)
    await vi.waitFor(() => expect(limite).toHaveBeenCalled())
    prazo.abort()
    await envio
    expect(servidor.mudancas).toEqual([])
    limite.mockRestore()
    await fila.enviar(ANA)   // o envio seguinte não ficou esperando pelo primeiro
    expect(urls()).toEqual(['/api/lista/itens/leite'])
  })

  it('a sessão que troca de pessoa no meio de um envio para a fila: o resto não sai como a outra', async () => {
    for (const texto of ['leite', 'pão', 'café']) await fila.enfileirar(ANA.id, marcar(texto))
    servidor.responder = () => {
      servidor.sessao = BIA   // outra aba trocou de pessoa enquanto a primeira mudança ia
      return new Response(null, { status: 204 })
    }
    await fila.enviar(ANA)
    expect(urls()).toEqual(['/api/lista/itens/leite'])
    expect(await descricoes(ANA)).toEqual(['Marcar pão como comprado', 'Marcar café como comprado'])
  })

  it('duas abas que mandam a mesma mudança e ouvem a mesma recusa deixam uma recusada só, sem falhar', async () => {
    await fila.enfileirar(ANA.id, marcar('leite'))
    const umaAba = fila
    await abrirPagina()
    servidor.responder = async () => {
      await new Promise(pronto => setTimeout(pronto, 5))   // as duas leem a fila antes de qualquer uma tirar a entrada
      return recusa(409, 'não pode')
    }
    await Promise.all([umaAba.enviar(ANA), fila.enviar(ANA)])
    expect(servidor.mudancas).toHaveLength(2)
    expect(await fila.pendentes(ANA.id)).toEqual([])
    expect((await fila.recusadas(ANA.id)).map(r => r.descricao)).toEqual(['Marcar leite como comprado'])
  })

  it('a primeira mudança posta na fila pede ao navegador para manter o que o aparelho guarda', async () => {
    const persist = vi.fn(async () => true)
    vi.stubGlobal('navigator', { storage: { persist } })
    await fila.enfileirar(ANA.id, marcar('leite'))
    await fila.enfileirar(ANA.id, marcar('pão'))
    expect(persist).toHaveBeenCalledTimes(1)
  })

  it.each([401, 500, 502])('num %i a entrada fica e o envio para nela', async status => {
    for (const texto of ['leite', 'pão']) await fila.enfileirar(ANA.id, marcar(texto))
    servidor.responder = () => recusa(status)
    await fila.enviar(ANA)
    expect(urls()).toEqual(['/api/lista/itens/leite'])
    expect(await descricoes(ANA)).toEqual(['Marcar leite como comprado', 'Marcar pão como comprado'])
    expect(await fila.recusadas(ANA.id)).toEqual([])
  })

  it('com outra pessoa na sessão a fila espera, também quando só o cookie trocou e a tela ainda mostra a primeira', async () => {
    await fila.enfileirar(ANA.id, marcar('leite'))
    servidor.sessao = BIA   // outra aba trocou de pessoa: a tela desta ainda é a da Ana
    await fila.enviar(ANA)
    expect(servidor.mudancas).toEqual([])
    expect(await descricoes(ANA)).toEqual(['Marcar leite como comprado'])
    // A Bia entra nesta tela: a fila dela está vazia, e a da Ana não sai.
    await fila.enviar(BIA)
    expect(servidor.mudancas).toEqual([])
    servidor.sessao = ANA
    await fila.enviar(ANA)
    expect(urls()).toEqual(['/api/lista/itens/leite'])
  })

  it('sem sessão, ou sem resposta de quem entrou, nada sai', async () => {
    await fila.enfileirar(ANA.id, marcar('leite'))
    servidor.sessao = null
    await fila.enviar(ANA)
    servidor.rede = false
    await fila.enviar(ANA)
    expect(servidor.mudancas).toEqual([])
    expect(await descricoes(ANA)).toEqual(['Marcar leite como comprado'])
  })

  it('com a fila vazia não pergunta nada ao servidor', async () => {
    await fila.enviar(ANA)
    expect(servidor.perguntasDeQuemEntrou).toBe(0)
  })

  it('o DELETE leva o op_id na query, sem corpo, e os outros no corpo', async () => {
    servidor.rede = false
    await fila.enfileirar(ANA.id, { metodo: 'DELETE', rota: 'api/lista/itens/leite', descricao: 'Apagar leite' })
    await fila.enfileirar(ANA.id, { metodo: 'DELETE', rota: 'api/calendario/itens/x/feito?ocorrencia=2026-12-25', descricao: 'Desmarcar' })
    await fila.enfileirar(ANA.id, { metodo: 'POST', rota: 'api/lista/itens', corpo: { id: 'novo', texto: 'pão' }, descricao: 'Acrescentar pão' })
    await fila.enfileirar(ANA.id, marcar('café'))
    await fila.enfileirar(ANA.id, { metodo: 'PUT', rota: 'api/lista/listas/l1/fixada', descricao: 'Fixar a lista' })
    const ids = (await fila.pendentes(ANA.id)).map(m => m.op_id)
    servidor.rede = true
    await fila.enviar(ANA)
    expect(servidor.mudancas).toEqual([
      { metodo: 'DELETE', url: `/api/lista/itens/leite?op_id=${ids[0]}`, corpo: undefined },
      { metodo: 'DELETE', url: `/api/calendario/itens/x/feito?ocorrencia=2026-12-25&op_id=${ids[1]}`, corpo: undefined },
      { metodo: 'POST', url: '/api/lista/itens', corpo: { id: 'novo', texto: 'pão', op_id: 'novo' } },
      { metodo: 'PATCH', url: '/api/lista/itens/café', corpo: { comprado: true, op_id: ids[3] } },
      { metodo: 'PUT', url: '/api/lista/listas/l1/fixada', corpo: { op_id: ids[4] } },
    ])
  })

  it.each([403, 404, 409, 422])('um %i leva a entrada para as recusadas, com o status e a mensagem, e o envio segue', async status => {
    for (const texto of ['leite', 'pão']) await fila.enfileirar(ANA.id, marcar(texto))
    const [recusada] = await fila.pendentes(ANA.id)
    servidor.responder = pedido => (pedido.url.endsWith('leite') ? recusa(status, 'o item não existe mais') : new Response(null, { status: 204 }))
    await fila.enviar(ANA)
    expect(urls()).toEqual(['/api/lista/itens/leite', '/api/lista/itens/pão'])
    expect(await fila.pendentes(ANA.id)).toEqual([])
    expect(await fila.recusadas(ANA.id)).toEqual([{ ...recusada, status, mensagem: 'o item não existe mais' }])
  })

  it('um DELETE respondido 404 conta como feito', async () => {
    await fila.enfileirar(ANA.id, { metodo: 'DELETE', rota: 'api/lista/itens/leite', descricao: 'Apagar leite' })
    servidor.responder = () => recusa(404, 'não existe')
    await fila.enviar(ANA)
    expect(await fila.pendentes(ANA.id)).toEqual([])
    expect(await fila.recusadas(ANA.id)).toEqual([])
  })

  it('as recusadas ficam na ordem em que foram recusadas, reabrem com a página, e dispensar tira uma', async () => {
    for (const texto of ['leite', 'pão']) await fila.enfileirar(ANA.id, marcar(texto))
    servidor.responder = () => recusa(409, 'não pode')
    await fila.enviar(ANA)
    await abrirPagina()
    const [leite, pao] = await fila.recusadas(ANA.id)
    expect([leite.descricao, pao.descricao]).toEqual(['Marcar leite como comprado', 'Marcar pão como comprado'])
    await fila.dispensar(ANA.id, leite.op_id)
    await fila.dispensar(ANA.id, 'não está lá')
    expect(await fila.recusadas(ANA.id)).toEqual([pao])
  })

  it('avisa quem ouve quando uma mudança entra, sai ou é dispensada, e para de avisar quando pedem', async () => {
    const ouvinte = vi.fn()
    const parar = fila.aoMudarAFila(ouvinte)
    servidor.responder = () => recusa(409, 'não pode')
    await fila.enfileirar(ANA.id, marcar('leite'))
    expect(ouvinte).toHaveBeenCalledTimes(1)
    await fila.enviar(ANA)
    expect(ouvinte).toHaveBeenCalledTimes(2)
    const [recusada] = await fila.recusadas(ANA.id)
    await fila.dispensar(ANA.id, recusada.op_id)
    expect(ouvinte).toHaveBeenCalledTimes(3)
    parar()
    await fila.enfileirar(ANA.id, marcar('pão'))
    expect(ouvinte).toHaveBeenCalledTimes(3)
  })
})

describe('ligarEnvio', () => {
  const vazia = () => vi.waitFor(async () => expect(await fila.pendentes(ANA.id)).toEqual([]))

  it('envia ao abrir', async () => {
    servidor.rede = false
    await fila.enfileirar(ANA.id, marcar('leite'))
    servidor.rede = true
    const desligar = fila.ligarEnvio(ANA)
    await vazia()
    expect(urls()).toEqual(['/api/lista/itens/leite'])
    desligar()
  })

  it('envia depois de cada mudança posta na fila', async () => {
    const desligar = fila.ligarEnvio(ANA)
    await fila.enfileirar(ANA.id, marcar('leite'))
    await vazia()
    expect(urls()).toEqual(['/api/lista/itens/leite'])
    desligar()
  })

  it.each([
    ['a rede volta', () => globalThis.dispatchEvent(new Event('online'))],
    ['o app volta à frente', () => document.dispatchEvent(new Event('visibilitychange'))],
  ])('envia quando %s', async (_, acontecer) => {
    servidor.rede = false
    const desligar = fila.ligarEnvio(ANA)
    await fila.enfileirar(ANA.id, marcar('leite'))
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled())
    servidor.rede = true
    acontecer()
    await vazia()
    desligar()
  })

  it('desligado, nada mais sai', async () => {
    servidor.rede = false
    const desligar = fila.ligarEnvio(ANA)
    await fila.enfileirar(ANA.id, marcar('leite'))
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled())
    desligar()
    servidor.rede = true
    vi.mocked(fetch).mockClear()
    globalThis.dispatchEvent(new Event('online'))
    document.dispatchEvent(new Event('visibilitychange'))
    await fila.enfileirar(ANA.id, marcar('pão'))
    await new Promise(pronto => setTimeout(pronto, 20))
    expect(fetch).not.toHaveBeenCalled()
  })
})
