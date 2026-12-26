import { useRef } from 'react'
import type { Pessoa } from '../pessoas'
import { novoId } from '../guarda/fila'
import { criar, type Etiqueta, type Item } from './api'
import { comecar, Formulario } from './Formulario'

// Criar um item pelo "+" ou numa hora vazia (df-8j22x.18).

type Props = Readonly<{
  /** O dia e a hora em que o item começa e de quem ele é, até a pessoa mudar. */
  dia: string; inicio: string; dono: string
  /** Começa como um afazer sem data (df-8j22x.23). */
  semData?: boolean
  eu: string
  pessoas: readonly Pessoa[]
  etiquetas: readonly Etiqueta[]; relerEtiquetas: () => Promise<void>
  aoCriar: (item: Item) => void
  aoFechar: () => void
}>

export function Criar({ dia, inicio, dono, semData = false, eu, pessoas, etiquetas, relerEtiquetas, aoCriar, aoFechar }: Props) {
  const titulo = useRef<HTMLInputElement>(null)
  // O id de cada conteúdo já enviado: mandado de novo, o mesmo item vale uma vez, e outro conteúdo é outro item.
  const ids = useRef(new Map<string, string>())
  const enviar = (item: Omit<Item, 'id'>) => {
    const conteudo = JSON.stringify(item)
    const id = ids.current.get(conteudo) ?? novoId()
    ids.current.set(conteudo, id)
    return criar({ ...item, id }).then(aoCriar)
  }
  const vazio = comecar(dia, inicio, dono)
  return (
    <Formulario rotulo="Criar" botao="Criar" enviando="Criando…" inicial={semData ? { ...vazio, tipo: 'afazer', semData } : vazio} eu={eu} pessoas={pessoas}
      etiquetas={etiquetas} relerEtiquetas={relerEtiquetas}
      recolhe foco={titulo} enviar={enviar} aoFechar={aoFechar} />
  )
}
