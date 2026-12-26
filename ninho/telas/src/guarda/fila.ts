// A fila: cada mudança feita sem rede fica guardada no aparelho, no banco da pessoa (src/guarda/copia.ts), e vai ao
// servidor quando a rede volta, na ordem em que foi feita, uma de cada vez
// (docs/architecture-v2/mobile-client.md, "The queue"). Cada uma leva um op_id feito aqui: mandada de novo, porque
// a resposta se perdeu, o servidor a aplica uma vez só. A que o servidor recusa sai da fila para a lista das
// recusadas, que a pessoa vê: nenhuma mudança some sem ela saber.

import type { IDBPDatabase } from 'idb'
import { lerEuOuNinguem, type Eu } from '../eu'
import { ErroPedido, pedir, semResposta } from '../pedido'
import { abrirBancoDe, FILA, pedirParaManter, RECUSADAS } from './copia'

/** O que uma tela põe na fila. A `rota` é a que o `pedir` recebe ("api/lista/itens/abc"), e a `descricao` é a frase
 * que a pessoa lê na lista das recusadas ("Marcar Leite como comprado"). */
export type Mudanca = { metodo: string; rota: string; corpo?: object; descricao: string }

/** Uma mudança na fila: quem a fez e quando (um instante ISO, pelo relógio do aparelho). */
export type Pendente = Mudanca & { op_id: string; pessoa: string; feitaEm: string }

/** Uma mudança que o servidor recusou, com o status e o motivo que ele deu. */
export type Recusada = Pendente & { status: number; mensagem: string }

/** Quanto (ms) se espera a resposta de uma mudança da fila: um servidor mudo não a prende, e ela vai de novo
 * depois, com o mesmo op_id. */
const PRAZO = 15_000

/** Um UUID sem os traços, como o servidor dá aos itens. Não por randomUUID, que o navegador só dá a uma página
 * https: por http nada se mudaria. */
export const novoId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('')

const ouvintes = new Set<() => void>()

/** Avisa quando a fila ou as recusadas mudam nesta página; devolve como parar de ouvir. */
export function aoMudarAFila(ouvinte: () => void): () => void {
  ouvintes.add(ouvinte)
  return () => {
    ouvintes.delete(ouvinte)
  }
}

function avisar(): void {
  for (const ouvinte of ouvintes) ouvinte()
}

// O envio de quem está dentro (ligarEnvio): cada mudança posta na fila o pede.
let pedirEnvio: (() => void) | null = null

/** Guarda a mudança na fila da pessoa e pede um envio. O op_id de uma criação é o id que o item leva no corpo,
 * feito no aparelho; o das outras é novo. */
export async function enfileirar(pessoaId: string, mudanca: Mudanca): Promise<void> {
  const doCorpo = mudanca.metodo === 'POST' ? (mudanca.corpo as { id?: unknown } | undefined)?.id : undefined
  const entrada: Pendente = {
    ...mudanca, op_id: typeof doCorpo === 'string' ? doCorpo : novoId(), pessoa: pessoaId, feitaEm: new Date().toISOString(),
  }
  pedirParaManter()   // a fila é o que não dá para ler de novo do servidor
  const banco = await abrirBancoDe(pessoaId)
  await banco.add(FILA, entrada)
  avisar()
  pedirEnvio?.()
}

/** As mudanças da pessoa que esperam a rede, na ordem em que foram feitas. */
export async function pendentes(pessoaId: string): Promise<Pendente[]> {
  const banco = await abrirBancoDe(pessoaId)
  return banco.getAll(FILA) as Promise<Pendente[]>
}

/** As mudanças da pessoa que o servidor recusou, na ordem em que foram recusadas. */
export async function recusadas(pessoaId: string): Promise<Recusada[]> {
  const banco = await abrirBancoDe(pessoaId)
  return banco.getAll(RECUSADAS) as Promise<Recusada[]>
}

/** Tira uma recusada da lista: a pessoa já viu. */
export async function dispensar(pessoaId: string, op_id: string): Promise<void> {
  const banco = await abrirBancoDe(pessoaId)
  const chave = await banco.getKeyFromIndex(RECUSADAS, 'op_id', op_id)
  if (chave === undefined) return
  await banco.delete(RECUSADAS, chave)
  avisar()
}

type Recusa = { status: number; mensagem: string }

// Manda uma mudança, com o op_id como /api/calendario já o recebe: no corpo, e na query do DELETE, que não leva
// corpo. Devolve 'feita', a recusa do servidor, ou 'parar': ficou sem resposta (sem rede, o prazo, um 5xx) ou
// a sessão acabou (401, que o `pedir` já avisa à casca), e a mudança fica na fila.
async function mandar({ metodo, rota, corpo, op_id }: Pendente): Promise<'feita' | 'parar' | Recusa> {
  try {
    if (metodo === 'DELETE') await pedir('DELETE', `${rota}${rota.includes('?') ? '&' : '?'}op_id=${op_id}`, undefined, PRAZO)
    else await pedir(metodo, rota, { ...corpo, op_id }, PRAZO)
    return 'feita'
  } catch (e) {
    if (!(e instanceof ErroPedido) || e.status === 401 || semResposta(e)) return 'parar'
    // Apagar o que já não existe é o que a pessoa queria.
    if (metodo === 'DELETE' && e.status === 404) return 'feita'
    return { status: e.status, mensagem: e.message }
  }
}

// A mudança mais antiga da fila, com a chave que o banco lhe deu.
async function aMaisAntiga(banco: IDBPDatabase): Promise<{ chave: IDBValidKey; entrada: Pendente } | null> {
  const cursor = await banco.transaction(FILA).store.openCursor()
  return cursor ? { chave: cursor.key, entrada: cursor.value as Pendente } : null
}

// Tira a mudança da fila; a recusada vai para a lista das recusadas, uma vez só: outra aba pode ter mandado a mesma
// e ouvido a mesma recusa.
async function tirar(banco: IDBPDatabase, chave: IDBValidKey, recusada: Recusada | null): Promise<void> {
  const troca = banco.transaction([FILA, RECUSADAS], 'readwrite')
  const recusadas = troca.objectStore(RECUSADAS)
  await troca.objectStore(FILA).delete(chave)
  if (recusada && (await recusadas.index('op_id').getKey(recusada.op_id)) === undefined) await recusadas.add(recusada)
  await troca.done
}

// Manda as mudanças de `eu`, da mais antiga à mais nova, e para na primeira que fica sem resposta.
async function enviarAsDe(eu: Eu): Promise<void> {
  const banco = await abrirBancoDe(eu.id)
  for (let proxima = await aMaisAntiga(banco); proxima; proxima = await aMaisAntiga(banco)) {
    // Quem o servidor vê é o cookie, que é do navegador inteiro: outra aba pode ter trocado de pessoa, também no
    // meio de um envio, e a fila de uma pessoa só sai na sessão dela. Por isso a pergunta vai antes de cada mudança.
    const naSessao = await lerEuOuNinguem().catch(() => null)
    if (naSessao?.id !== eu.id) return
    const fim = await mandar(proxima.entrada)
    if (fim === 'parar') return
    await tirar(banco, proxima.chave, fim === 'feita' ? null : { ...proxima.entrada, ...fim })
    avisar()
  }
}

// Um envio por vez nesta página: o pedido que chega com um em curso espera por ele e faz mais uma passada.
let emCurso: Promise<void> | null = null
let maisUma: Eu | null = null

async function passadas(eu: Eu): Promise<void> {
  let quem: Eu | null = eu
  while (quem) {
    maisUma = null
    await enviarAsDe(quem)
    quem = maisUma
  }
}

/** Manda ao servidor as mudanças de `eu` que esperam na fila, em ordem, uma de cada vez. Sem resposta, ou num 401,
 * para e a mudança fica; a que o servidor recusa (403, 404, 409, 422 ou outra recusa) vai para as recusadas e o
 * envio segue; apagar o que já não existe (um DELETE respondido 404) conta como feito. Antes de cada mudança
 * pergunta quem está na sessão do servidor, e não manda nada quando é outra pessoa. */
export function enviar(eu: Eu): Promise<void> {
  if (emCurso) {
    maisUma = eu
    return emCurso
  }
  emCurso = passadas(eu).finally(() => {
    emCurso = null
  })
  return emCurso
}

/** Liga o envio da fila de quem entrou: ao abrir, quando o app volta à frente, quando a rede volta e depois de cada
 * mudança posta na fila. Com o app fechado nada é enviado. Devolve como desligar (a pessoa saiu). */
export function ligarEnvio(eu: Eu): () => void {
  const mandarAFila = () => {
    enviar(eu).catch(() => undefined)
  }
  const aoVoltarAFrente = () => {
    if (document.visibilityState === 'visible') mandarAFila()
  }
  pedirEnvio = mandarAFila
  globalThis.addEventListener('online', mandarAFila)
  document.addEventListener('visibilitychange', aoVoltarAFrente)
  mandarAFila()
  return () => {
    if (pedirEnvio === mandarAFila) pedirEnvio = null
    globalThis.removeEventListener('online', mandarAFila)
    document.removeEventListener('visibilitychange', aoVoltarAFrente)
  }
}
