// Cliente das rotas das listas e dos desejos (ninho/desejos/rotas.py) e das pessoas da casa
// (/api/pessoas, ninho/servidor/app.py), e as contas da tela de uma lista.

import type { Mudanca } from '../guarda/fila'
import { pedir as pedirAoServidor, segmento } from '../pedido'
import { lerPessoas, type Pessoa } from '../pessoas'
import { oQueMudaNaLista, type Aparencia, type Marcas } from '../listas'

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
  /** Só neste aparelho, nunca do servidor nem para ele: o que a pessoa pediu para o presente (o rótulo do botão) e
   * nenhuma leitura do servidor respondeu ainda (`pedidoDoPresente`). */
  pedido?: string
  /** null sem prioridade. */
  prioridade: Prioridade | null
}

/** A prioridade de um item (df-j8t5v, df-gbrq9): 1 "Baixa", 2 "Média", 3 "Alta". */
export type Prioridade = 1 | 2 | 3

/** Cada prioridade com o seu rótulo e o seu ícone (estrelas: quantas, tanto quer), da maior para a menor:
 * a marca nunca é só cor. */
export const PRIORIDADES: readonly { valor: Prioridade; rotulo: string; icone: string }[] = [
  { valor: 3, rotulo: 'Alta', icone: '★★★' },
  { valor: 2, rotulo: 'Média', icone: '★★' },
  { valor: 1, rotulo: 'Baixa', icone: '★' },
]

export type Edicao = { titulo?: string; lista_id?: string; realizado?: boolean; prioridade?: Prioridade | null }

/** Uma lista, como o servidor a manda a quem a vê (uma lista escondida de alguém nunca chega a essa
 * pessoa). `dono` é o id de uma pessoa, ou null para os dois; `escondida_de`, o de quem não a vê. */
export type Lista = {
  id: string
  nome: string
  icone: string
  cor: string
  dono: string | null
  escondida_de: string | null
  fixada: boolean
  arquivada: boolean
}

/** Os limites de ninho/desejos/desejos.py: título, anotação e anotações por desejo (o do nome de
 * lista é LIMITE_NOME de src/listas.tsx). */
export const LIMITE_TITULO = 200
export const LIMITE_ANOTACAO = 2000
export const LIMITE_ANOTACOES = 50

const pedir = <T>(metodo: string, caminho: string, corpo?: unknown) =>
  pedirAoServidor<T>(metodo, `api/desejos${caminho}`, corpo)

/** As listas que quem entrou vê, na ordem do servidor. */
export const lerListas = () => pedir<{ listas: Lista[] }>('GET', '/listas').then(c => c.listas)

/** Os desejos de todas as listas que quem entrou vê, na ordem de `ordenar`. */
export const lerDesejos = () => pedir<{ desejos: Desejo[] }>('GET', '').then(c => c.desejos)

/** Onde cada recurso que as telas de Desejos leem fica na cópia local de quem entrou (src/guarda/leitura.ts). A
 * chave é do recurso: o índice e a tela de uma lista leem os mesmos, e um vê o que a outra guardou. A cópia é o que
 * o servidor respondeu a essa pessoa, no banco dela: a marca de presente que ela não vê não está lá. */
export const PARTES = {
  desejos: { chave: 'desejos/desejos', versao: 1 },
  listas: { chave: 'desejos/listas', versao: 1 },
  pessoas: { chave: 'pessoas', versao: 1 },
} as const

/** O que as telas de Desejos leem, cada parte um recurso de `PARTES`: os desejos são os de todas as listas, e a
 * tela de uma lista mostra os dela. */
export type Dados = { desejos: Desejo[]; listas: Lista[]; pessoas: Pessoa[] }
export const lerTudo = (): Promise<Dados> =>
  Promise.all([lerDesejos(), lerListas(), lerPessoas()]).then(([desejos, listas, pessoas]) => ({ desejos, listas, pessoas }))

// As mudanças nas listas e nos desejos, como a fila as guarda (src/guarda/fila.ts): o índice e a tela de uma lista
// põem cada uma na fila, que a manda quando há rede. A `descricao` é o que a pessoa lê se o servidor recusar a mudança.
const mudanca = (metodo: string, caminho: string, descricao: string, corpo?: object): Mudanca =>
  ({ metodo, rota: `api/desejos${caminho}`, corpo, descricao })

/** A lista nova, com o id feito no aparelho (mandada de novo, o servidor não a cria duas vezes), o dono, que não
 * muda depois, e de quem ela fica escondida. */
export const criarLista = (lista: Lista) => mudanca('POST', '/listas', `Criar a lista ${lista.nome}`, {
  id: lista.id, nome: lista.nome, icone: lista.icone, cor: lista.cor, dono: lista.dono, escondida_de: lista.escondida_de,
})
/** Muda da lista só o que <mudancas> traz: o que a outra pessoa mudou dela fica. */
export const editarLista = (lista: Lista, mudancas: Partial<Aparencia> & Marcas) =>
  mudanca('PATCH', `/listas/${segmento(lista.id)}`, `${oQueMudaNaLista(mudancas)} a lista ${lista.nome}`, mudancas)
/** Só uma lista vazia se apaga: com itens, o servidor recusa. */
export const apagarLista = (lista: Lista) => mudanca('DELETE', `/listas/${segmento(lista.id)}`, `Apagar a lista ${lista.nome}`)

/** O desejo novo na lista dele, com o id feito no aparelho: mandado de novo, o servidor não o põe duas vezes. */
export const adicionar = (desejo: Desejo) =>
  mudanca('POST', '', `Acrescentar ${desejo.titulo}`, { id: desejo.id, titulo: desejo.titulo, lista_id: desejo.lista_id })

// Cada edição da tela muda um campo só.
function oQueMuda(desejo: Desejo, mudancas: Edicao): string {
  if (mudancas.titulo !== undefined) return `Chamar ${desejo.titulo} de ${mudancas.titulo}`
  if (mudancas.lista_id !== undefined) return `Mover ${desejo.titulo} para outra lista`
  if (mudancas.realizado !== undefined) return mudancas.realizado ? `Marcar ${desejo.titulo} como realizado` : `Desmarcar ${desejo.titulo}`
  const prioridade = PRIORIDADES.find(p => p.valor === mudancas.prioridade)
  return prioridade ? `Dar a ${desejo.titulo} a prioridade ${prioridade.rotulo.toLowerCase()}` : `Tirar a prioridade de ${desejo.titulo}`
}
/** Muda do desejo só o que <mudancas> traz: o que a outra pessoa mudou dele fica. */
export const editar = (desejo: Desejo, mudancas: Edicao) =>
  mudanca('PATCH', `/${segmento(desejo.id)}`, oQueMuda(desejo, mudancas), mudancas)
export const apagar = (desejo: Desejo) => mudanca('DELETE', `/${segmento(desejo.id)}`, `Apagar ${desejo.titulo}`)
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

/** Quantos caracteres de uma anotação vão na frase de uma mudança recusada: o bastante para a pessoa a reconhecer. */
export const LIMITE_ANOTACAO_NA_FRASE = 80

/** A anotação nova no fim do desejo, com o id feito no aparelho: mandada de novo, o servidor não a põe duas vezes.
 * A frase leva o começo do texto: recusada a mudança, é só ali que a pessoa ainda o lê. */
export function anotar(desejo: Desejo, anotacao: Anotacao) {
  const { texto } = anotacao
  const letras = [...texto]   // por caractere, e não por metade de um emoji
  const comeco = letras.length > LIMITE_ANOTACAO_NA_FRASE ? `${letras.slice(0, LIMITE_ANOTACAO_NA_FRASE - 1).join('')}…` : texto
  return mudanca('POST', `/${segmento(desejo.id)}/anotacoes`, `Anotar em ${desejo.titulo}: ${comeco}`, { id: anotacao.id, texto })
}
export const desanotar = (desejo: Desejo, anotacao: Anotacao) =>
  mudanca('DELETE', `/${segmento(desejo.id)}/anotacoes/${segmento(anotacao.id)}`, `Apagar uma anotação de ${desejo.titulo}`)

/** Se o texto inteiro parece um endereço http ou https: é em que parte a tela mostra uma anotação até o servidor a
 * devolver. Quem decide é ele (`e_link` de ninho/desejos/desejos.py), que recusa ainda alguns endereços malformados
 * que isto aceita ("https://:80"): a leitura seguinte põe a anotação na parte certa. */
export const eLink = (texto: string) => !/\s/.test(texto) && /^https?:\/\/[^/?#]/i.test(texto)

/** Os desejos na ordem em que o servidor os dá (ninho/desejos/desejos.py, `listar`): os que faltam, da prioridade
 * mais alta à mais baixa (sem prioridade conta como média) e do mais novo ao mais velho; depois os realizados, do
 * realizado por último ao primeiro. Com ela, a mudança feita no toque deixa o desejo onde a próxima leitura o
 * deixará. */
export function ordenar(desejos: readonly Desejo[]): Desejo[] {
  const peso = (d: Desejo) => (d.realizado ? 0 : d.prioridade ?? 2)
  const quando = (d: Desejo) => Date.parse(d.realizado_em ?? d.criado_em)   // só o realizado tem realizado_em
  return [...desejos].sort((a, b) => Number(a.realizado) - Number(b.realizado) || peso(b) - peso(a) || quando(b) - quando(a))
}

// Os desejos com cada mudança já feita: o que a tela mostra no toque e a cópia guarda (src/dados.ts, `antes`).
export const comDesejo = (novo: Desejo) => (desejos: readonly Desejo[]): Desejo[] => ordenar([novo, ...desejos])
export const semDesejo = (id: string) => (desejos: readonly Desejo[]): Desejo[] => desejos.filter(d => d.id !== id)
export const mudado = (id: string, mudancas: Partial<Desejo>) => (desejos: readonly Desejo[]): Desejo[] =>
  ordenar(desejos.map(d => (d.id === id ? { ...d, ...mudancas } : d)))
export const comAnotacao = (id: string, anotacao: Anotacao) => (desejos: readonly Desejo[]): Desejo[] =>
  desejos.map(d => (d.id === id ? { ...d, anotacoes: [...d.anotacoes, anotacao] } : d))
export const semAnotacao = (id: string, anotacao: string) => (desejos: readonly Desejo[]): Desejo[] =>
  desejos.map(d => (d.id === id ? { ...d, anotacoes: d.anotacoes.filter(a => a.id !== anotacao) } : d))

/** O que muda num desejo movido da lista <origem> para a <destino>: a marca de presente só fica numa lista do mesmo
 * dono, como no servidor (`_mover` de ninho/desejos/desejos.py), e a tela não fica com a que mostrava. */
export const movido = (origem: Lista, destino: Lista): Partial<Desejo> =>
  ({ lista_id: destino.id, ...(destino.dono === origem.dono ? {} : { presente: null }) })
/** Um pedido sobre o presente: o rótulo do botão e a mudança que a fila guarda, sem corpo. A frase é o que a pessoa
 * lê se o servidor o recusar (a outra pessoa marcou antes, o desejo foi apagado). */
export type PedidoDoPresente = { rotulo: string; feita: (desejo: Desejo) => Mudanca }
const doPresente = (rotulo: string, metodo: string, fim: string, frase: string): PedidoDoPresente => ({
  rotulo, feita: desejo => mudanca(metodo, `/${segmento(desejo.id)}/presente${fim}`, `${frase} ${desejo.titulo}`),
})
/** "Vou dar este": a marca de quem pediu. */
export const VOU_DAR = doPresente('Vou dar este', 'PUT', '', 'Marcar que vou dar')
/** "Não vou mais dar": só quem marcou desmarca. */
export const NAO_VOU_MAIS_DAR = doPresente('Não vou mais dar', 'DELETE', '', 'Desmarcar que vou dar')
/** "Dei" (o segundo passo da marca de quem pediu) e o caminho de volta a "vou dar". */
export const DEI = doPresente('Dei', 'PUT', '/dado', 'Marcar que dei')
export const AINDA_NAO_DEI = doPresente('Ainda não dei', 'DELETE', '/dado', 'Desmarcar que dei')

/** O desejo <desejo> com o <pedido> que a pessoa acabou de fazer para o presente: é o que a tela mostra no toque e a
 * cópia guarda (src/dados.ts, `antes`). A marca fica a que o servidor mandou: quem a decide é ele, que pode recusar
 * (a outra pessoa marcou antes), e uma suposição mostraria a marca errada. O pedido sai com a leitura seguinte do
 * servidor, que só vem com a fila da pessoa vazia: até lá a tela diz o que foi pedido, sem os botões do presente. */
export const pedidoDoPresente = (desejo: Desejo, pedido: PedidoDoPresente) => mudado(desejo.id, { pedido: pedido.rotulo })

/** Em que passo a marca está para <eu> num desejo da <lista>, onde o servidor aceitaria mexer nela:
 * 'livre' (a lista é de outra pessoa e ninguém marcou), 'vou-dar' ou 'dei' (a marca é de <eu>), ou
 * null (a lista é dos dois ou de <eu>, ou outra pessoa já vai dar). */
export function passoDoPresente(desejo: Desejo, lista: Lista, eu: string): 'livre' | 'vou-dar' | 'dei' | null {
  if (lista.dono === null || lista.dono === eu) return null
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
