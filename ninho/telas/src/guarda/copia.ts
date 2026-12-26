// A cópia local: o que uma tela leu do servidor fica guardado no aparelho, para ela mostrar quando não há rede
// (docs/architecture-v2/mobile-client.md, "On the phone"). Um banco IndexedDB por pessoa, com o id dela no nome:
// duas pessoas podem entrar no mesmo aparelho, e uma nunca lê o que a outra guardou. Cada valor leva a versão da
// sua forma, para a tela migrar o que guardou antes de a forma mudar, e a hora em que foi guardado. Fora dos
// bancos por pessoa, um registro do aparelho lembra quem entrou por último: sem rede não há a quem perguntar.

import { openDB, type IDBPDatabase } from 'idb'
import type { Eu } from '../eu'

/** O que `ler` devolve: o valor e quando ele foi lido do servidor (um instante ISO, pelo relógio do aparelho). */
export type Lido<T> = { valor: T; lidaEm: string }

/** O que uma pessoa guardou neste aparelho. */
export type Guarda = {
  /** Guarda `valor` sob `chave`, no lugar do que havia, com a `versao` da forma dele e a hora em que foi lido do
   * servidor: agora, a não ser que venha `lidaEm`. Quem grava por cima o resultado de uma mudança feita sem rede
   * passa a hora que a cópia já tinha, ou a tela diria que o dado velho é de agora. */
  gravar<T>(chave: string, versao: number, valor: T, lidaEm?: string): Promise<void>
  /** O que está guardado sob `chave`. O que foi guardado numa versão anterior passa por `migrar`, que recebe o
   * valor antigo e a versão dele; sai undefined quando não há nada, quando `migrar` falta ou não dá conta, e
   * quando o guardado é de uma versão mais nova que a pedida (uma aba com telas velhas). */
  ler<T>(chave: string, versao: number, migrar?: (antigo: unknown, de: number) => T | undefined): Promise<Lido<T> | undefined>
}

type Guardado = { versao: number; valor: unknown; lidaEm: string }

// O banco de uma pessoa ganhou a fila na versão 2; o registro do aparelho não tem fila e segue na 1, para a página
// com as telas de antes, que o lê e grava, não perder a conexão com ele.
const VERSAO_DO_BANCO = 2
const VERSAO_DO_APARELHO = 1
const COPIA = 'copia'
/** As mudanças que esperam a rede, na ordem em que foram feitas, e as que o servidor recusou (src/guarda/fila.ts):
 * no banco da pessoa, ao lado da cópia. */
export const FILA = 'fila'
export const RECUSADAS = 'recusadas'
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
  const versao = nome === APARELHO ? VERSAO_DO_APARELHO : VERSAO_DO_BANCO
  const banco = openDB(nome, versao, {
    upgrade(db, antes) {
      if (antes < 1) db.createObjectStore(COPIA)
      // A chave que o banco dá a cada entrada cresce: é ela que guarda a ordem.
      if (antes < 2 && versao >= 2) {
        db.createObjectStore(FILA, { autoIncrement: true })
        db.createObjectStore(RECUSADAS, { autoIncrement: true }).createIndex('op_id', 'op_id', { unique: true })
      }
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
// na primeira gravação, da cópia ou da fila, e ninguém espera a resposta: recusado, ou num navegador sem isso, o
// guardado vale enquanto o navegador não o apagar.
export function pedirParaManter(): void {
  if (pediuParaManter) return
  pediuParaManter = true
  navigator.storage?.persist?.().catch(() => undefined)
}

// O banco só é aberto na primeira leitura ou gravação: é ali que quem chama vê um navegador que recusa o IndexedDB.
function guardaEm(nome: string): Guarda {
  return {
    async gravar<T>(chave: string, versao: number, valor: T, lidaEm = new Date().toISOString()): Promise<void> {
      pedirParaManter()
      const guardado: Guardado = { versao, valor, lidaEm }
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

const bancoDaPessoa = (pessoaId: string) => `ninho-pessoa-${pessoaId}`

/** A guarda de uma pessoa neste aparelho: um banco IndexedDB só dela. */
export const guardaDe = (pessoaId: string): Guarda => guardaEm(bancoDaPessoa(pessoaId))

/** O banco de uma pessoa, para a fila dela (src/guarda/fila.ts), que mora nele. */
export const abrirBancoDe = (pessoaId: string): Promise<IDBPDatabase> => abrir(bancoDaPessoa(pessoaId))

/** Quem entrou por último neste aparelho, ou null: ninguém entrou ainda, ou quem entrou saiu. */
export async function quemEntrouPorUltimo(): Promise<Eu | null> {
  const lido = await guardaEm(APARELHO).ler<Eu | null>(QUEM_ENTROU, VERSAO_DE_EU)
  return lido?.valor ?? null
}

/** Guarda no aparelho quem entrou, ou null quando a pessoa saiu. */
export async function lembrarQuemEntrou(eu: Eu | null): Promise<void> {
  await guardaEm(APARELHO).gravar(QUEM_ENTROU, VERSAO_DE_EU, eu)
}
