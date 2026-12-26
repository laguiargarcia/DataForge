import { useRef } from 'react'
import { novoId } from '../guarda/fila'

/** O id de cada mudança que uma folha manda. Cada conteúdo novo é outra mudança; o mesmo de novo, sem outro no meio, é a mesma:
 * uma que ficou sem resposta pode ter valido. */
export function useMandados() {
  const ultima = useRef<{ conteudo: string; op: string } | null>(null)
  return (conteudo: string): string => {
    if (ultima.current?.conteudo !== conteudo) ultima.current = { conteudo, op: novoId() }
    return ultima.current.op
  }
}
