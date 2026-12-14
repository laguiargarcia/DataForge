// Cliente da rota da agenda (ninho/agenda/rotas.py) e as contas de data da tela. O servidor devolve o
// texto de data e hora como o Google mandou e o dia de um evento, para ele, são os 10 primeiros
// caracteres desse texto, no fuso da agenda de quem o escreveu. A tela decide o dia pelo instante no
// fuso do aparelho (df-8x0m.23.21.6): por isso pede um dia a mais em cada ponta, e o que a margem traz
// de fora dos dias mostrados sai aqui.
//
// Um dia é o texto AAAA-MM-DD do calendário do aparelho. Nunca passa por toISOString (UTC: à noite no
// Brasil já é amanhã) nem por new Date('AAAA-MM-DD') (meia-noite UTC: no Brasil é o dia anterior).

import { pedir } from '../pedido'
import { diaEHora, horaLocal } from '../quando'
import type { Pessoa } from '../pessoas'
import { CORES } from '../listas'

/** Um evento, como ninho/agenda/eventos.py o devolve. `inicio` e `fim`: AAAA-MM-DD num evento de dia
 * inteiro (o fim não conta), senão data e hora ISO com o fuso. `de_quem`: o id de uma pessoa ou
 * `conjunto`. `fonte` (a agenda do Google) só entra na chave do evento: nunca é mostrada. */
export type Evento = {
  fonte: string
  id: string
  titulo: string
  inicio: string
  fim: string
  dia_inteiro: boolean
  local: string
  de_quem: string
}

/** `reautorizar`: os ids das pessoas cuja conta do Google parou de valer (df-5zh6l). */
export type Agenda = {
  eventos: Evento[]; copiado_em: string | null; desatualizada: boolean; reautorizar: string[]; sem_conta: boolean
}

/** Os dias a partir de hoje que a tela mostra, hoje incluído: de hoje a hoje + DIAS_A_FRENTE. */
export const DIAS_A_FRENTE = 30
export const CONJUNTO = 'conjunto'
export const TODOS = 'todos'

const dois = (n: number) => String(n).padStart(2, '0')

/** O dia (AAAA-MM-DD) de um instante no calendário do aparelho. */
export function diaLocal(instante: Date): string {
  return `${String(instante.getFullYear()).padStart(4, '0')}-${dois(instante.getMonth() + 1)}-${dois(instante.getDate())}`
}

/** O dia `n` dias depois (ou antes, se negativo) de um dia AAAA-MM-DD, pelo calendário do aparelho. */
export function somarDias(dia: string, n: number): string {
  const [ano, mes, dd] = dia.split('-').map(Number)
  return diaLocal(new Date(ano, mes - 1, dd + n))
}

/** Os dias mostrados, e a faixa pedida ao servidor: um dia de margem em cada ponta. */
export function janela(agora: Date): { primeiro: string; ultimo: string; de: string; ate: string } {
  const primeiro = diaLocal(agora)
  const ultimo = somarDias(primeiro, DIAS_A_FRENTE)
  return { primeiro, ultimo, de: somarDias(primeiro, -1), ate: somarDias(ultimo, 1) }
}

/** Os eventos da faixa `de` a `ate` (AAAA-MM-DD). */
export const lerEventos = (de: string, ate: string) =>
  pedir<Agenda>('GET', `api/agenda/eventos?de=${encodeURIComponent(de)}&ate=${encodeURIComponent(ate)}`)

/** Os dias do calendário que um evento toca dentro de `primeiro` a `ultimo`. Dia inteiro: do início até o dia
 * antes do fim (o fim não conta), nunca menos que o dia do início. Com hora: do dia do instante de
 * início ao do instante de fim (que não conta: um fim à meia-noite em ponto não toca o dia seguinte).
 * Uma data ilegível não toca dia nenhum. */
export function diasDoEvento(evento: Evento, primeiro: string, ultimo: string): string[] {
  const [comeca, termina] = evento.dia_inteiro ? limitesDoDiaInteiro(evento) : limitesComHora(evento)
  if (!comeca || !termina) return []
  const dias: string[] = []
  // Só entre os dias mostrados: um evento de anos não faz a conta andar todos eles.
  for (let dia = comeca < primeiro ? primeiro : comeca; dia <= termina && dia <= ultimo; dia = somarDias(dia, 1)) dias.push(dia)
  return dias
}

const DATA = /^\d{4}-\d{2}-\d{2}$/

function limitesDoDiaInteiro({ inicio, fim }: Evento): [string, string] | [null, null] {
  if (!DATA.test(inicio)) return [null, null]
  const ultimo = DATA.test(fim) ? somarDias(fim, -1) : inicio
  return [inicio, ultimo < inicio ? inicio : ultimo]
}

function limitesComHora({ inicio, fim }: Evento): [string, string] | [null, null] {
  const comeco = new Date(inicio)
  if (Number.isNaN(comeco.getTime())) return [null, null]
  const termino = new Date(fim)
  const dia = diaLocal(comeco)
  if (Number.isNaN(termino.getTime()) || termino <= comeco) return [dia, dia]
  return [dia, diaLocal(new Date(termino.getTime() - 1))]
}

/** Um evento num dia: o que a linha do dia mostra. `quando` é "dia inteiro", a hora de início
 * (HH:MM, no fuso do aparelho) ou "continua" num dia depois do início de um evento com hora. */
export type EventoDoDia = { evento: Evento; quando: string; ordem: number }
export type Dia = { dia: string; eventos: EventoDoDia[] }

export const DIA_INTEIRO = 'dia inteiro'
export const CONTINUA = 'continua'

function eventoNoDia(evento: Evento, dia: string): EventoDoDia {
  if (evento.dia_inteiro) return { evento, quando: DIA_INTEIRO, ordem: -Infinity }
  const inicio = new Date(evento.inicio)
  if (diaLocal(inicio) !== dia) return { evento, quando: CONTINUA, ordem: -Infinity }
  return { evento, quando: horaLocal(inicio), ordem: inicio.getTime() }
}

/** Os eventos agrupados pelos dias do calendário do aparelho, entre `primeiro` e `ultimo`, só os dias
 * que têm evento, em ordem. Dentro do dia: o que ocupa o dia todo primeiro, depois pelo instante de
 * início; empatados, pelo título. Um evento de vários dias aparece em cada dia que toca. */
export function agruparPorDia(eventos: readonly Evento[], primeiro: string, ultimo: string): Dia[] {
  const porDia = new Map<string, EventoDoDia[]>()
  for (const evento of eventos) {
    for (const dia of diasDoEvento(evento, primeiro, ultimo)) {
      porDia.set(dia, [...(porDia.get(dia) ?? []), eventoNoDia(evento, dia)])
    }
  }
  return [...porDia.keys()].sort((a, b) => a.localeCompare(b)).map(dia => ({ dia, eventos: ordenar(porDia.get(dia)!) }))
}

function comparar(a: EventoDoDia, b: EventoDoDia): number {
  if (a.ordem !== b.ordem) return a.ordem < b.ordem ? -1 : 1
  return a.evento.titulo.localeCompare(b.evento.titulo)
}

const ordenar = (doDia: EventoDoDia[]) => [...doDia].sort(comparar)

/** Uma escolha do filtro: Todos, Em conjunto, ou uma pessoa (a chave é o id dela). */
export type Filtro = { chave: string; rotulo: string }

export const filtros = (pessoas: readonly Pessoa[]): Filtro[] => [
  { chave: TODOS, rotulo: 'Todos' },
  { chave: CONJUNTO, rotulo: 'Em conjunto' },
  ...pessoas.map(p => ({ chave: p.id, rotulo: p.nome })),
]

/** Os eventos da escolha; `todos` deixa passar tudo, também um `de_quem` que não é de ninguém conhecido. */
export const filtrar = (eventos: readonly Evento[], chave: string): Evento[] =>
  (chave === TODOS ? [...eventos] : eventos.filter(e => e.de_quem === chave))

export type Marca = { id: string; inicial: string; cor: string }

/** As marcas de quem é, na linha de um evento e no filtro, que é a legenda (df-cg9gu): a cor fixa de cada pessoa
 * (as cores das listas, pela ordem em que as pessoas foram criadas) sempre com a inicial, nunca só a cor. O
 * conjunto leva as de todos; Todos e um id que não é de ninguém, nenhuma. */
export const marcas = (chave: string, pessoas: readonly Pessoa[]): Marca[] =>
  pessoas.map((p, i) => ({ id: p.id, inicial: p.nome.trim().charAt(0).toLocaleUpperCase('pt-BR'), cor: CORES[i % CORES.length].cor }))
    .filter(m => chave === CONJUNTO || m.id === chave)

/** De quem é o evento, para a marca na linha: "Em conjunto", o nome da pessoa, ou null quando o id não
 * é de ninguém que a casa conhece. */
export function quemE(deQuem: string, pessoas: readonly Pessoa[]): string | null {
  if (deQuem === CONJUNTO) return 'Em conjunto'
  return pessoas.find(p => p.id === deQuem)?.nome ?? null
}

const MARCADOS = 'Os eventos são marcados na agenda do Google.'

/** O que a tela diz quando a escolha do filtro não tem evento nos dias mostrados, e de onde eles vêm. */
export function semEventos(escolha: string, pessoas: readonly Pessoa[]): string {
  if (escolha === TODOS) return `Nenhum evento nos próximos dias. ${MARCADOS}`
  if (escolha === CONJUNTO) return `Nenhum evento em conjunto nos próximos dias. ${MARCADOS}`
  return `Nenhum evento de ${quemE(escolha, pessoas) ?? 'quem saiu da casa'} nos próximos dias. ${MARCADOS}`
}

/** O aviso acima dos dias: a conta que precisa ser autorizada de novo vem antes de "desatualizada", que ela
 * também causa; null quando a cópia está em dia. `quando` é a última cópia, já escrita (`copiadoEm`). */
export function aviso(agenda: Agenda, pessoas: readonly Pessoa[], quando: string | null): string | null {
  if (agenda.reautorizar.length > 0) {
    const nomes = agenda.reautorizar.map(id => quemE(id, pessoas) ?? 'quem saiu da casa').join(' e ')
    const de = quando ? ', de ' + quando : ''
    return `O Google não aceita mais a conta de ${nomes}: ela precisa ser autorizada de novo no servidor da casa. ` +
      `Até lá, a agenda mostra a última cópia${de}.`
  }
  if (!agenda.desatualizada) return null
  const desde = quando ? ': a última cópia é de ' + quando : ''
  return `A agenda pode estar desatualizada${desde}.`
}

/** O título de um evento; o Google manda vazio quando só mostra "Ocupado". */
export const tituloDe = (evento: Evento) => evento.titulo.trim() || 'Ocupado'

const NOMES_DO_DIA = new Intl.DateTimeFormat('pt-BR', { weekday: 'long', day: 'numeric', month: 'long' })

/** O cabeçalho de um dia: "Hoje", "Amanhã" ou o dia da semana, com dia e mês. */
export function tituloDoDia(dia: string, hoje: string): string {
  const [ano, mes, dd] = dia.split('-').map(Number)
  const extenso = NOMES_DO_DIA.format(new Date(ano, mes - 1, dd))
  if (dia === hoje) return `Hoje, ${extenso}`
  return dia === somarDias(hoje, 1) ? `Amanhã, ${extenso}` : extenso
}

/** Quando a cópia foi feita, em dia e hora do aparelho ("10/12 às 14:32"); null se não houver data legível. */
export function copiadoEm(iso: string | null): string | null {
  const instante = iso ? new Date(iso) : null
  if (!instante || Number.isNaN(instante.getTime())) return null
  return diaEHora(instante)
}
