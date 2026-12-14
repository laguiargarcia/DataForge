// Cliente das rotas das listas de compras (ninho/lista/rotas.py). Como em finanças, a página vem do
// mesmo servidor, com a sessão de quem entrou num cookie que o navegador manda em cada pedido daqui.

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
  categoria: string | null
}

/** Um item que a lista `lista_id` comprou e limpou (o histórico): a grafia e a hora da última compra
 * e quantas vezes foi comprado. */
export type Comprado = { lista_id: string; texto: string; comprado_em: string; vezes: number }

/** Uma lista de compras: de todos da casa, sem dono. */
export type Lista = ListaBase

/** Os corredores de um mercado, na ordem em que a lista os mostra (CORREDORES de ninho/lista/itens.py). */
export const CORREDORES: readonly string[] = [
  'Hortifrúti', 'Padaria', 'Carnes', 'Frios e laticínios', 'Mercearia', 'Bebidas', 'Congelados', 'Limpeza', 'Higiene',
]

/** O tamanho máximo do texto de um item (LIMITE em ninho/lista/itens.py). */
export const LIMITE = 200

/** Os ícones para escolher numa lista de compras (as cores são CORES de src/listas.tsx). */
export const ICONES = ['🛒', '📦', '💊', '🧴', '🏠', '🐾', '🎉', '🛠️', '👕', '🎁'] as const

const pedir = <T>(metodo: string, caminho: string, corpo?: unknown) =>
  pedirAoServidor<T>(metodo, `api/lista/${caminho}`, corpo)

/** As listas, na ordem do servidor. */
export const lerListas = () => pedir<{ listas: Lista[] }>('GET', 'listas').then(c => c.listas)
export const criarLista = (lista: Aparencia) => pedir<Lista>('POST', 'listas', lista)
export const editarLista = (id: string, mudancas: Partial<Aparencia> & Marcas) =>
  pedir<Lista>('PATCH', `listas/${segmento(id)}`, mudancas)
/** Só uma lista vazia se apaga: com itens, o servidor recusa. */
export const apagarLista = (id: string) => pedir<void>('DELETE', `listas/${segmento(id)}`)

/** Os itens de todas as listas: os que faltam primeiro (mais novos em cima), depois os comprados. */
export const lerItens = () => pedir<{ itens: Item[] }>('GET', 'itens').then(c => c.itens)
export const adicionar = (texto: string, lista_id: string) => pedir<Item>('POST', 'itens', { texto, lista_id })
export const marcar = (id: string, comprado: boolean) => pedir<Item>('PATCH', `itens/${segmento(id)}`, { comprado })
/** Põe o item num corredor de CORREDORES, ou em nenhum (null). */
export const categorizar = (id: string, categoria: string | null) => pedir<Item>('PATCH', `itens/${segmento(id)}`, { categoria })
export const apagar = (id: string) => pedir<void>('DELETE', `itens/${segmento(id)}`)
/** Leva os comprados da lista <lista_id> ao histórico; responde os ids deles, para desfazer. */
export const limparComprados = (lista_id: string) =>
  pedir<{ limpos: string[] }>('POST', 'limpar-comprados', { lista_id }).then(c => c.limpos)
export const desfazerLimpeza = (ids: readonly string[]) => pedir<{ devolvidos: number }>('POST', 'desfazer-limpeza', { ids })
/** O histórico de todas as listas: cada item uma vez, o comprado por último primeiro. */
/** Muda com qualquer mudança nas listas e nos itens: a tela relê só quando ele mudou (df-7xeyb). */
export const lerCarimbo = () => pedir<{ carimbo: string }>('GET', 'carimbo').then(c => c.carimbo)
export const lerHistorico = () => pedir<{ itens: Comprado[] }>('GET', 'historico').then(c => c.itens)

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

/** <itens> por corredor, na ordem de CORREDORES, e os sem corredor (ou de um que a tela não conhece) no
 * fim, com `corredor` null; só os grupos com itens, cada um na ordem em que veio. */
export function porCorredor(itens: readonly Item[]): { corredor: string | null; itens: Item[] }[] {
  const de = (i: Item) => (i.categoria !== null && CORREDORES.includes(i.categoria) ? i.categoria : null)
  return [...CORREDORES, null].map(corredor => ({ corredor, itens: itens.filter(i => de(i) === corredor) })).filter(g => g.itens.length > 0)
}

/** O índice: as fixadas no alto, depois as outras, e as arquivadas à parte, no fim; na ordem do servidor. */
export function indice(listas: readonly Lista[]): { fixadas: Lista[]; outras: Lista[]; arquivadas: Lista[] } {
  const ativas = listas.filter(l => !l.arquivada)
  return { fixadas: ativas.filter(l => l.fixada), outras: ativas.filter(l => !l.fixada), arquivadas: listas.filter(l => l.arquivada) }
}
