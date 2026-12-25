import { useRef, useState } from 'react'
import type { Pessoa } from '../pessoas'
import { apagar, mudar, type Etiqueta, type Item, type ItemDoDia } from './api'
import { Formulario, rascunhoDe } from './Formulario'
import { useMandados } from './mandados'
import { Ver } from './Ver'

// A folha que um toque num item abre: primeiro só o mostra (df-8j22x.46), e em Editar se muda ou se apaga (df-8j22x.21).

type Campos = Omit<Item, 'id'>

// O que muda junto: só vai o grupo em que a pessoa mexeu, e o que o outro mudou no resto enquanto isso fica.
const GRUPOS: readonly (readonly (keyof Campos)[])[] = [['titulo'], ['tipo', 'de', 'ate', 'inicio', 'fim'], ['dono', 'escondido'], ['etiqueta_id']]

type Props = Readonly<{
  item: ItemDoDia
  hoje: string
  eu: string
  pessoas: readonly Pessoa[]
  etiquetas: readonly Etiqueta[]; relerEtiquetas: () => Promise<void>
  /** O item como ficou, ou null quando se apagou, e todas as mudanças que esta folha mandou, também as que ficaram sem resposta. */
  aoMudar: (novo: Item | null, ops: readonly string[]) => void
  aoFechar: () => void
}>

export function Editar({ item, hoje, eu, pessoas, etiquetas, relerEtiquetas, aoMudar, aoFechar }: Props) {
  const [vendo, setVendo] = useState(true)
  const inicial = rascunhoDe(item, item.ocorrencia ?? hoje)
  const mandados = useMandados()
  // Os grupos já mandados vão de novo, mesmo de volta ao que eram: sem resposta, a mudança pode ter valido.
  const idos = useRef(new Set<number>())
  const enviar = async (novo: Campos) => {
    GRUPOS.forEach((campos, k) => { if (campos.some(c => novo[c] !== item[c])) idos.current.add(k) })
    if (idos.current.size === 0) return aoFechar()
    const parte: Partial<Campos> = Object.fromEntries(GRUPOS.flatMap((campos, k) => (idos.current.has(k) ? campos.map(c => [c, novo[c]]) : [])))
    const { op, ops } = mandados(JSON.stringify(parte))
    aoMudar(await mudar(item.id, parte, op), ops)
  }
  const tirar = async () => {
    const { op, ops } = mandados('apagar')
    await apagar(item.id, op)
    aoMudar(null, ops)
  }
  return (
    <Formulario rotulo={vendo ? 'Ver' : 'Editar'} botao="Salvar" enviando="Salvando…" inicial={inicial} eu={eu} pessoas={pessoas}
      etiquetas={etiquetas} relerEtiquetas={relerEtiquetas} enviar={enviar} apagar={tirar} aoFechar={aoFechar}
      ver={vendo && <Ver item={item} hoje={hoje} eu={eu} pessoas={pessoas} etiquetas={etiquetas} aoEditar={() => setVendo(false)} />} />
  )
}
