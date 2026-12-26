// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { INTERVALO, useDados } from './dados'
import type { Eu } from './eu'
import { guardaDe } from './guarda/copia'
import { ligarEnvio, pendentes, recusadas } from './guarda/fila'
import { PRAZO, type Copia } from './guarda/leitura'
import { SemResposta } from './pedido'

// A releitura pelo carimbo (df-7xeyb): pergunta a cada INTERVALO e lê só quando ele muda.
describe('useDados com carimbo', () => {
  let visivel: DocumentVisibilityState
  beforeEach(() => {
    vi.useFakeTimers()
    visivel = 'visible'
    vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visivel)
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  const montar = (carimbos: string[]) => {
    let lidas = 0
    const ler = vi.fn(() => Promise.resolve(++lidas))
    const carimbo = vi.fn(() => Promise.resolve(carimbos.shift() ?? 'fim'))
    const tela = renderHook(() => useDados(true, ler, 'a lista', carimbo))
    return { ler, carimbo, tela }
  }
  const passar = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

  it('a primeira volta relê; depois só relê quando o carimbo muda', async () => {
    const { ler, carimbo, tela } = montar(['a', 'a', 'b'])
    await passar(0)
    expect(ler).toHaveBeenCalledTimes(1)
    await passar(INTERVALO)
    expect(ler).toHaveBeenCalledTimes(2)
    await passar(INTERVALO)
    expect(ler).toHaveBeenCalledTimes(2)
    await passar(INTERVALO)
    expect(ler).toHaveBeenCalledTimes(3)
    expect(carimbo).toHaveBeenCalledTimes(3)
    expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: 3 })
  })

  it('com a página escondida não pergunta', async () => {
    const { carimbo } = montar(['a'])
    await passar(0)
    visivel = 'hidden'
    await passar(3 * INTERVALO)
    expect(carimbo).not.toHaveBeenCalled()
  })

  it('com uma mudança no caminho não pergunta, e a mudança relê sozinha', async () => {
    const { ler, carimbo, tela } = montar(['a'])
    await passar(0)
    let terminar = () => {}
    act(() => tela.result.current.alterar(() => new Promise<void>(r => { terminar = r })))
    await passar(2 * INTERVALO)
    expect(carimbo).not.toHaveBeenCalled()
    await act(async () => { terminar() })
    await passar(0)
    expect(ler).toHaveBeenCalledTimes(2)
  })

  it('um carimbo que falha não avisa e a próxima volta tenta de novo', async () => {
    const { ler, carimbo, tela } = montar([])
    carimbo.mockRejectedValueOnce(new Error('sem rede'))
    await passar(0)
    await passar(INTERVALO)
    expect(tela.result.current.falha).toBeNull()
    expect(ler).toHaveBeenCalledTimes(1)
    await passar(INTERVALO)
    expect(ler).toHaveBeenCalledTimes(2)
  })

  it('uma leitura que falha depois de o carimbo mudar é tentada de novo na próxima volta', async () => {
    const { ler, tela } = montar(['a', 'b', 'b'])
    await passar(INTERVALO)   // a primeira volta: lê com o carimbo a
    expect(ler).toHaveBeenCalledTimes(2)
    ler.mockRejectedValueOnce(new Error('sem rede'))
    await passar(INTERVALO)   // b: a leitura falha
    expect(ler).toHaveBeenCalledTimes(3)
    expect(tela.result.current.falha).toBeNull()
    await passar(INTERVALO)   // b de novo: lê outra vez
    expect(ler).toHaveBeenCalledTimes(4)
    expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: 3 })   // a que falhou não contou
  })

  it('um carimbo pedido antes de a leitura mudar não a troca pela de antes', async () => {
    let responder = (_: string) => {}
    const carimbo = () => new Promise<string>(r => { responder = r })
    const [antes, depois] = [vi.fn(() => Promise.resolve('antes')), vi.fn(() => Promise.resolve('depois'))]
    const tela = renderHook(({ ler }) => useDados(true, ler, 'os dias', carimbo), { initialProps: { ler: antes } })
    await passar(INTERVALO)
    tela.rerender({ ler: depois })
    await passar(0)
    await act(async () => responder('a'))
    expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: 'depois' })
    expect(antes).toHaveBeenCalledTimes(1)
  })

  it('sem carimbo, nada de relógio', async () => {
    const ler = vi.fn(() => Promise.resolve(1))
    renderHook(() => useDados(true, ler, 'os desejos'))
    await passar(3 * INTERVALO)
    expect(ler).toHaveBeenCalledTimes(1)
  })
})

// A tela com cópia (df-4x4ht.3): sem rede mostra o que guardou, e a mudança marcada com naFila espera na fila.
describe('useDados com cópia', () => {
  type Tela = { itens: string[]; listas: string[] }
  const ITENS = { chave: 'lista/itens', versao: 1 }
  const LISTAS = { chave: 'lista/listas', versao: 1 }
  const PAO = { metodo: 'POST', rota: 'api/lista/itens', corpo: { id: 'a'.repeat(32), texto: 'pão' }, descricao: 'Acrescentar pão' }
  const comPao = (v: Tela) => ({ ...v, itens: [...v.itens, 'pão'] })
  const comFarmacia = (v: Tela) => ({ ...v, listas: [...v.listas, 'farmácia'] })

  // O servidor de mentira: o que ele tem, se há rede, e como responde a uma mudança da fila.
  const servidor = { rede: true, valor: { itens: ['leite'], listas: ['mercado'] } as Tela, recusa: 0, mudancas: [] as string[] }
  const ler = vi.fn(async (): Promise<Tela> => {
    if (!servidor.rede) throw new SemResposta('Failed to fetch')
    return structuredClone(servidor.valor)
  })
  // Cada teste com uma pessoa nova: o banco de cada uma é um aparelho vazio.
  let pessoas = 0
  let eu: Eu
  let copia: Copia<Tela>
  let desligar = () => {}

  beforeEach(() => {
    Object.assign(servidor, { rede: true, valor: { itens: ['leite'], listas: ['mercado'] }, recusa: 0, mudancas: [] })
    ler.mockClear()
    eu = { id: `p${++pessoas}`, nome: 'Ana', modulos: ['lista'], admin: false }
    copia = { pessoa: eu.id, partes: { itens: ITENS, listas: LISTAS } }
    vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes: RequestInit) => {
      if (!servidor.rede) throw new TypeError('Failed to fetch')
      if (url === '/api/eu') return new Response(JSON.stringify(eu))
      servidor.mudancas.push(`${opcoes.method} ${url}`)
      if (servidor.recusa) return new Response(JSON.stringify({ detail: 'recusado' }), { status: servidor.recusa })
      // O servidor grava do seu jeito: a releitura é que mostra como ficou.
      servidor.valor = { ...servidor.valor, itens: [...servidor.valor.itens, 'Pão'] }
      return new Response(null, { status: 204 })
    }))
  })
  afterEach(() => {
    cleanup()   // a tela de um teste não ouve a fila do seguinte
    desligar()
    desligar = () => {}
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  const montar = (comCopia = true) => renderHook(() => useDados(true, ler, 'a lista', undefined, comCopia ? copia : undefined))
  const naTela = (tela: ReturnType<typeof montar>) => tela.result.current.carga
  const pronta = async (tela: ReturnType<typeof montar>) => {
    await waitFor(() => expect(naTela(tela).fase).toBe('ok'))
    return tela
  }
  const guardado = async (chave: string) => (await guardaDe(eu.id).ler(chave, 1))?.valor
  const naFila = async () => (await pendentes(eu.id)).map(m => m.descricao)
  const acrescentar = (tela: ReturnType<typeof montar>, acao = vi.fn(() => Promise.resolve())) => {
    act(() => tela.result.current.alterar(acao, comPao, PAO))
    return acao
  }

  it('com rede, mostra o que o servidor mandou, diz que não é cópia e guarda cada parte', async () => {
    const tela = await pronta(montar())
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: servidor.valor })
    expect(tela.result.current.daCopia).toBe(false)
    expect(tela.result.current.lidaEm).toEqual(expect.any(String))
    expect(await guardado('lista/itens')).toEqual(['leite'])
    expect(await guardado('lista/listas')).toEqual(['mercado'])
  })

  it('sem resposta do servidor e com cópia, mostra a cópia e sabe que é cópia e de quando', async () => {
    const lidaEm = (await pronta(montar())).result.current.lidaEm
    servidor.rede = false
    const tela = await pronta(montar())
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['mercado'] } })
    expect(tela.result.current.daCopia).toBe(true)
    expect(tela.result.current.lidaEm).toBe(lidaEm)
    expect(tela.result.current.falha).toBeNull()
  })

  it('sem resposta e sem cópia, o erro de hoje', async () => {
    servidor.rede = false
    const tela = montar()
    await waitFor(() => expect(naTela(tela)).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' }))
    expect(tela.result.current.daCopia).toBe(false)
  })

  it('o servidor mudo: a leitura que não responde dentro do prazo cai na cópia', async () => {
    (await pronta(montar())).unmount()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })   // só o relógio do prazo
    ler.mockImplementationOnce(() => new Promise<Tela>(() => {}))
    const tela = montar()
    // A cópia foi lida e o prazo de cada parte corre. Não por waitFor, que espera por setTimeout.
    await new Promise<void>(feito => {
      const olhar = setInterval(() => {
        if (vi.getTimerCount() < 2) return
        clearInterval(olhar)
        feito()
      }, 1)
    })
    await act(() => vi.advanceTimersByTimeAsync(PRAZO - 1))
    expect(naTela(tela).fase).toBe('carregando')
    await act(() => vi.advanceTimersByTimeAsync(1))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['mercado'] } })
    expect(tela.result.current.daCopia).toBe(true)
  })

  it('a mudança com naFila feita sem rede aparece no toque, espera na fila e segue na tela que monta de novo', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    const acao = acrescentar(tela)
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(tela.result.current.ocupado).toBe(false)   // nada a esperar: a pessoa segue mexendo
    await waitFor(async () => expect(await guardado('lista/itens')).toEqual(['leite', 'pão']))
    expect(await naFila()).toEqual(['Acrescentar pão'])
    expect(acao).not.toHaveBeenCalled()
    expect(tela.result.current.daCopia).toBe(false)   // o que está na tela veio do servidor, e ela não releu
    expect(ler).toHaveBeenCalledTimes(1)
    tela.unmount()
    const deNovo = await pronta(montar())
    expect(naTela(deNovo)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(deNovo.result.current.daCopia).toBe(true)
  })

  it('o depois de uma mudança com naFila roda com ela já na fila e na cópia: a tela que abre a seguir lê de lá', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    const visto = new Promise(feito => {
      act(() => tela.result.current.alterar(() => Promise.resolve(), comPao, PAO, () => feito(Promise.all([naFila(), guardado('lista/itens')]))))
    })
    expect(await visto).toEqual([['Acrescentar pão'], ['leite', 'pão']])
  })

  it('a parte que a mudança não trocou fica na cópia como foi lida, e a trocada guarda a hora daquela leitura', async () => {
    const tela = await pronta(montar())
    const lidaEm = tela.result.current.lidaEm
    acrescentar(tela)
    await waitFor(async () => expect(await guardado('lista/itens')).toEqual(['leite', 'pão']))
    expect(await guardaDe(eu.id).ler('lista/itens', 1)).toEqual({ valor: ['leite', 'pão'], lidaEm })
    expect(await guardado('lista/listas')).toEqual(['mercado'])
  })

  it('duas mudanças seguidas sem rede ficam as duas na tela, na cópia e na fila, na ordem', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    acrescentar(tela)
    act(() => tela.result.current.alterar(vi.fn(), v => ({ ...v, itens: [...v.itens, 'café'] }), { ...PAO, corpo: { id: 'b'.repeat(32) }, descricao: 'Acrescentar café' }))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão', 'café'], listas: ['mercado'] } })
    await waitFor(async () => expect(await guardado('lista/itens')).toEqual(['leite', 'pão', 'café']))
    expect(await naFila()).toEqual(['Acrescentar pão', 'Acrescentar café'])
  })

  it('uma leitura do servidor que chega com a mudança na fila não a desfaz, nem na tela nem na cópia', async () => {
    const tela = await pronta(montar())
    let responder = (_: Tela) => {}
    ler.mockImplementationOnce(() => new Promise<Tela>(r => { responder = r }))
    act(() => { void tela.result.current.reler() })
    acrescentar(tela)
    await waitFor(async () => expect(await guardado('lista/itens')).toEqual(['leite', 'pão']))
    await act(async () => responder({ itens: ['leite'], listas: ['mercado'] }))
    // Outra tela do mesmo recurso, com a mudança ainda na fila: lê a cópia e não o servidor.
    const outra = await pronta(montar())
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(naTela(outra)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(await guardado('lista/itens')).toEqual(['leite', 'pão'])
    expect(ler).toHaveBeenCalledTimes(2)   // a da abertura e a que estava no caminho
  })

  it('a leitura pedida logo depois do toque, com a mudança ainda a caminho da fila e da cópia, não a tira da tela', async () => {
    const tela = await pronta(montar())
    let relida = Promise.resolve(false)
    act(() => {
      tela.result.current.alterar(vi.fn(() => Promise.resolve()), comPao, PAO)
      relida = tela.result.current.reler()
    })
    await act(async () => { await relida })
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(await guardado('lista/itens')).toEqual(['leite', 'pão'])
    expect(await naFila()).toEqual(['Acrescentar pão'])
  })

  it('com a mudança na fila, reler mostra a cópia e não pergunta ao servidor', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    acrescentar(tela)
    await waitFor(async () => expect(await guardado('lista/itens')).toEqual(['leite', 'pão']))
    servidor.rede = true   // a rede voltou, mas a fila ainda não saiu
    await act(async () => { await tela.result.current.reler() })
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(tela.result.current.daCopia).toBe(true)
    expect(ler).toHaveBeenCalledTimes(1)
  })

  it('depois do envio a tela relê do servidor, e a cópia fica com o que ele mandou', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    acrescentar(tela)
    await waitFor(async () => expect(await naFila()).toEqual(['Acrescentar pão']))
    servidor.rede = true
    desligar = ligarEnvio(eu)   // a casca, com a rede de volta
    await waitFor(() => expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'Pão'], listas: ['mercado'] } }))
    expect(servidor.mudancas).toEqual(['POST /api/lista/itens'])
    expect(tela.result.current.daCopia).toBe(false)
    expect(await naFila()).toEqual([])
    expect(await guardado('lista/itens')).toEqual(['leite', 'Pão'])
  })

  it('com rede, a mudança com naFila sai na hora pela fila e a tela relê', async () => {
    desligar = ligarEnvio(eu)
    const tela = await pronta(montar())
    const acao = acrescentar(tela)
    await waitFor(() => expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'Pão'], listas: ['mercado'] } }))
    expect(servidor.mudancas).toEqual(['POST /api/lista/itens'])
    expect(acao).not.toHaveBeenCalled()
  })

  it('a mudança que o servidor recusa sai da fila, e a tela relê e deixa de mostrá-la', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    acrescentar(tela)
    await waitFor(async () => expect(await naFila()).toEqual(['Acrescentar pão']))
    Object.assign(servidor, { rede: true, recusa: 409 })
    desligar = ligarEnvio(eu)
    await waitFor(() => expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['mercado'] } }))
    expect((await recusadas(eu.id)).map(r => r.descricao)).toEqual(['Acrescentar pão'])
    expect(await guardado('lista/itens')).toEqual(['leite'])
  })

  it('duas telas de formas diferentes sobre o mesmo recurso: sem rede, a mudança que uma pôs na fila aparece na outra ao montar', async () => {
    type Lista = { itens: string[]; historico: string[] }
    const daLista: Copia<Lista> = { pessoa: eu.id, partes: { itens: ITENS, historico: { chave: 'lista/historico', versao: 1 } } }
    const lerLista = vi.fn(async (): Promise<Lista> => {
      if (!servidor.rede) throw new SemResposta('Failed to fetch')
      return { itens: [...servidor.valor.itens], historico: ['café'] }
    })
    const indice = await pronta(montar())
    indice.unmount()
    const lista = renderHook(() => useDados(true, lerLista, 'a lista', undefined, daLista))
    await waitFor(() => expect(lista.result.current.carga.fase).toBe('ok'))
    servidor.rede = false
    act(() => lista.result.current.alterar(vi.fn(), v => ({ ...v, itens: [...v.itens, 'pão'] }), PAO))
    await waitFor(async () => expect(await guardado('lista/itens')).toEqual(['leite', 'pão']))
    const deNovo = await pronta(montar())
    expect(naTela(deNovo)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(deNovo.result.current.daCopia).toBe(true)
  })

  it.each([
    ['sem copia', false, true],
    ['sem antes', true, false],
  ])('%s, a mudança com naFila vai ao servidor como hoje e nada entra na fila', async (_, comCopia, comAntes) => {
    const tela = await pronta(montar(comCopia))
    const acao = vi.fn(() => Promise.resolve())
    act(() => tela.result.current.alterar(acao, comAntes ? comPao : undefined, PAO))
    expect(tela.result.current.ocupado).toBe(true)
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    expect(acao).toHaveBeenCalledTimes(1)
    expect(await naFila()).toEqual([])
    expect(ler).toHaveBeenCalledTimes(2)   // a mudança relê
  })

  // O Safari do iPhone com o ninho fora da tela de início (df-4x4ht.7): nada é guardado nem enfileirado.
  describe('no Safari do iPhone sem o ninho instalado', () => {
    beforeEach(() => {
      Object.defineProperty(navigator, 'standalone', { value: false, configurable: true })
    })
    afterEach(() => {
      Reflect.deleteProperty(navigator, 'standalone')
    })

    it('a leitura não grava a cópia, e sem rede a tela mostra o erro de hoje mesmo havendo uma cópia de antes', async () => {
      await guardaDe(eu.id).gravar('lista/itens', 1, ['de antes'])
      await guardaDe(eu.id).gravar('lista/listas', 1, ['de antes'])
      const abrir = vi.spyOn(indexedDB, 'open')
      const tela = await pronta(montar())
      expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['mercado'] } })
      expect(tela.result.current.daCopia).toBe(false)
      expect(await guardado('lista/itens')).toEqual(['de antes'])
      servidor.rede = false
      cleanup()
      abrir.mockClear()
      const semRede = montar()
      await waitFor(() => expect(naTela(semRede)).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' }))
      expect(abrir).not.toHaveBeenCalled()   // nem lê o que o aparelho tem
    })

    it('a mudança com naFila vai direto ao servidor como hoje, e nada entra na fila nem na cópia', async () => {
      const tela = await pronta(montar())
      const acao = acrescentar(tela)
      expect(tela.result.current.ocupado).toBe(true)
      await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
      expect(acao).toHaveBeenCalledTimes(1)
      expect(ler).toHaveBeenCalledTimes(2)   // a mudança relê
      expect(await naFila()).toEqual([])
      expect(await guardado('lista/itens')).toBeUndefined()
    })

    it('o depois roda quando o servidor aceitou a mudança, antes de a tela reler; recusada, não roda', async () => {
      const tela = await pronta(montar())
      let aceitar = () => {}
      const depois = vi.fn(() => expect(ler).toHaveBeenCalledTimes(1))
      act(() => tela.result.current.alterar(() => new Promise<void>(feito => { aceitar = feito }), comPao, PAO, depois))
      expect(depois).not.toHaveBeenCalled()
      aceitar()
      await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
      expect(depois).toHaveBeenCalledTimes(1)
      expect(ler).toHaveBeenCalledTimes(2)

      act(() => tela.result.current.alterar(() => Promise.reject(new Error('recusado')), comPao, PAO, depois))
      await waitFor(() => expect(tela.result.current.falha).toBe('recusado'))
      await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
      expect(depois).toHaveBeenCalledTimes(1)
    })

    it('sem rede a mudança com naFila falha e a tela volta ao que era, como hoje', async () => {
      const tela = await pronta(montar())
      servidor.rede = false
      acrescentar(tela, vi.fn(() => Promise.reject(new SemResposta('Failed to fetch'))))
      await waitFor(() => expect(tela.result.current.falha).toContain('Failed to fetch'))
      expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['mercado'] } })
      expect(await naFila()).toEqual([])
    })
  })

  it('num aparelho que recusa o IndexedDB, a tela lê com rede e a mudança com naFila vai ao servidor como hoje', async () => {
    vi.spyOn(indexedDB, 'open').mockImplementation(() => { throw new DOMException('o navegador recusou', 'SecurityError') })
    const tela = await pronta(montar())
    expect(tela.result.current.daCopia).toBe(false)
    const acao = acrescentar(tela)
    await waitFor(() => expect(acao).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    expect(ler).toHaveBeenCalledTimes(2)
    // O depois dela roda uma vez, quando o servidor a aceitou.
    const depois = vi.fn()
    const outra = vi.fn(() => Promise.resolve())
    act(() => tela.result.current.alterar(outra, comPao, PAO, depois))
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    expect(outra).toHaveBeenCalledTimes(1)
    expect(depois).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['com copia', true],
    ['sem copia', false],
  ])('%s, a mudança sem naFila que o servidor aceitou fica na tela quando a releitura fica sem resposta, com o aviso', async (_, comCopia) => {
    const tela = await pronta(montar(comCopia))
    const acao = vi.fn(async () => { servidor.rede = false })   // o servidor aceita, e a rede cai antes da releitura
    act(() => tela.result.current.alterar(acao, comPao))
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(tela.result.current.falha).toBe('Não foi possível reler a lista: Failed to fetch')
    expect(tela.result.current.daCopia).toBe(false)
    // O iPhone bloqueado e desbloqueado, ainda sem rede: a tela relê, e a mudança segue nela (com cópia, vinda da cópia).
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    await waitFor(() => expect(ler).toHaveBeenCalledTimes(3))
    await waitFor(() => expect(tela.result.current.daCopia).toBe(comCopia))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
  })

  it('a mudança sem naFila aceita com outra da pessoa na fila: a tela fica com as duas, sem aviso, e relê quando a fila sai', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    acrescentar(tela)
    await waitFor(async () => expect(await naFila()).toEqual(['Acrescentar pão']))
    servidor.rede = true   // a rede voltou, e a fila ainda não saiu
    act(() => tela.result.current.alterar(() => Promise.resolve(), comFarmacia))
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado', 'farmácia'] } })
    expect(tela.result.current.falha).toBeNull()
    expect(tela.result.current.daCopia).toBe(false)
    // Uma leitura com a fila ainda por sair mostra a cópia, e a cópia tem as duas mudanças.
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    await waitFor(() => expect(tela.result.current.daCopia).toBe(true))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado', 'farmácia'] } })
    expect(ler).toHaveBeenCalledTimes(1)
    desligar = ligarEnvio(eu)
    await waitFor(() => expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'Pão'], listas: ['mercado'] } }))
  })

  it('a mudança sem naFila que falha sem rede volta a tela ao que a cópia tem, com o erro dela', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    act(() => tela.result.current.alterar(() => Promise.reject(new SemResposta('Failed to fetch')), comPao))
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['mercado'] } })
    expect(tela.result.current.falha).toBe('Failed to fetch')
    expect(tela.result.current.daCopia).toBe(true)
  })

  it('a mudança sem naFila que falha depois de outra aceita: a cópia que volta à tela tem a aceita', async () => {
    const tela = await pronta(montar())
    act(() => tela.result.current.alterar(async () => { servidor.rede = false }, comPao))
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    act(() => tela.result.current.alterar(() => Promise.reject(new SemResposta('Failed to fetch')), comFarmacia))
    await waitFor(() => expect(tela.result.current.daCopia).toBe(true))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(tela.result.current.falha).toBe('Failed to fetch')
  })

  it('a mudança sem naFila que falha com outra, feita depois dela, na fila: a cópia tem a da fila e não a que falhou', async () => {
    const tela = await pronta(montar())
    servidor.rede = false
    let falhar = (_: Error) => {}
    act(() => tela.result.current.alterar(() => new Promise((_, recusar) => { falhar = recusar }), comFarmacia))
    acrescentar(tela)   // sobre a tela que já mostra a farmácia
    await waitFor(async () => expect(await guardado('lista/itens')).toEqual(['leite', 'pão']))
    act(() => falhar(new SemResposta('Failed to fetch')))
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    expect(await guardado('lista/listas')).toEqual(['mercado'])
  })

  it('a leitura de outra tela que cruza com uma mudança sem naFila mostra o que o servidor mandou, e não a cópia', async () => {
    const lista = await pronta(montar())
    let aceitar = () => {}
    // Trocar o nome da lista, sem `antes`: a tela só o mostra quando o servidor responde.
    act(() => lista.result.current.alterar(() => new Promise<void>(feito => { aceitar = feito })))
    servidor.valor = { itens: ['leite'], listas: ['feira'] }   // o servidor já trocou, e ainda não respondeu
    const indice = await pronta(montar())
    expect(naTela(indice)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['feira'] } })
    expect(indice.result.current.daCopia).toBe(false)
    expect(await guardado('lista/listas')).toEqual(['mercado'])
    act(() => aceitar())
    await waitFor(() => expect(naTela(lista)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['feira'] } }))
    await waitFor(async () => expect(await guardado('lista/listas')).toEqual(['feira']))
  })

  // O relógio do carimbo na mão do teste; os outros setInterval (o do waitFor) seguem de verdade.
  const relogioDoCarimbo = () => {
    const voltas: (() => void)[] = []
    const deVerdade = globalThis.setInterval
    vi.spyOn(globalThis, 'setInterval').mockImplementation(((feito: () => void, ms?: number) => {
      if (ms !== INTERVALO) return deVerdade(feito, ms)
      voltas.push(feito)
      return 0
    }) as typeof setInterval)
    return voltas
  }

  it('com carimbo, a mudança sem naFila aceita com outra na fila segue na tela depois da volta do carimbo', async () => {
    const voltas = relogioDoCarimbo()
    const carimbo = async () => 'a'
    const tela = await pronta(renderHook(() => useDados(true, ler, 'a lista', carimbo, copia)))
    servidor.rede = false
    acrescentar(tela)
    await waitFor(async () => expect(await naFila()).toEqual(['Acrescentar pão']))
    servidor.rede = true   // a rede voltou, e a fila ainda não saiu
    act(() => tela.result.current.alterar(() => Promise.resolve(), comFarmacia))
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    act(() => voltas[0]())
    await waitFor(() => expect(tela.result.current.daCopia).toBe(true))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado', 'farmácia'] } })
  })

  it('com carimbo, a releitura que caiu na cópia não conta o carimbo como visto: a volta seguinte lê do servidor', async () => {
    const voltas = relogioDoCarimbo()
    let carimboDoServidor = 'a'
    const carimbo = vi.fn(async () => carimboDoServidor)
    const tela = renderHook(() => useDados(true, ler, 'a lista', carimbo, copia))
    await waitFor(() => expect(tela.result.current.carga.fase).toBe('ok'))
    act(() => voltas[0]())
    await waitFor(() => expect(ler).toHaveBeenCalledTimes(2))
    // A outra pessoa acrescenta: o carimbo responde, e a leitura que ele pede fica sem resposta.
    Object.assign(servidor, { valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    carimboDoServidor = 'b'
    ler.mockRejectedValueOnce(new SemResposta('Failed to fetch'))
    act(() => voltas[0]())
    await waitFor(() => expect(tela.result.current.daCopia).toBe(true))
    expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['mercado'] } })
    act(() => voltas[0]())   // o mesmo carimbo, com a rede de volta
    await waitFor(() => expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } }))
    expect(tela.result.current.daCopia).toBe(false)
  })

  it('sem naFila, a leitura pedida antes do toque e respondida depois não desfaz a mudança que está no caminho', async () => {
    const tela = await pronta(montar(false))
    let responder = (_: Tela) => {}
    ler.mockImplementationOnce(() => new Promise<Tela>(r => { responder = r }))
    act(() => { void tela.result.current.reler() })
    act(() => tela.result.current.alterar(() => new Promise(() => {}), comPao))
    await act(async () => responder({ itens: ['leite'], listas: ['mercado'] }))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
  })

  it('sem naFila, a mudança que falha, com a releitura falhando também, volta a tela ao que era', async () => {
    const tela = await pronta(montar(false))
    servidor.rede = false
    act(() => tela.result.current.alterar(() => Promise.reject(new SemResposta('Failed to fetch')), comPao))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite', 'pão'], listas: ['mercado'] } })
    await waitFor(() => expect(tela.result.current.ocupado).toBe(false))
    expect(naTela(tela)).toEqual({ fase: 'ok', valor: { itens: ['leite'], listas: ['mercado'] } })
    expect(tela.result.current.falha).toBe('Failed to fetch')
  })
})
