import type { Pessoa } from '../pessoas'
import type { Item } from './api'
import { Escolha } from './campos'

// O filtro por pessoa (df-8j22x.21), no cabeçalho de todas as telas: Todos, Meus ou o outro.

/** De quem é o que se mostra, pelo id; null: de todos. */
export type De = Pessoa['id'] | null

/** O item dos dois aparece em qualquer um. */
export const passa = ({ dono }: Pick<Item, 'dono'>, de: De) => de === null || dono === null || dono === de

type Props = Readonly<{ de: De; eu: string; pessoas: readonly Pessoa[]; escolher: (de: De) => void }>

export const Filtro = ({ de, eu, pessoas, escolher }: Props) => (
  <div className="max-w-[444px] mx-auto mt-1.5">
    <Escolha<De> rotulo="De quem" atual={de} escolher={escolher}
      opcoes={[{ valor: null, rotulo: 'Todos' }, { valor: eu, rotulo: 'Meus' }, ...pessoas.filter(p => p.id !== eu).map(p => ({ valor: p.id, rotulo: p.nome }))]} />
  </div>
)
