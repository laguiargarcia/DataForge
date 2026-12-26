import 'fake-indexeddb/auto'
import { IDBFactory } from 'fake-indexeddb'
import { openDB } from 'idb'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Eu } from '../eu'

let copia: typeof import('./copia')

// Uma página recém-aberta: o módulo começa do zero (sem conexão aberta, sem ter pedido o persist), e o que
// está no IndexedDB do aparelho fica.
async function abrirPagina() {
  vi.resetModules()
  copia = await import('./copia')
}

beforeEach(async () => {
  vi.stubGlobal('indexedDB', new IDBFactory())   // cada teste num aparelho vazio
  await abrirPagina()
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

const ANA: Eu = { id: 'a1', nome: 'Ana', modulos: ['lista'], admin: false }

describe('a cópia local', () => {
  it('o que uma pessoa gravou a outra não lê', async () => {
    const [ana, bia] = [copia.guardaDe('a1'), copia.guardaDe('b2')]
    await ana.gravar('lista/itens', 1, ['pão'])
    expect(await bia.ler('lista/itens', 1)).toBeUndefined()
    expect((await ana.ler('lista/itens', 1))?.valor).toEqual(['pão'])
  })

  it('reaberta a página, devolve o gravado com a hora; gravar de novo troca os dois', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-25T12:00:00Z'))
    await copia.guardaDe('a1').gravar('lista/itens', 1, ['pão'])
    await abrirPagina()
    const ana = copia.guardaDe('a1')
    expect(await ana.ler('lista/itens', 1)).toEqual({ valor: ['pão'], lidaEm: '2026-12-25T12:00:00.000Z' })
    vi.setSystemTime(new Date('2026-12-25T13:30:00Z'))
    await ana.gravar('lista/itens', 1, ['pão', 'leite'])
    expect(await ana.ler('lista/itens', 1)).toEqual({ valor: ['pão', 'leite'], lidaEm: '2026-12-25T13:30:00.000Z' })
  })

  it('gravar com a hora que a cópia já tinha a mantém: o resultado de uma mudança feita sem rede não é de agora', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-25T12:00:00Z'))
    const ana = copia.guardaDe('a1')
    await ana.gravar('lista/itens', 1, ['pão'])
    vi.setSystemTime(new Date('2026-12-27T09:00:00Z'))
    const antes = await ana.ler<string[]>('lista/itens', 1)
    await ana.gravar('lista/itens', 1, [...antes!.valor, 'leite'], antes!.lidaEm)
    expect(await ana.ler('lista/itens', 1)).toEqual({ valor: ['pão', 'leite'], lidaEm: '2026-12-25T12:00:00.000Z' })
  })

  it('sem nada gravado sob a chave, não há o que ler', async () => {
    const ana = copia.guardaDe('a1')
    await ana.gravar('lista/itens', 1, ['pão'])
    expect(await ana.ler('desejos', 1)).toBeUndefined()
  })

  it('um valor de versão anterior sai migrado, com a hora em que foi gravado', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-25T12:00:00Z'))
    const ana = copia.guardaDe('a1')
    await ana.gravar('lista/itens', 1, ['pão'])
    const migrar = vi.fn((antigo: unknown) => (antigo as string[]).map(texto => ({ texto })))
    expect(await ana.ler('lista/itens', 2, migrar)).toEqual({ valor: [{ texto: 'pão' }], lidaEm: '2026-12-25T12:00:00.000Z' })
    expect(migrar).toHaveBeenCalledExactlyOnceWith(['pão'], 1)
  })

  it('o que não migra sai undefined: sem migrar, com um migrar que não dá conta, ou gravado numa versão mais nova', async () => {
    const ana = copia.guardaDe('a1')
    await ana.gravar('lista/itens', 2, ['pão'])
    expect(await ana.ler('lista/itens', 3)).toBeUndefined()
    expect(await ana.ler('lista/itens', 3, () => undefined)).toBeUndefined()
    const migrar = vi.fn(() => ['outro'])
    expect(await ana.ler('lista/itens', 1, migrar)).toBeUndefined()
    expect(migrar).not.toHaveBeenCalled()
  })

  it('pede ao navegador para manter o que guarda uma vez só, na primeira gravação', async () => {
    const persist = vi.fn(async () => true)
    vi.stubGlobal('navigator', { storage: { persist } })
    const ana = copia.guardaDe('a1')
    await ana.ler('lista/itens', 1)
    expect(persist).not.toHaveBeenCalled()
    await ana.gravar('lista/itens', 1, ['pão'])
    await ana.gravar('lista/itens', 1, ['pão', 'leite'])
    await copia.guardaDe('b2').gravar('lista/itens', 1, [])
    await copia.lembrarQuemEntrou(ANA)
    expect(persist).toHaveBeenCalledTimes(1)
  })

  it('com o pedido de manter recusado, falhando ou ausente, grava assim mesmo', async () => {
    for (const storage of [{ persist: async () => false }, { persist: () => Promise.reject(new Error('não pode')) }, {}, undefined]) {
      vi.stubGlobal('navigator', { storage })
      await abrirPagina()
      const ana = copia.guardaDe('a1')
      await ana.gravar('lista/itens', 1, ['pão'])
      expect((await ana.ler('lista/itens', 1))?.valor).toEqual(['pão'])
    }
  })

  it('o banco que as telas de antes criaram, só com a cópia, ganha a fila e as recusadas sem perder o que guardava', async () => {
    const antigo = await openDB('ninho-pessoa-a1', 1, { upgrade: db => { db.createObjectStore('copia') } })
    await antigo.put('copia', { versao: 1, valor: ['pão'], lidaEm: '2026-12-25T12:00:00.000Z' }, 'lista/itens')
    antigo.close()
    expect(await copia.guardaDe('a1').ler('lista/itens', 1)).toEqual({ valor: ['pão'], lidaEm: '2026-12-25T12:00:00.000Z' })
    const banco = await copia.abrirBancoDe('a1')
    expect([...banco.objectStoreNames]).toEqual(['copia', 'fila', 'recusadas'])
  })

  it('o registro do aparelho não ganha fila nem muda de versão: a página com as telas de antes segue gravando nele', async () => {
    await copia.lembrarQuemEntrou(ANA)
    const aparelho = await openDB('ninho-aparelho')
    expect(aparelho.version).toBe(1)
    expect([...aparelho.objectStoreNames]).toEqual(['copia'])
    aparelho.close()
  })

  it('outra aba, com telas mais novas, muda o banco sem esperar por esta, que passa a falhar', async () => {
    const ana = copia.guardaDe('a1')
    await ana.gravar('lista/itens', 1, ['pão'])
    const [{ name }] = await indexedDB.databases()
    const nova = await openDB(name!, 3)   // sem esta aba largar a conexão, ficaria esperando
    expect(nova.version).toBe(3)
    await expect(ana.ler('lista/itens', 1)).rejects.toThrow()
    nova.close()
  })
})

describe('quem entrou por último neste aparelho', () => {
  it('ninguém, enquanto ninguém entrou', async () => {
    expect(await copia.quemEntrouPorUltimo()).toBeNull()
  })

  it('devolve quem foi lembrado, também com a página reaberta, e ninguém depois que a pessoa saiu', async () => {
    await copia.lembrarQuemEntrou(ANA)
    expect(await copia.quemEntrouPorUltimo()).toEqual(ANA)
    await abrirPagina()
    expect(await copia.quemEntrouPorUltimo()).toEqual(ANA)
    await copia.lembrarQuemEntrou(null)
    expect(await copia.quemEntrouPorUltimo()).toBeNull()
  })

  it('fica fora do banco de qualquer pessoa', async () => {
    await copia.lembrarQuemEntrou(ANA)
    const ana = copia.guardaDe(ANA.id)
    expect(await ana.ler('quem-entrou', 1)).toBeUndefined()
  })
})
