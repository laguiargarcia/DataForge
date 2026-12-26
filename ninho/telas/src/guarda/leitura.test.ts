// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { IDBFactory, IDBObjectStore } from 'fake-indexeddb'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Guarda } from './copia'
import type { Copia } from './leitura'

let copia: typeof import('./copia')
let fila: typeof import('./fila')
let leitura: typeof import('./leitura')
let pedido: typeof import('../pedido')

// Uma página recém-aberta: os módulos começam do zero, e o que está no IndexedDB do aparelho fica.
async function abrirPagina() {
  vi.resetModules()
  copia = await import('./copia')
  fila = await import('./fila')
  leitura = await import('./leitura')
  pedido = await import('../pedido')
}

beforeEach(async () => {
  vi.stubGlobal('indexedDB', new IDBFactory())   // cada teste num aparelho vazio
  await abrirPagina()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const ANA = 'a1'
const BIA = 'b2'
const semRede = () => Promise.reject(new pedido.SemResposta('Failed to fetch'))
const mudo = <T>() => new Promise<T>(() => {})
const marcar = <T extends { itens: string[] }>(valor: T): T => ({ ...valor, itens: ['leite ✓'] })
const MARCAR = { metodo: 'PATCH', rota: 'api/lista/itens/leite', corpo: { comprado: true }, descricao: 'Marcar Leite como comprado' }
// Só o relógio do prazo é de mentira: o IndexedDB de mentira anda por setImmediate.
const relogioDeMentira = () => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
// Espera a leitura ler a cópia e armar o prazo (um relógio por parte), sem andar o relógio de mentira.
async function ateArmar(relogios: number) {
  await new Promise<void>(feito => {
    const olhar = setInterval(() => {
      if (vi.getTimerCount() < relogios) return
      clearInterval(olhar)
      feito()
    }, 1)
  })
}

describe('podeGuardar', () => {
  // O `navigator.standalone` só existe no Safari do iPhone e do iPad: true com o ninho na tela de início.
  const noNavegador = (standalone: boolean | undefined) => vi.stubGlobal('navigator', { standalone })

  it('no Safari do iPhone, com o ninho fora da tela de início, não guarda', () => {
    noNavegador(false)
    expect(leitura.podeGuardar()).toBe(false)
  })

  it('no iPhone com o ninho instalado na tela de início, guarda', () => {
    noNavegador(true)
    expect(leitura.podeGuardar()).toBe(true)
  })

  it('na casca Android e num navegador de PC, que não têm o standalone, guarda', () => {
    noNavegador(undefined)
    expect(leitura.podeGuardar()).toBe(true)
    vi.unstubAllGlobals()
    expect('standalone' in navigator).toBe(false)   // o navegador do teste é um deles
    expect(leitura.podeGuardar()).toBe(true)
  })
})

describe('lerComCopia', () => {
  const ler = (guarda: Guarda, doServidor: () => Promise<string[]>) => leitura.lerComCopia(guarda, 'lista/itens', 1, doServidor)

  it('com resposta, devolve o que o servidor mandou e o grava na cópia', async () => {
    const guarda = copia.guardaDe(ANA)
    const lida = await ler(guarda, async () => ['leite'])
    expect(lida).toEqual({ valor: ['leite'], daCopia: false, lidaEm: expect.any(String) })
    expect(await guarda.ler('lista/itens', 1)).toEqual({ valor: ['leite'], lidaEm: lida.lidaEm })
  })

  it.each([
    ['sem rede', () => new pedido.SemResposta('Failed to fetch')],
    ['num 502 do deploy', () => new pedido.ErroPedido('Falha no pedido: HTTP 502', 502)],
  ])('%s e com cópia, devolve a cópia e a hora em que ela foi lida do servidor', async (_, erro) => {
    const guarda = copia.guardaDe(ANA)
    await guarda.gravar('lista/itens', 1, ['leite'], '2026-01-02T03:04:05.000Z')
    await abrirPagina()
    const semResposta = erro()
    const lida = await ler(copia.guardaDe(ANA), () => Promise.reject(semResposta))
    expect(lida).toEqual({ valor: ['leite'], daCopia: true, lidaEm: '2026-01-02T03:04:05.000Z', erro: semResposta })
  })

  it('sem rede e sem cópia, lança o erro da leitura', async () => {
    await expect(ler(copia.guardaDe(ANA), semRede)).rejects.toThrow('Failed to fetch')
  })

  it('a cópia de outra pessoa não serve', async () => {
    await copia.guardaDe(BIA).gravar('lista/itens', 1, ['pão'])
    await expect(ler(copia.guardaDe(ANA), semRede)).rejects.toThrow('Failed to fetch')
  })

  it('a cópia de outra versão da forma não serve', async () => {
    const guarda = copia.guardaDe(ANA)
    await guarda.gravar('lista/itens', 2, [{ texto: 'leite' }])
    await expect(ler(guarda, semRede)).rejects.toThrow('Failed to fetch')
  })

  it.each([
    ['uma recusa do servidor', () => new pedido.ErroPedido('lista não encontrada', 404)],
    ['um defeito de quem leu', () => new TypeError('c.itens is undefined')],
  ])('%s não é falta de rede: lança o erro, mesmo com cópia, e a cópia fica', async (_, erro) => {
    const guarda = copia.guardaDe(ANA)
    await guarda.gravar('lista/itens', 1, ['leite'], '2026-01-02T03:04:05.000Z')
    const lancado = erro()
    await expect(ler(guarda, () => Promise.reject(lancado))).rejects.toBe(lancado)
    expect(await guarda.ler('lista/itens', 1)).toEqual({ valor: ['leite'], lidaEm: '2026-01-02T03:04:05.000Z' })
  })

  it('o servidor mudo: com cópia, a leitura cai nela quando o prazo acaba, e não antes', async () => {
    const guarda = copia.guardaDe(ANA)
    await guarda.gravar('lista/itens', 1, ['leite'], '2026-01-02T03:04:05.000Z')
    relogioDeMentira()
    let lida: unknown = null
    void ler(guarda, mudo).then(l => { lida = l })
    await ateArmar(1)
    await vi.advanceTimersByTimeAsync(leitura.PRAZO - 1)
    expect(lida).toBeNull()
    await vi.advanceTimersByTimeAsync(1)
    expect(lida).toEqual({ valor: ['leite'], daCopia: true, lidaEm: '2026-01-02T03:04:05.000Z', erro: new pedido.SemResposta('o servidor não respondeu a tempo') })
  })

  it('o servidor mudo: sem cópia não há prazo, e a leitura espera como antes', async () => {
    relogioDeMentira()
    const fim = vi.fn()
    ler(copia.guardaDe(ANA), mudo).then(fim, fim)
    await vi.advanceTimersByTimeAsync(10 * leitura.PRAZO)
    expect(vi.getTimerCount()).toBe(0)
    expect(fim).not.toHaveBeenCalled()
  })

  it('a resposta que chega dentro do prazo desliga o relógio', async () => {
    const guarda = copia.guardaDe(ANA)
    await guarda.gravar('lista/itens', 1, ['leite'])
    relogioDeMentira()
    expect((await ler(guarda, async () => ['leite', 'pão'])).valor).toEqual(['leite', 'pão'])
    expect(vi.getTimerCount()).toBe(0)
  })

  it('num aparelho que não lê nem grava a cópia, a leitura com rede segue e a sem rede lança', async () => {
    const recusa = () => Promise.reject(new DOMException('o navegador recusou', 'SecurityError'))
    const semGuarda: Guarda = { ler: recusa, gravar: recusa }
    expect(await ler(semGuarda, async () => ['leite'])).toMatchObject({ valor: ['leite'], daCopia: false })
    await expect(ler(semGuarda, semRede)).rejects.toThrow('Failed to fetch')
  })
})

// Duas telas de formas diferentes sobre os mesmos recursos, como o índice das listas e a tela de uma lista.
type Indice = { listas: string[]; itens: string[] }
type Lista = { itens: string[]; listas: string[]; historico: string[] }
const ITENS = { chave: 'lista/itens', versao: 1 }
const LISTAS = { chave: 'lista/listas', versao: 1 }
const doIndice = (pessoa: string): Copia<Indice> => ({ pessoa, partes: { listas: LISTAS, itens: ITENS } })
const daLista = (pessoa: string): Copia<Lista> => ({ pessoa, partes: { itens: ITENS, listas: LISTAS, historico: { chave: 'lista/historico', versao: 1 } } })
const INDICE: Indice = { listas: ['mercado'], itens: ['leite'] }
const LISTA: Lista = { itens: ['leite'], listas: ['mercado'], historico: ['café'] }

describe('lerPartes', () => {
  it('lê uma vez do servidor e grava cada parte no seu recurso', async () => {
    const ler = vi.fn(async () => LISTA)
    const lida = await leitura.lerPartes(daLista(ANA), ler)
    expect(lida).toEqual({ valor: LISTA, daCopia: false, lidaEm: expect.any(String) })
    expect(ler).toHaveBeenCalledTimes(1)
    const guarda = copia.guardaDe(ANA)
    expect((await guarda.ler('lista/itens', 1))?.valor).toEqual(['leite'])
    expect((await guarda.ler('lista/listas', 1))?.valor).toEqual(['mercado'])
    expect((await guarda.ler('lista/historico', 1))?.valor).toEqual(['café'])
  })

  it('sem rede, a tela de outra forma mostra o que a primeira guardou dos mesmos recursos', async () => {
    await leitura.lerPartes(daLista(ANA), async () => LISTA)
    await abrirPagina()
    const lida = await leitura.lerPartes(doIndice(ANA), semRede)
    expect(lida).toMatchObject({ valor: INDICE, daCopia: true })
  })

  it('sem rede, a hora é a da parte lida há mais tempo', async () => {
    const guarda = copia.guardaDe(ANA)
    await guarda.gravar('lista/listas', 1, ['mercado'], '2026-01-05T00:00:00.000Z')
    await guarda.gravar('lista/itens', 1, ['leite'], '2026-01-02T00:00:00.000Z')
    expect(await leitura.lerPartes(doIndice(ANA), semRede)).toEqual({
      valor: INDICE, daCopia: true, lidaEm: '2026-01-02T00:00:00.000Z', erro: new pedido.SemResposta('Failed to fetch'),
    })
  })

  it('sem rede e com uma parte sem cópia, lança o erro da leitura', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)   // o histórico nunca foi lido
    await expect(leitura.lerPartes(daLista(ANA), semRede)).rejects.toThrow('Failed to fetch')
  })

  it('o servidor mudo: com cópia de todas as partes, cai nela quando o prazo acaba', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
    relogioDeMentira()
    let lida: unknown = null
    void leitura.lerPartes(doIndice(ANA), mudo).then(l => { lida = l })
    await ateArmar(2)
    await vi.advanceTimersByTimeAsync(leitura.PRAZO - 1)
    expect(lida).toBeNull()
    await vi.advanceTimersByTimeAsync(1)
    expect(lida).toMatchObject({ valor: INDICE, daCopia: true })
  })

  it('o servidor lento: a parte com cópia sai dela no prazo, a sem cópia espera a resposta, e o todo é cópia', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
    relogioDeMentira()
    let responder = (_: Lista) => {}
    const lendo = leitura.lerPartes(daLista(ANA), () => new Promise<Lista>(r => { responder = r }))
    await ateArmar(2)   // o histórico não tem cópia, nem prazo
    await vi.advanceTimersByTimeAsync(leitura.PRAZO)
    responder({ itens: [], listas: [], historico: ['café'] })
    expect(await lendo).toMatchObject({ valor: LISTA, daCopia: true })
    expect((await copia.guardaDe(ANA).ler('lista/historico', 1))?.valor).toEqual(['café'])
  })

  it('com uma mudança da pessoa na fila, devolve a cópia e não lê do servidor', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
    await fila.enfileirar(ANA, MARCAR)
    const ler = vi.fn(async () => ({ listas: ['mercado'], itens: [] }))
    const lida = await leitura.lerPartes(doIndice(ANA), ler)
    expect(lida).toMatchObject({ valor: INDICE, daCopia: true })
    expect(lida.erro).toBeUndefined()   // não foi por falta de resposta
    expect(ler).not.toHaveBeenCalled()
  })

  it('a mudança na fila de outra pessoa não segura a leitura', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
    await fila.enfileirar(BIA, MARCAR)
    const novo = { listas: ['mercado'], itens: [] }
    expect(await leitura.lerPartes(doIndice(ANA), async () => novo)).toMatchObject({ valor: novo, daCopia: false })
  })

  it('com mudança na fila e sem a cópia inteira, mostra o que o servidor tem e não grava por cima da cópia', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
    await fila.enfileirar(ANA, MARCAR)
    const doServidor = { ...LISTA, itens: [] }
    expect(await leitura.lerPartes(daLista(ANA), async () => doServidor)).toMatchObject({ valor: doServidor, daCopia: false })
    const guarda = copia.guardaDe(ANA)
    expect((await guarda.ler('lista/itens', 1))?.valor).toEqual(['leite'])
    expect(await guarda.ler('lista/historico', 1)).toBeUndefined()
  })

  it('a resposta que chega com uma mudança já na fila não vai para a cópia: sai a cópia, com a mudança', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
    let responder = (_: Indice) => {}
    const lendo = leitura.lerPartes(doIndice(ANA), () => new Promise<Indice>(r => { responder = r }))
    // Com o pedido no caminho, outra tela põe a mudança na fila e grava o resultado dela na cópia.
    await fila.enfileirar(ANA, MARCAR)
    const mudado = { ...INDICE, itens: ['leite ✓'] }
    await leitura.mudarPartes(doIndice(ANA), marcar)
    responder(INDICE)
    expect(await lendo).toMatchObject({ valor: mudado, daCopia: true })
    expect((await copia.guardaDe(ANA).ler('lista/itens', 1))?.valor).toEqual(['leite ✓'])
  })

  it('a resposta de um pedido que saiu antes de a mudança entrar na fila e ser enviada não vai para a cópia', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      (url === '/api/eu' ? new Response(JSON.stringify({ id: ANA, nome: 'Ana', modulos: ['lista'], admin: false })) : new Response(null, { status: 204 }))))
    let responder = (_: Indice) => {}
    const lendo = leitura.lerPartes(doIndice(ANA), () => new Promise<Indice>(r => { responder = r }))
    await fila.enfileirar(ANA, MARCAR)
    const mudado = { ...INDICE, itens: ['leite ✓'] }
    await leitura.mudarPartes(doIndice(ANA), marcar)
    await fila.enviar({ id: ANA, nome: 'Ana', modulos: ['lista'], admin: false })
    expect(await fila.pendentes(ANA)).toEqual([])
    responder(INDICE)   // o servidor respondeu antes de receber a mudança
    expect(await lendo).toMatchObject({ valor: mudado, daCopia: true })
    expect((await copia.guardaDe(ANA).ler('lista/itens', 1))?.valor).toEqual(['leite ✓'])
  })

  it('a resposta que chega com uma mudança que outra aba pôs na fila não vai para a cópia', async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
    let responder = (_: Indice) => {}
    const lendo = leitura.lerPartes(doIndice(ANA), () => new Promise<Indice>(r => { responder = r }))
    await abrirPagina()   // a outra aba: os módulos dela não avisam os desta
    await fila.enfileirar(ANA, MARCAR)
    const mudado = { ...INDICE, itens: ['leite ✓'] }
    await leitura.mudarPartes(doIndice(ANA), marcar)
    responder(INDICE)
    expect(await lendo).toMatchObject({ valor: mudado, daCopia: true })
    expect((await copia.guardaDe(ANA).ler('lista/itens', 1))?.valor).toEqual(['leite ✓'])
  })

  it('a resposta que chega com uma mudança já na fila e sem a cópia inteira: mostra o que o servidor tem e não grava', async () => {
    let responder = (_: Indice) => {}
    const ler = vi.fn(() => new Promise<Indice>(r => { responder = r }))
    const lendo = leitura.lerPartes(doIndice(ANA), ler)
    await fila.enfileirar(ANA, MARCAR)
    responder(INDICE)
    expect(await lendo).toMatchObject({ valor: INDICE, daCopia: false })
    expect(ler).toHaveBeenCalledTimes(1)
    expect(await copia.guardaDe(ANA).ler('lista/itens', 1)).toBeUndefined()
  })
})

describe('mudarPartes', () => {
  const comPao = (valor: Indice): Indice => ({ ...valor, itens: [...valor.itens, 'pão'] })
  const guardar = async () => {
    const guarda = copia.guardaDe(ANA)
    await guarda.gravar('lista/listas', 1, ['mercado'], '2026-01-05T00:00:00.000Z')
    await guarda.gravar('lista/itens', 1, ['leite'], '2026-01-02T00:00:00.000Z')
    return guarda
  }

  it('grava só a parte que a mudança trocou, com a hora de leitura que essa parte tinha', async () => {
    const guarda = await guardar()
    const gravar = vi.spyOn(IDBObjectStore.prototype, 'put')
    await leitura.mudarPartes(doIndice(ANA), comPao)
    expect(await guarda.ler('lista/itens', 1)).toEqual({ valor: ['leite', 'pão'], lidaEm: '2026-01-02T00:00:00.000Z' })
    expect(await guarda.ler('lista/listas', 1)).toEqual({ valor: ['mercado'], lidaEm: '2026-01-05T00:00:00.000Z' })
    expect(gravar).toHaveBeenCalledTimes(1)
  })

  it('a parte mais nova que a outra guarda a hora dela, e não a da mais velha', async () => {
    const guarda = await guardar()
    await leitura.mudarPartes(doIndice(ANA), valor => ({ ...valor, listas: ['mercado', 'farmácia'] }))
    expect(await guarda.ler('lista/listas', 1)).toEqual({ valor: ['mercado', 'farmácia'], lidaEm: '2026-01-05T00:00:00.000Z' })
  })

  it('duas mudanças pedidas juntas ficam as duas: a segunda refaz por cima do que a primeira gravou', async () => {
    const guarda = await guardar()
    await Promise.all([
      leitura.mudarPartes(doIndice(ANA), comPao),
      leitura.mudarPartes(doIndice(ANA), valor => ({ ...valor, itens: [...valor.itens, 'café'] })),
    ])
    expect((await guarda.ler('lista/itens', 1))?.valor).toEqual(['leite', 'pão', 'café'])
  })

  it('sem a cópia inteira, não grava nada', async () => {
    const guarda = copia.guardaDe(ANA)
    await guarda.gravar('lista/itens', 1, ['leite'], '2026-01-02T00:00:00.000Z')
    await leitura.mudarPartes(doIndice(ANA), comPao)
    expect((await guarda.ler('lista/itens', 1))?.valor).toEqual(['leite'])
    expect(await guarda.ler('lista/listas', 1)).toBeUndefined()
  })

  it('a mudança que não se refaz falha sozinha: a seguinte é gravada', async () => {
    const guarda = await guardar()
    const quebrada = leitura.mudarPartes(doIndice(ANA), () => { throw new Error('o item sumiu') })
    const boa = leitura.mudarPartes(doIndice(ANA), comPao)
    await expect(quebrada).rejects.toThrow('o item sumiu')
    await boa
    expect((await guarda.ler('lista/itens', 1))?.valor).toEqual(['leite', 'pão'])
  })
})

describe('mudarDireto', () => {
  const comPao = (valor: Indice): Indice => ({ ...valor, itens: [...valor.itens, 'pão'] })
  const COM_PAO = { ...INDICE, itens: ['leite', 'pão'] }
  const itensGuardados = async () => (await copia.guardaDe(ANA).ler('lista/itens', 1))?.valor

  beforeEach(async () => {
    await leitura.lerPartes(doIndice(ANA), async () => INDICE)
  })

  it('a mudança que o servidor aceita é refeita na cópia, depois de ele aceitar', async () => {
    let aceitar = () => {}
    const mudando = leitura.mudarDireto(doIndice(ANA), () => new Promise<void>(feito => { aceitar = feito }), comPao)
    await leitura.lerPartes(doIndice(ANA), semRede)   // dá tempo à cópia: nada foi gravado ainda
    expect(await itensGuardados()).toEqual(['leite'])
    aceitar()
    await mudando
    expect(await itensGuardados()).toEqual(['leite', 'pão'])
    expect(await leitura.lerPartes(doIndice(ANA), semRede)).toMatchObject({ valor: COM_PAO, daCopia: true })
  })

  it('a mudança que falha lança o erro dela e não mexe na cópia', async () => {
    await expect(leitura.mudarDireto(doIndice(ANA), semRede, comPao)).rejects.toThrow('Failed to fetch')
    expect(await itensGuardados()).toEqual(['leite'])
  })

  it('sem como refazer (a tela não deu a mudança, ou ela quebra sobre a cópia), a mudança aceita não falha', async () => {
    await leitura.mudarDireto(doIndice(ANA), async () => {})
    await leitura.mudarDireto(doIndice(ANA), async () => {}, () => { throw new Error('o item sumiu') })
    expect(await itensGuardados()).toEqual(['leite'])
  })

  it('a resposta de uma leitura que chega com a mudança no caminho vai para a tela e não para a cópia', async () => {
    let aceitar = () => {}
    const mudando = leitura.mudarDireto(doIndice(ANA), () => new Promise<void>(feito => { aceitar = feito }), comPao)
    // O servidor leu depois de mudar: a resposta já tem o pão, e refazer a mudança por cima dela o poria duas vezes.
    expect(await leitura.lerPartes(doIndice(ANA), async () => COM_PAO)).toMatchObject({ valor: COM_PAO, daCopia: false })
    expect(await itensGuardados()).toEqual(['leite'])
    aceitar()
    await mudando
    expect(await itensGuardados()).toEqual(['leite', 'pão'])
  })

  it.each([
    ['aceita', async () => {}, ['leite', 'pão']],
    ['recusada', () => Promise.reject(new Error('recusada')), ['leite']],
  ])('a resposta de uma leitura que saiu antes de a mudança (%s) voltar vai para a tela e não para a cópia', async (_, acao, guardados) => {
    let responder = (_: Indice) => {}
    const ler = vi.fn(() => new Promise<Indice>(r => { responder = r }))
    const lendo = leitura.lerPartes(doIndice(ANA), ler)
    await vi.waitFor(() => expect(ler).toHaveBeenCalled())   // o pedido saiu antes de a mudança voltar
    await leitura.mudarDireto(doIndice(ANA), acao, comPao).catch(() => undefined)
    const doServidor = { ...INDICE, itens: [] }   // o servidor respondeu sem a mudança, e o que ele tinha já é outro
    responder(doServidor)
    expect(await lendo).toMatchObject({ valor: doServidor, daCopia: false })
    expect(await itensGuardados()).toEqual(guardados)
  })

  it('a leitura que cruza com a mudança direta e com uma da fila devolve a cópia, que tem a da fila', async () => {
    let aceitar = () => {}
    const mudando = leitura.mudarDireto(doIndice(ANA), () => new Promise<void>(feito => { aceitar = feito }), comPao)
    let responder = (_: Indice) => {}
    const lendo = leitura.lerPartes(doIndice(ANA), () => new Promise<Indice>(r => { responder = r }))
    await fila.enfileirar(ANA, MARCAR)
    await leitura.mudarPartes(doIndice(ANA), marcar)
    responder(COM_PAO)
    expect(await lendo).toMatchObject({ valor: { ...INDICE, itens: ['leite ✓'] }, daCopia: true })
    aceitar()
    await mudando
  })

  it('depois de a mudança voltar, a leitura do servidor vai para a cópia de novo', async () => {
    await leitura.mudarDireto(doIndice(ANA), async () => {}, comPao)
    await leitura.lerPartes(doIndice(ANA), async () => ({ ...INDICE, itens: ['leite', 'Pão'] }))
    expect(await itensGuardados()).toEqual(['leite', 'Pão'])
  })
})
