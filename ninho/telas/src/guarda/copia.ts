// A cópia local: o que uma tela leu do servidor fica guardado no aparelho, para ela mostrar quando não há rede
// (docs/architecture-v2/mobile-client.md, "On the phone"). Um banco IndexedDB por pessoa, com o id dela no nome:
// duas pessoas podem entrar no mesmo aparelho, e uma nunca lê o que a outra guardou. Cada valor leva a versão da
// sua forma, para a tela migrar o que guardou antes de a forma mudar, e a hora em que foi guardado. Fora dos
// bancos por pessoa, um registro do aparelho lembra quem entrou por último: sem rede não há a quem perguntar.

import { openDB, type IDBPDatabase } from 'idb'
import type { Eu } from '../eu'

/** O que `ler` devolve: o valor e quando ele foi guardado (um instante ISO, pelo relógio do aparelho). */
export type Lido<T> = { valor: T; lidaEm: string }

/** O que uma pessoa guardou neste aparelho. */
export type Guarda = {
  /** Guarda `valor` sob `chave`, no lugar do que havia, com a `versao` da forma dele e a hora de agora. */
  gravar<T>(chave: string, versao: number, valor: T): Promise<void>
  /** O que está guardado sob `chave`. O que foi guardado numa versão anterior passa por `migrar`, que recebe o
   * valor antigo e a versão dele; sai undefined quando não há nada, quando `migrar` falta ou não dá conta, e
   * quando o guardado é de uma versão mais nova que a pedida (uma aba com telas velhas). */
  ler<T>(chave: string, versao: number, migrar?: (antigo: unknown, de: number) => T | undefined): Promise<Lido<T> | undefined>
}

type Guardado = { versao: number; valor: unknown; lidaEm: string }

const VERSAO_DO_BANCO = 1
const COPIA = 'copia'
const APARELHO = 'ninho-aparelho'
const QUEM_ENTROU = 'quem-entrou'
// A forma de Eu (src/eu.ts) que o registro do aparelho guarda.
const VERSAO_DE_EU = 1

// Uma conexão por banco enquanto a página vive.
const abertos = new Map<string, Promise<IDBPDatabase>>()

function abrir(nome: string): Promise<IDBPDatabase> {
  const aberto = abertos.get(nome)
  if (aberto) return aberto
  const esquecer = () => {
    abertos.delete(nome)
  }
  const banco = openDB(nome, VERSAO_DO_BANCO, {
    upgrade(db) {
      db.createObjectStore(COPIA)
    },
    // Outra aba, com telas mais novas, quer mudar o banco: esta larga a conexão, ou a mudança esperaria por ela
    // até a aba fechar.
    blocking(_atual, _nova, evento) {
      const conexao = evento.target as IDBDatabase
      conexao.close()
      esquecer()
    },
    terminated: esquecer,
  })
  banco.catch(esquecer)
  abertos.set(nome, banco)
  return banco
}

let pediuParaManter = false

// O navegador pode apagar o que um site guardou quando falta espaço; com o pedido aceito, ele mantém. Vai uma vez,
// na primeira gravação, e ninguém espera a resposta: recusado, ou num navegador sem isso, a cópia vale enquanto
// o navegador não a apagar.
function pedirParaManter(): void {
  if (pediuParaManter) return
  pediuParaManter = true
  navigator.storage?.persist?.().catch(() => undefined)
}

async function guardaEm(nome: string): Promise<Guarda> {
  await abrir(nome)
  return {
    async gravar<T>(chave: string, versao: number, valor: T): Promise<void> {
      pedirParaManter()
      const guardado: Guardado = { versao, valor, lidaEm: new Date().toISOString() }
      const banco = await abrir(nome)
      await banco.put(COPIA, guardado, chave)
    },
    async ler<T>(chave: string, versao: number, migrar?: (antigo: unknown, de: number) => T | undefined): Promise<Lido<T> | undefined> {
      const banco = await abrir(nome)
      const guardado = (await banco.get(COPIA, chave)) as Guardado | undefined
      if (!guardado) return undefined
      if (guardado.versao === versao) return { valor: guardado.valor as T, lidaEm: guardado.lidaEm }
      if (guardado.versao > versao || !migrar) return undefined
      const migrado = migrar(guardado.valor, guardado.versao)
      return migrado === undefined ? undefined : { valor: migrado, lidaEm: guardado.lidaEm }
    },
  }
}

/** A guarda de uma pessoa neste aparelho: um banco IndexedDB só dela. */
export const guardaDe = (pessoaId: string): Promise<Guarda> => guardaEm(`ninho-pessoa-${pessoaId}`)

/** Quem entrou por último neste aparelho, ou null: ninguém entrou ainda, ou quem entrou saiu. */
export async function quemEntrouPorUltimo(): Promise<Eu | null> {
  const aparelho = await guardaEm(APARELHO)
  const lido = await aparelho.ler<Eu | null>(QUEM_ENTROU, VERSAO_DE_EU)
  return lido?.valor ?? null
}

/** Guarda no aparelho quem entrou, ou null quando a pessoa saiu. */
export async function lembrarQuemEntrou(eu: Eu | null): Promise<void> {
  const aparelho = await guardaEm(APARELHO)
  await aparelho.gravar(QUEM_ENTROU, VERSAO_DE_EU, eu)
}
