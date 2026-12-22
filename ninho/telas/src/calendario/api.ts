// Cliente das rotas do calendário (ninho/calendario/rotas.py). Um dia é "AAAA-MM-DD" e uma hora é "HH:MM",
// os da casa: quem sabe que dia é hoje é o servidor, e o celular não faz conta de fuso.

import { pedir as pedirAoServidor } from '../pedido'

/** O compromisso ocupa um horário, o afazer se marca como feito, o lembrete só informa. */
export type Tipo = 'compromisso' | 'afazer' | 'lembrete'

/** Um item, como ninho/calendario/itens.py o devolve. */
export type Item = {
  id: string
  tipo: Tipo
  titulo: string
  /** O primeiro e o último dia; sem eles, um afazer sem data. Um compromisso com horas começa em
   * `de` às `inicio` e termina em `ate` às `fim`: um jantar até 00:30 tem `ate` no dia seguinte. */
  de: string | null
  ate: string | null
  /** As horas de um compromisso, cada uma no seu dia; sem elas, ele é de dia inteiro. */
  inicio: string | null
  fim: string | null
  /** O id de uma pessoa, ou null: dos dois. */
  dono: string | null
  /** Escondido por quem lê: o que o outro escondeu nunca chega aqui. */
  escondido: boolean
}

/** Um item num dia: `ocorrencia` é o dia que dá nome à vez dele, o primeiro quando ele dura vários.
 * Ele vem em cada dia que toca; terminando às 00:00, o dia de `ate` não é um deles. */
export type ItemDoDia = Item & { ocorrencia: string }

export type Dia = { dia: string; itens: ItemDoDia[] }

/** O que se manda para criar: sem `dono`, o item é de quem cria; sem `ate`, é de um dia só. O `id` feito
 * no celular é um UUID sem os traços: mandado de novo, o mesmo item vale uma vez. */
export type NovoItem = Pick<Item, 'tipo' | 'titulo'> & Partial<Omit<Item, 'tipo' | 'titulo'>>

/** O tamanho máximo do título (LIMITE em ninho/calendario/itens.py). */
export const LIMITE = 200

/** Quanto (ms) se espera a resposta de uma criação: a folha não fecha enquanto ela não vem. */
export const ESPERA = 15_000

const pedir = <T>(metodo: string, caminho: string, corpo?: unknown, prazo?: number) =>
  pedirAoServidor<T>(metodo, `api/calendario/${caminho}`, corpo, prazo)

/** Os dias de <de> a <ate> (no máximo 42), cada um com os seus itens em ordem, e que dia é hoje na casa. */
export const lerDias = (de: string, ate: string) =>
  pedir<{ hoje: string; dias: Dia[] }>('GET', `dias?${new URLSearchParams({ de, ate })}`)
export const criar = (item: NovoItem) => pedir<Item>('POST', 'itens', item, ESPERA)
/** Muda com qualquer mudança no que a pessoa vê: a tela relê só quando ele mudou. */
export const lerCarimbo = () => pedir<{ carimbo: string }>('GET', 'carimbo').then(c => c.carimbo)
