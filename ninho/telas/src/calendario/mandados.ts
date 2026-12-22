import { useRef } from 'react'
import { novoId } from './api'

/** As mudanças que uma folha já mandou. Cada conteúdo novo é outra mudança; o mesmo de novo, sem outro no meio, é a mesma.
 * Recebe o que se vai mandar e responde o id de todas, a de agora por último: uma que ficou sem resposta pode ter valido, e
 * Desfazer passa por ela também. */
export function useMandados() {
  const mandados = useRef<{ conteudo: string; op: string }[]>([])
  return (conteudo: string): readonly string[] => {
    if (mandados.current.at(-1)?.conteudo !== conteudo) mandados.current.push({ conteudo, op: novoId() })
    return mandados.current.map(m => m.op)
  }
}
