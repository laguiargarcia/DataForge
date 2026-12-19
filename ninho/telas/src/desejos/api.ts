// Cliente das rotas das listas e dos desejos (ninho/desejos/rotas.py) e das pessoas da casa
// (/api/pessoas, ninho/servidor/app.py), e as contas da tela de uma lista.

import { pedir as pedirAoServidor, segmento } from '../pedido'
import type { Pessoa } from '../pessoas'

// O painel do admin ainda lê as pessoas por aqui (src/admin/api.ts); as outras telas, de src/pessoas.ts.
export { lerPessoas, type Pessoa } from '../pessoas'

/** Uma anotação: `link` diz se o texto inteiro é um endereço http ou https (o servidor decide). */
export type Anotacao = { id: string; texto: string; link: boolean }

/** A marca "vou dar" de um desejo, como quem não é o dono a vê: o nome de quem vai dar, se é quem
 * pediu e se já deu (o segundo passo, "dei"). */
export type Presente = { de: string; meu: boolean; dado: boolean }

/** Um desejo, como ninho/desejos/desejos.py o devolve (horas em ISO, UTC): mora na lista `lista_id`.
 * `presente` é null para o dono sempre: o servidor decide o segredo. */
export type Desejo = {
  id: string
  titulo: string
  lista_id: string
  adicionado_por: string
  realizado: boolean
  realizado_em: string | null
  criado_em: string
  anotacoes: Anotacao[]
  presente: Presente | null
  /** null sem prioridade, e sempre numa lista simples (o servidor guarda a de antes e não a manda). */
  prioridade: Prioridade | null
}

/** A prioridade de um desejo numa lista de desejos (df-j8t5v): 1 "Em dúvida", 2 "Seria bom", 3 "Quero muito". */
export type Prioridade = 1 | 2 | 3

/** Cada prioridade com o seu rótulo e o seu ícone (estrelas: quantas, tanto quer), da maior para a menor:
 * a marca nunca é só cor. */
export const PRIORIDADES: readonly { valor: Prioridade; rotulo: string; icone: string }[] = [
  { valor: 3, rotulo: 'Quero muito', icone: '★★★' },
  { valor: 2, rotulo: 'Seria bom', icone: '★★' },
  { valor: 1, rotulo: 'Em dúvida', icone: '★' },
]

export type Edicao = { titulo?: string; lista_id?: string; realizado?: boolean; prioridade?: Prioridade | null }

/** Uma lista, como o servidor a manda a quem a vê (uma lista escondida de alguém nunca chega a essa
 * pessoa). `dono` é o id de uma pessoa, ou null para os dois; `escondida_de`, o de quem não a vê. */
export type Lista = {
  id: string
  nome: string
  icone: string
  cor: string
  tipo: 'desejos' | 'simples'
  dono: string | null
  escondida_de: string | null
  fixada: boolean
  arquivada: boolean
}

/** Uma lista nova: o dono não muda depois. */
export type NovaLista = Pick<Lista, 'nome' | 'icone' | 'cor' | 'tipo' | 'dono'> &
  Partial<Pick<Lista, 'escondida_de' | 'fixada' | 'arquivada'>>
export type EdicaoLista = Partial<Pick<Lista, 'nome' | 'icone' | 'cor' | 'tipo' | 'escondida_de' | 'fixada' | 'arquivada'>>

/** Os limites de ninho/desejos/desejos.py: título, anotação e anotações por desejo (o do nome de
 * lista é LIMITE_NOME de src/listas.tsx). */
export const LIMITE_TITULO = 200
export const LIMITE_ANOTACAO = 2000
export const LIMITE_ANOTACOES = 50

const pedir = <T>(metodo: string, caminho: string, corpo?: unknown) =>
  pedirAoServidor<T>(metodo, `api/desejos${caminho}`, corpo)

/** As listas que quem entrou vê, na ordem do servidor. */
export const lerListas = () => pedir<{ listas: Lista[] }>('GET', '/listas').then(c => c.listas)
export const criarLista = (lista: NovaLista) => pedir<Lista>('POST', '/listas', lista)
export const editarLista = (id: string, mudancas: EdicaoLista) => pedir<Lista>('PATCH', `/listas/${segmento(id)}`, mudancas)
/** Só uma lista vazia se apaga: com itens, o servidor recusa. */
export const apagarLista = (id: string) => pedir<void>('DELETE', `/listas/${segmento(id)}`)

/** Os desejos da <lista>, ou de todas as que quem entrou vê: os não realizados primeiro (mais novos
 * em cima), depois os realizados. */
export const lerDesejos = (lista?: string) =>
  pedir<{ desejos: Desejo[] }>('GET', lista === undefined ? '' : `?${new URLSearchParams({ lista })}`).then(c => c.desejos)
export const adicionar = (titulo: string, lista_id: string) => pedir<Desejo>('POST', '', { titulo, lista_id })
export const editar = (id: string, mudancas: Edicao) => pedir<Desejo>('PATCH', `/${segmento(id)}`, mudancas)
export const apagar = (id: string) => pedir<void>('DELETE', `/${segmento(id)}`)
/** O que o campo do link manda: o endereço sem espaços nas pontas, com "https://" quando veio sem http(s); vazio
 * quando tem espaço no meio (o servidor não o teria por link). */
export function comoLink(texto: string): string {
  const limpo = texto.trim()
  if (!limpo || /\s/.test(limpo)) return ''
  return /^https?:\/\//i.test(limpo) ? limpo : `https://${limpo}`
}

/** Quantos caracteres de um link a tela mostra: o endereço inteiro fica no href. */
export const LIMITE_LINK_VISTO = 40

/** O texto que a tela mostra de um link: sem "https://" nem "www.", e cortado com "…" passado o limite. */
export function linkCurto(link: string): string {
  const sem = link.replace(/^https?:\/\//i, '').replace(/^www\./i, '')
  return sem.length > LIMITE_LINK_VISTO ? `${sem.slice(0, LIMITE_LINK_VISTO - 1)}…` : sem
}

export const anotar = (id: string, texto: string) => pedir<Desejo>('POST', `/${segmento(id)}/anotacoes`, { texto })
export const desanotar = (id: string, anotacao: string) =>
  pedir<void>('DELETE', `/${segmento(id)}/anotacoes/${segmento(anotacao)}`)
/** "Vou dar este": responde o desejo com a marca de quem pediu. */
export const marcarPresente = (id: string) => pedir<Desejo>('PUT', `/${segmento(id)}/presente`)
/** "Não vou mais dar": só quem marcou desmarca. */
export const desmarcarPresente = (id: string) => pedir<void>('DELETE', `/${segmento(id)}/presente`)
/** "Dei" (o segundo passo da marca de quem pediu) e o caminho de volta a "vou dar": respondem o desejo. */
export const darPresente = (id: string) => pedir<Desejo>('PUT', `/${segmento(id)}/presente/dado`)
export const desfazerDado = (id: string) => pedir<Desejo>('DELETE', `/${segmento(id)}/presente/dado`)

/** Em que passo a marca está para <eu> num desejo da <lista>, onde o servidor aceitaria mexer nela:
 * 'livre' (a lista é de desejos de outra pessoa e ninguém marcou), 'vou-dar' ou 'dei' (a marca é de
 * <eu>), ou null (a lista é simples, dos dois ou de <eu>, ou outra pessoa já vai dar). */
export function passoDoPresente(desejo: Desejo, lista: Lista, eu: string): 'livre' | 'vou-dar' | 'dei' | null {
  if (lista.tipo !== 'desejos' || lista.dono === null || lista.dono === eu) return null
  if (desejo.presente === null) return 'livre'
  if (!desejo.presente.meu) return null
  return desejo.presente.dado ? 'dei' : 'vou-dar'
}

/** De quem é a lista, para mostrar: o nome do dono, ou "Nós dois"; vazio para quem não está mais na casa. */
export const donoDaLista = (lista: Lista, pessoas: readonly Pessoa[]) =>
  lista.dono === null ? 'Nós dois' : (pessoas.find(p => p.id === lista.dono)?.nome ?? '')

/** As listas para onde um desejo da <atual> pode ir, e a própria: as outras arquivadas ficam fora. */
export const destinos = (listas: readonly Lista[], atual: Lista) =>
  [atual, ...listas.filter(l => l.id !== atual.id && !l.arquivada)]

export type Grupo = { chave: string; rotulo: string; listas: Lista[] }

/** O índice: as fixadas no alto; depois um grupo por dono (cada pessoa, na ordem do servidor, os dois,
 * e as de quem não está mais na casa), só os que têm lista; as arquivadas à parte, no fim. Cada lista
 * aparece uma vez só, na ordem do servidor. */
export function indice(listas: readonly Lista[], pessoas: readonly Pessoa[]): { fixadas: Lista[]; grupos: Grupo[]; arquivadas: Lista[] } {
  const ativas = listas.filter(l => !l.arquivada)
  const soltas = ativas.filter(l => !l.fixada)
  const naCasa = new Set(pessoas.map(p => p.id))
  const grupos: Grupo[] = [
    ...pessoas.map(p => ({ chave: p.id, rotulo: `De ${p.nome}`, listas: soltas.filter(l => l.dono === p.id) })),
    { chave: 'dos-dois', rotulo: 'Dos dois', listas: soltas.filter(l => l.dono === null) },
    { chave: 'de-quem-saiu', rotulo: 'De quem saiu da casa', listas: soltas.filter(l => l.dono !== null && !naCasa.has(l.dono)) },
  ]
  return { fixadas: ativas.filter(l => l.fixada), grupos: grupos.filter(g => g.listas.length > 0), arquivadas: listas.filter(l => l.arquivada) }
}

/** Quantos itens a lista tem: em aberto e ao todo (só uma lista sem nenhum se apaga). */
export function contagem(desejos: readonly Desejo[], lista: string): { abertos: number; todos: number } {
  const da = desejos.filter(d => d.lista_id === lista)
  return { abertos: da.filter(d => !d.realizado).length, todos: da.length }
}

/** Um presente que <eu> marcou, com a lista onde o desejo mora. */
export type Promessa = { desejo: Desejo; lista: Lista }
export type PresentesPara = { chave: string; rotulo: string; promessas: Promessa[] }

/** "Meus presentes" (df-pgm5t): os desejos em que <eu> marcou "Vou dar este" ou "Dei", por pessoa (o
 * dono da lista, na ordem das pessoas; quem saiu da casa no fim), os que faltam dar antes dos dados, e
 * quantos faltam dar ao todo. Só chega aqui o que o servidor manda: a marca de outra pessoa não é minha,
 * e uma lista escondida de mim não vem. */
export function meusPresentes(desejos: readonly Desejo[], listas: readonly Lista[], pessoas: readonly Pessoa[]):
  { grupos: PresentesPara[]; faltam: number } {
  const porId = new Map(listas.map(l => [l.id, l]))
  const promessas = desejos.flatMap(d => {
    const lista = porId.get(d.lista_id)
    return d.presente?.meu && lista?.dono ? [{ desejo: d, lista }] : []
  })
  const faltaAntes = (a: Promessa, b: Promessa) => Number(a.desejo.presente?.dado) - Number(b.desejo.presente?.dado)
  const naCasa = new Set(pessoas.map(p => p.id))
  const grupos = [
    ...pessoas.map(p => ({ chave: p.id, rotulo: `Para ${p.nome}`, promessas: promessas.filter(x => x.lista.dono === p.id) })),
    { chave: 'de-quem-saiu', rotulo: 'Para quem saiu da casa', promessas: promessas.filter(x => !naCasa.has(x.lista.dono ?? '')) },
  ]
  return {
    grupos: grupos.filter(g => g.promessas.length > 0).map(g => ({ ...g, promessas: [...g.promessas].sort(faltaAntes) })),
    faltam: promessas.filter(x => !x.desejo.presente?.dado).length,
  }
}

/** O resumo do alto de "Meus presentes": quantos faltam dar, ou como começar. */
export function resumoDosPresentes(grupos: readonly PresentesPara[], faltam: number): string {
  const todos = grupos.reduce((n, g) => n + g.promessas.length, 0)
  if (todos === 0) return 'Nenhum presente marcado.'
  if (faltam === 0) return todos === 1 ? 'Você já deu o presente que marcou.' : `Você já deu os ${todos} presentes que marcou.`
  return `Falta${faltam === 1 ? '' : 'm'} dar ${faltam} de ${todos}.`
}

/** Os ícones para escolher numa lista de Desejos (as cores são CORES de src/listas.tsx). */
export const ICONES = ['🎁', '📚', '🎬', '🍽️', '✈️', '💡', '🏠', '🎵', '🛍️', '⭐'] as const

/** De quem uma lista nova pode ser escondida: de uma pessoa da casa que não é o dono nem quem cria
 * (o servidor recusa as duas), e de ninguém numa lista dos dois. */
export const escondivelDe = (pessoas: readonly Pessoa[], dono: string | null, eu: string) =>
  dono === null ? [] : pessoas.filter(p => p.id !== dono && p.id !== eu)
