// Cliente das rotas do calendário (ninho/calendario/rotas.py). Um dia é "AAAA-MM-DD" e uma hora é "HH:MM",
// os da casa: quem sabe que dia é hoje é o servidor, e o celular não faz conta de fuso.

import { ErroPedido, pedir as pedirAoServidor, segmento } from '../pedido'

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
  /** O id da etiqueta, ou null: sem uma, ou com uma que se apagou. */
  etiqueta_id: string | null
  /** Escondido por quem lê: o que o outro escondeu nunca chega aqui. */
  escondido: boolean
}

/** Um item num dia: `ocorrencia` é o dia que dá nome à vez dele, o primeiro quando ele dura vários; null: não tem data.
 * Ele vem em cada dia que toca; terminando às 00:00, o dia de `ate` não é um deles. Um afazer `feito` vem no dia em que
 * se fez e, quando é de um dia só, também no dele. */
export type ItemDoDia = Item & {
  ocorrencia: string | null; feito: boolean
  /** A cor da etiqueta: a tela a põe, com as etiquetas que leu. */
  cor?: string
}

/** Uma etiqueta, da casa inteira; `cor` é uma das CORES de src/listas.tsx. */
export type Etiqueta = { id: string; nome: string; cor: string }

export type Dia = { dia: string; itens: ItemDoDia[] }

/** O que uma leitura traz: os `atrasados` só quando hoje é um dos dias. */
export type Leitura = { hoje: string; dias: Dia[]; atrasados?: ItemDoDia[] }

/** Toda mudança tem um id, com que se desfaz; mandada de novo com o mesmo, vale uma vez. */
export type Mudanca = { op_id: string }

/** O que se manda para criar: sem `dono`, o item é de quem cria; sem `ate`, é de um dia só. O `id` feito
 * no celular é um UUID sem os traços: mandado de novo, o mesmo item vale uma vez. */
export type NovoItem = Pick<Item, 'tipo' | 'titulo'> & Partial<Omit<Item, 'tipo' | 'titulo'>>

/** O tamanho máximo do título (LIMITE em ninho/calendario/itens.py). */
export const LIMITE = 200

/** O tamanho máximo do nome de uma etiqueta (LIMITE em ninho/calendario/etiquetas.py). */
export const LIMITE_DA_ETIQUETA = 24

/** Quanto (ms) se espera a resposta de uma mudança: a folha não fecha enquanto ela não vem. */
export const ESPERA = 15_000

/** Um UUID sem os traços. Não por randomUUID, que o navegador só dá a uma página https: por http nada se mudaria. */
export const novoId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('')

const pedir = <T>(metodo: string, caminho: string, corpo?: unknown, prazo?: number) =>
  pedirAoServidor<T>(metodo, `api/calendario/${caminho}`, corpo, prazo)

/** Os dias de <de> a <ate> (no máximo 42), cada um com os seus itens em ordem, os atrasados e que dia é hoje na casa. */
export const lerDias = (de: string, ate: string) =>
  pedir<Leitura>('GET', `dias?${new URLSearchParams({ de, ate })}`)
/** Os afazeres sem data, os que faltam e os que se fizeram hoje, e que dia é hoje na casa. */
export const lerSemData = () => pedir<{ hoje: string; itens: ItemDoDia[] }>('GET', 'sem-data')
export const criar = (item: NovoItem) => pedir<Item & Mudanca>('POST', 'itens', item, ESPERA)
type Marcado = Mudanca & { mudou: boolean }
/** Marca um afazer como feito, ou o desmarca; `mudou` é falso quando ele já estava assim. Se mudou de dia, o servidor recusa. */
export const marcar = ({ id, ocorrencia }: ItemDoDia, feito: boolean, op_id: string) => {
  const caminho = `itens/${segmento(id)}/feito`
  return feito ? pedir<Marcado>('PUT', caminho, { ocorrencia, op_id }, ESPERA)
    : pedir<Marcado>('DELETE', `${caminho}?${new URLSearchParams({ ...(ocorrencia === null ? {} : { ocorrencia }), op_id })}`, undefined, ESPERA)
}
/** Muda só os campos que vão em `parte`; `de` sem `ate` leva o item para um dia só, e `de` null o deixa sem data. Um afazer que já se fez não muda de dia nem de
 * tipo: o servidor recusa. */
export const mudar = (id: string, parte: Partial<Omit<Item, 'id'>>, op_id: string) =>
  pedir<Item & Mudanca>('PATCH', `itens/${segmento(id)}`, { ...parte, op_id }, ESPERA)
export const apagar = (id: string, op_id: string) =>
  pedir<Mudanca>('DELETE', `itens/${segmento(id)}?${new URLSearchParams({ op_id })}`, undefined, ESPERA)
/** As etiquetas da casa, da mais antiga à mais nova. */
export const lerEtiquetas = () => pedir<{ etiquetas: Etiqueta[] }>('GET', 'etiquetas').then(c => c.etiquetas)
export const criarEtiqueta = (etiqueta: Etiqueta) => pedir<Etiqueta & Mudanca>('POST', 'etiquetas', etiqueta, ESPERA)
/** Muda só os campos que vão em `parte`. */
export const mudarEtiqueta = (id: string, parte: Partial<Omit<Etiqueta, 'id'>>, op_id: string) =>
  pedir<Etiqueta & Mudanca>('PATCH', `etiquetas/${segmento(id)}`, { ...parte, op_id }, ESPERA)
/** Os itens que a têm ficam sem etiqueta. */
export const apagarEtiqueta = (id: string, op_id: string) =>
  pedir<Mudanca>('DELETE', `etiquetas/${segmento(id)}?${new URLSearchParams({ op_id })}`, undefined, ESPERA)
/** Devolve o que as mudanças trocaram, da última à primeira; se alguém mexeu no mesmo depois, o servidor recusa e para aí. A
 * última foi respondida; uma anterior ficou sem resposta, e o 404 diz que não chegou lá. */
export async function desfazer(ops: readonly string[]) {
  for (const op_id of [...ops].reverse()) {
    await pedir<Mudanca>('POST', 'desfazer', { op_id }, ESPERA).catch((e: unknown) => {
      if (op_id === ops.at(-1) || !(e instanceof ErroPedido && e.status === 404)) throw e
    })
  }
}
/** Muda com qualquer mudança no que a pessoa vê: a tela relê só quando ele mudou. */
export const lerCarimbo = () => pedir<{ carimbo: string }>('GET', 'carimbo').then(c => c.carimbo)
