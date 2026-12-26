// A leitura com cópia: o que uma tela lê do servidor fica na cópia local da pessoa (src/guarda/copia.ts), e é a
// cópia que ela mostra quando o servidor não responde e enquanto uma mudança dela espera na fila
// (src/guarda/fila.ts; docs/architecture-v2/mobile-client.md, "What each screen does without a network").

import { SemResposta, semResposta } from '../pedido'
import { guardaDe, type Guarda } from './copia'
import { aoMudarAFila, pendentes } from './fila'

/** Verdade quando este navegador guarda a cópia e a fila; falso, a tela só funciona com rede, como antes delas. */
export const podeGuardar = (): boolean => true

/** O que foi lido, de onde (`daCopia`: do aparelho, e não do servidor) e quando saiu do servidor (um instante ISO,
 * pelo relógio do aparelho). `erro`: o da leitura que ficou sem resposta, quando foi por isso que veio a cópia. */
export type Lida<T> = { valor: T; daCopia: boolean; lidaEm: string; erro?: unknown }

/** Quanto (ms) a leitura que tem cópia espera o servidor: um servidor mudo (a Tailscale desligada) cai na cópia em
 * segundos, e não quando o navegador desistir. */
export const PRAZO = 4000

function noPrazo<T>(resposta: Promise<T>): Promise<T> {
  let relogio: ReturnType<typeof setTimeout> | undefined
  const estouro = new Promise<never>((_, recusar) => {
    relogio = setTimeout(() => recusar(new SemResposta('o servidor não respondeu a tempo')), PRAZO)
  })
  return Promise.race([resposta, estouro]).finally(() => clearTimeout(relogio))
}

/** Lê do servidor com `ler` e grava o que veio na cópia, sob `chave`, com a `versao` da forma. Sem resposta do
 * servidor (sem rede, um 5xx, ou o PRAZO, que só vale para quem tem cópia), devolve a cópia; sem cópia, ou numa
 * recusa do servidor, lança o erro de `ler`. Um aparelho que não lê ou não grava a cópia é um aparelho sem cópia. */
export async function lerComCopia<T>(guarda: Guarda, chave: string, versao: number, ler: () => Promise<T>): Promise<Lida<T>> {
  // O pedido sai já, e a cópia é lida enquanto ele viaja; o erro dele é tratado abaixo.
  const doServidor = ler()
  void doServidor.catch(() => undefined)
  const guardada = await guarda.ler<T>(chave, versao).catch(() => undefined)
  let valor: T
  try {
    valor = await (guardada ? noPrazo(doServidor) : doServidor)
  } catch (e) {
    if (!guardada || !semResposta(e)) throw e
    return { valor: guardada.valor, daCopia: true, lidaEm: guardada.lidaEm, erro: e }
  }
  const lidaEm = new Date().toISOString()
  await guarda.gravar(chave, versao, valor, lidaEm).catch(() => undefined)
  return { valor, daCopia: false, lidaEm }
}

/** Onde uma parte do que a tela lê fica na cópia: a chave do recurso do servidor ('lista/itens') e a versão da forma
 * dele. A chave é do recurso, não da tela: duas telas que leem o mesmo recurso dão a mesma chave e a mesma versão,
 * e uma vê o que a outra guardou. */
export type Parte = { chave: string; versao: number }

/** O que uma tela diz para ter cópia: de quem é (o id da pessoa) e, para cada parte do valor que ela lê, o recurso
 * do servidor. Cada parte é um recurso inteiro (todos os itens, e a tela filtra os da sua lista), nunca um pedaço. */
export type Copia<T> = { pessoa: string; partes: { readonly [P in keyof T]: Parte } }

const nomes = <T>(copia: Copia<T>) => Object.keys(copia.partes) as (keyof T & string)[]

// O valor da tela, das suas partes; ele é tão velho quanto a parte mais velha.
function juntar<T>(copia: Copia<T>, partes: readonly Lida<unknown>[]): Lida<T> {
  return {
    valor: Object.fromEntries(nomes(copia).map((nome, i) => [nome, partes[i].valor])) as T,
    daCopia: partes.some(parte => parte.daCopia),
    lidaEm: partes.reduce((maisVelha, parte) => (parte.lidaEm < maisVelha ? parte.lidaEm : maisVelha), partes[0].lidaEm),
    erro: partes.find(parte => parte.erro !== undefined)?.erro,
  }
}

// As partes da tela como a cópia as tem, na ordem de `nomes`; undefined quando falta alguma.
async function partesDaCopia<T>(copia: Copia<T>): Promise<Lida<unknown>[] | undefined> {
  const guarda = guardaDe(copia.pessoa)
  const partes = await Promise.all(nomes(copia).map(nome =>
    guarda.ler<unknown>(copia.partes[nome].chave, copia.partes[nome].versao).catch(() => undefined)))
  const guardadas = partes.filter(parte => parte !== undefined)
  if (guardadas.length < partes.length) return undefined
  return guardadas.map(parte => ({ ...parte, daCopia: true }))
}

// O valor da tela só da cópia; undefined quando falta alguma parte.
async function soDaCopia<T>(copia: Copia<T>): Promise<Lida<T> | undefined> {
  const partes = await partesDaCopia(copia)
  return partes && juntar<T>(copia, partes)
}

// Uma fila que não se lê é uma fila vazia: a tela segue com o servidor.
const temPendente = (pessoa: string) => pendentes(pessoa).then(fila => fila.length > 0, () => false)

// Quantas vezes, nesta página, a fila mudou ou uma mudança que foi direto ao servidor voltou dele: a resposta de um
// pedido que saiu antes pode não ter a mudança, mesmo com ela já enviada e a fila vazia de novo.
let mexidas = 0
aoMudarAFila(() => {
  mexidas += 1
})

// As mudanças que foram direto ao servidor e ainda não voltaram: a resposta de uma leitura que chega com uma delas
// no caminho pode tê-la ou não.
let noCaminho = 0

// A resposta do servidor cruzou com uma mudança da pessoa (na fila, ou direto ao servidor): pode não ter a mudança.
const VELHA = new Error('uma mudança cruzou com a leitura')

/** Lê o valor de uma tela com cópia: do servidor, com `ler`, gravando cada parte na cópia (lerComCopia). Enquanto
 * a pessoa tem uma mudança na fila, devolve a cópia e não grava nela o que vem do servidor: a cópia tem o resultado
 * da mudança, o servidor ainda não, e depois de a página recarregar não há como refazer a mudança por cima. Também
 * não grava a resposta que cruzou com uma mudança da pessoa (mudarPartes, mudarDireto): devolve a cópia. */
export async function lerPartes<T>(copia: Copia<T>, ler: () => Promise<T>): Promise<Lida<T>> {
  // Com mudança na fila e sem a cópia inteira para mostrar: o que o servidor tem, sem gravar.
  const semGravar = async (): Promise<Lida<T>> => ({ valor: await ler(), daCopia: false, lidaEm: new Date().toISOString() })
  if (await temPendente(copia.pessoa)) return (await soDaCopia(copia)) ?? semGravar()
  const guarda = guardaDe(copia.pessoa)
  // Um pedido só para todas as partes. A mudança pode ter entrado na fila, e até saído dela, com ele no caminho.
  const aoSair = mexidas
  const tudo = ler().then(async valor => {
    if (mexidas !== aoSair || noCaminho > 0 || await temPendente(copia.pessoa)) throw VELHA
    return valor
  })
  try {
    return juntar(copia, await Promise.all(nomes(copia).map(nome =>
      lerComCopia(guarda, copia.partes[nome].chave, copia.partes[nome].versao, () => tudo.then(valor => valor[nome])))))
  } catch (e) {
    if (e !== VELHA) throw e
    return (await soDaCopia(copia)) ?? semGravar()
  }
}

// Uma mudança de cada vez na cópia: duas que lessem antes de a outra gravar perderiam uma.
let vez: Promise<unknown> = Promise.resolve()

/** Refaz na cópia, com `mudar`, uma mudança da pessoa que entrou na fila ou que o servidor aceitou: grava cada parte
 * que ela trocou, com a hora de leitura que a parte tinha, porque o dado não é mais novo que aquela leitura. Parte
 * do que a cópia tem, e não do que a tela mostra: a tela pode ter uma mudança que o servidor ainda vai recusar, e a
 * cópia pode ter a que outra janela pôs na fila. Sem a cópia inteira não há sobre o que refazer. */
export function mudarPartes<T>(copia: Copia<T>, mudar: (valor: T) => T): Promise<void> {
  const feita = vez.then(async () => {
    const partes = await partesDaCopia(copia)
    if (!partes) return
    const guarda = guardaDe(copia.pessoa)
    const antes = juntar<T>(copia, partes).valor
    const depois = mudar(antes)
    await Promise.all(nomes(copia).map((nome, i) => {
      if (depois[nome] === antes[nome]) return undefined
      return guarda.gravar(copia.partes[nome].chave, copia.partes[nome].versao, depois[nome], partes[i].lidaEm)
    }))
  })
  vez = feita.catch(() => undefined)
  return feita
}

/** Leva ao servidor, com `acao`, uma mudança que não passa pela fila; aceita, refaz-a na cópia com `mudar` (quando
 * a tela o dá), para a leitura seguinte que cair na cópia não a perder. Falha com o erro de `acao`; a cópia que não
 * grava não é falha da mudança. */
export async function mudarDireto<T>(copia: Copia<T>, acao: () => Promise<unknown>, mudar?: (valor: T) => T): Promise<void> {
  noCaminho += 1
  try {
    await acao()
    if (mudar) await mudarPartes(copia, mudar).catch(() => undefined)
  } finally {
    noCaminho -= 1
    mexidas += 1
  }
}
