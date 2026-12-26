// Cliente das rotas das listas de compras (ninho/lista/rotas.py). Como em finanças, a página vem do
// mesmo servidor, com a sessão de quem entrou num cookie que o navegador manda em cada pedido daqui.

import type { Mudanca } from '../guarda/fila'
import { pedir as pedirAoServidor, segmento } from '../pedido'
import type { Aparencia, ListaBase, Marcas } from '../listas'

/** Um item, como ninho/lista/itens.py o devolve (horas em ISO, UTC): mora na lista `lista_id`. */
export type Item = {
  id: string
  texto: string
  comprado: boolean
  adicionado_por: string
  criado_em: string
  comprado_em: string | null
  lista_id: string
}

/** Um item que a lista `lista_id` comprou e limpou (o histórico): a grafia e a hora da última compra
 * e quantas vezes foi comprado. */
export type Comprado = { lista_id: string; texto: string; comprado_em: string; vezes: number }

/** Uma lista de compras: de todos da casa, sem dono. */
export type Lista = ListaBase

/** Onde cada recurso de /api/lista fica na cópia local de quem entrou (src/guarda/leitura.ts). A chave é do recurso:
 * o índice e a tela de uma lista leem os mesmos, e um vê o que a outra guardou. */
export const PARTES = {
  listas: { chave: 'lista/listas', versao: 1 },
  itens: { chave: 'lista/itens', versao: 1 },
  historico: { chave: 'lista/historico', versao: 1 },
} as const

/** O tamanho máximo do texto de um item (LIMITE em ninho/lista/itens.py). */
export const LIMITE = 200

/** Os ícones para escolher numa lista de compras (as cores são CORES de src/listas.tsx). */
export const ICONES = ['🛒', '📦', '💊', '🧴', '🏠', '🐾', '🎉', '🛠️', '👕', '🎁'] as const

const pedir = <T>(metodo: string, caminho: string, corpo?: unknown) =>
  pedirAoServidor<T>(metodo, `api/lista/${caminho}`, corpo)

/** As listas, na ordem do servidor. */
export const lerListas = () => pedir<{ listas: Lista[] }>('GET', 'listas').then(c => c.listas)
/** Os itens de todas as listas: os que faltam primeiro (mais novos em cima), depois os comprados. */
export const lerItens = () => pedir<{ itens: Item[] }>('GET', 'itens').then(c => c.itens)

// As mudanças nas listas e nos itens, como a fila as guarda (src/guarda/fila.ts): o índice e a tela de uma lista põem
// cada uma na fila, que a manda quando há rede. A `descricao` é o que a pessoa lê se o servidor recusar a mudança.
const mudanca = (metodo: string, caminho: string, descricao: string, corpo?: object): Mudanca =>
  ({ metodo, rota: `api/lista/${caminho}`, corpo, descricao })

/** Leva já ao servidor uma mudança, sem a fila: é o que faz o navegador que não guarda (src/guarda/leitura.ts). */
export const mandar = <T = unknown>(feita: Mudanca) => pedirAoServidor<T>(feita.metodo, feita.rota, feita.corpo)

/** A lista nova, com o id feito no aparelho: mandada de novo, o servidor não a cria duas vezes. */
export const criarLista = (lista: Lista) =>
  mudanca('POST', 'listas', `Criar a lista ${lista.nome}`, { id: lista.id, nome: lista.nome, icone: lista.icone, cor: lista.cor })

// Fixar e arquivar vão sozinhos, cada um no seu toque; o resto é a edição do nome, do ícone e da cor.
function oQueMuda(mudancas: Partial<Aparencia> & Marcas): string {
  if (mudancas.fixada !== undefined) return mudancas.fixada ? 'Fixar' : 'Desafixar'
  if (mudancas.arquivada !== undefined) return mudancas.arquivada ? 'Arquivar' : 'Desarquivar'
  return mudancas.nome === undefined ? 'Editar' : `Chamar de ${mudancas.nome}`
}
/** Muda da lista só o que <mudancas> traz: o que a outra pessoa mudou dela fica. */
export const editarLista = (lista: Lista, mudancas: Partial<Aparencia> & Marcas) =>
  mudanca('PATCH', `listas/${segmento(lista.id)}`, `${oQueMuda(mudancas)} a lista ${lista.nome}`, mudancas)
/** Só uma lista vazia se apaga: com itens, o servidor recusa. */
export const apagarLista = (lista: Lista) => mudanca('DELETE', `listas/${segmento(lista.id)}`, `Apagar a lista ${lista.nome}`)
/** As listas com a <id> já mudada, e sem ela: o que a tela mostra no toque e a cópia guarda. */
export const comLista = (id: string, mudancas: Partial<Aparencia> & Marcas) => (listas: readonly Lista[]): Lista[] =>
  listas.map(l => (l.id === id ? { ...l, ...mudancas } : l))
export const semLista = (id: string) => (listas: readonly Lista[]): Lista[] => listas.filter(l => l.id !== id)

// O `alterar` de `useDados` (src/dados.ts) de uma tela que tem as listas no que lê: o índice e a tela de uma lista.
type Alterar<D> = (acao: () => Promise<unknown>, antes?: (valor: D) => D, naFila?: Mudanca, depois?: () => void) => void

/** Faz uma mudança nas listas pelo `alterar` da tela: <antes> a mostra no toque e a refaz na cópia, e ela vai para
 * a fila, ou direto ao servidor onde nada é guardado. <depois> é o que a tela faz quando ela está feita (fechar o
 * formulário, voltar ao índice). */
export function mudarListas<D extends { listas: Lista[] }>(alterar: Alterar<D>, feita: Mudanca, antes: (listas: Lista[]) => Lista[], depois?: () => void) {
  alterar(() => mandar(feita), v => ({ ...v, listas: antes(v.listas) }), feita, depois)
}

/** O item novo na lista dele, com o id feito no aparelho: mandado de novo, o servidor não o põe duas vezes. */
export const adicionar = (item: Item) =>
  mudanca('POST', 'itens', `Acrescentar ${item.texto}`, { id: item.id, texto: item.texto, lista_id: item.lista_id })
export const marcar = (item: Item, comprado: boolean) =>
  mudanca('PATCH', `itens/${segmento(item.id)}`, comprado ? `Marcar ${item.texto} como comprado` : `Desmarcar ${item.texto}`, { comprado })
export const apagar = (item: Item) => mudanca('DELETE', `itens/${segmento(item.id)}`, `Apagar ${item.texto}`)
/** Leva ao histórico, dos comprados da lista, só os <ids>: os que a pessoa via, e não os que estiverem comprados
 * quando a mudança chegar. O servidor responde `limpos`, os ids que foram. */
export const limparComprados = (lista: Lista, ids: readonly string[]) =>
  mudanca('POST', 'limpar-comprados', `Limpar os comprados de ${lista.nome}`, { lista_id: lista.id, ids })
/** Devolve à lista, comprados, os itens <ids> que uma limpeza levou ao histórico. */
export const desfazerLimpeza = (lista: Lista, ids: readonly string[]) =>
  mudanca('POST', 'desfazer-limpeza', `Devolver a ${lista.nome} os comprados limpos`, { ids })
/** Muda com qualquer mudança nas listas e nos itens: a tela relê só quando ele mudou (df-7xeyb). */
export const lerCarimbo = () => pedir<{ carimbo: string }>('GET', 'carimbo').then(c => c.carimbo)
/** O histórico de todas as listas: cada item uma vez, o comprado por último primeiro. */
export const lerHistorico = () => pedir<{ itens: Comprado[] }>('GET', 'historico').then(c => c.itens)

/** O que as telas de Compras leem, cada parte um recurso de `PARTES`. */
export type Compras = { listas: Lista[]; itens: Item[]; historico: Comprado[] }
/** As três partes juntas, para o índice e para a tela de uma lista. O índice não mostra o histórico, mas o lê: a
 * tela de uma lista mostra a cópia inteira, e assim uma lista abre sem rede no aparelho que só abriu o índice. */
export const lerCompras = (): Promise<Compras> =>
  Promise.all([lerListas(), lerItens(), lerHistorico()]).then(([listas, itens, historico]) => ({ listas, itens, historico }))

/** O texto comparado sem acento nem caixa: "Açúcar" e "acucar" são o mesmo item. É a `chave` de
 * ninho/lista/itens.py, salvo letras fora do português (o casefold de lá faz de "ß" "ss"). */
export const chave = (texto: string) => texto.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()

/** O histórico da lista <lista_id> sem o que já está nela (<naLista>), na ordem do servidor. */
export function foraDaLista(historico: readonly Comprado[], lista_id: string, naLista: readonly Item[]): Comprado[] {
  const dentro = new Set(naLista.map(i => chave(i.texto)))
  return historico.filter(c => c.lista_id === lista_id && !dentro.has(chave(c.texto)))
}

/** Até <limite> de <comprados> que contêm <digitado> (sem acento nem caixa; vazio, todos), os mais
 * comprados primeiro e, entre iguais, o comprado por último. */
export function sugerir(comprados: readonly Comprado[], digitado: string, limite: number): Comprado[] {
  const busca = chave(digitado.trim())
  return comprados.filter(c => chave(c.texto).includes(busca)).sort((a, b) => b.vezes - a.vezes).slice(0, limite)
}

/** Os itens da lista <lista_id> em duas partes, na ordem em que vieram: os que faltam comprar e os comprados. */
export function separar(itens: readonly Item[], lista_id: string): { faltam: Item[]; comprados: Item[] } {
  const da = itens.filter(i => i.lista_id === lista_id)
  return { faltam: da.filter(i => !i.comprado), comprados: da.filter(i => i.comprado) }
}

/** Os itens na ordem em que o servidor os dá (ninho/lista/itens.py, `listar`): os que faltam, do mais novo ao mais
 * velho, e depois os comprados, do comprado por último ao primeiro. Com ela, a marca feita no toque deixa o item
 * onde a próxima leitura o deixará, e não onde ele estava. */
export function ordenar(itens: readonly Item[]): Item[] {
  const quando = (i: Item) => Date.parse((i.comprado ? i.comprado_em : null) ?? i.criado_em)
  return [...itens].sort((a, b) => Number(a.comprado) - Number(b.comprado) || quando(b) - quando(a))
}

/** O índice: as fixadas no alto, depois as outras, e as arquivadas à parte, no fim; na ordem do servidor. */
export function indice(listas: readonly Lista[]): { fixadas: Lista[]; outras: Lista[]; arquivadas: Lista[] } {
  const ativas = listas.filter(l => !l.arquivada)
  return { fixadas: ativas.filter(l => l.fixada), outras: ativas.filter(l => !l.fixada), arquivadas: listas.filter(l => l.arquivada) }
}
