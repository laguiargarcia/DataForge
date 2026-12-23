import { useRef } from 'react'
import { novoId } from './api'

/** As mudanças que uma folha já mandou. Cada conteúdo novo é outra mudança; o mesmo de novo, sem outro no meio, é a mesma.
 * Recebe o que se vai mandar e responde o id da de agora (`op`) e os de todas (`ops`), com ela por último: uma que ficou sem
 * resposta pode ter valido, e Desfazer passa por ela também. */
export function useMandados() {
  const mandados = useRef<{ conteudo: string; op: string }[]>([])
  return (conteudo: string): { op: string; ops: readonly string[] } => {
    const ultima = mandados.current.at(-1)
    const agora = ultima?.conteudo === conteudo ? ultima : { conteudo, op: novoId() }
    if (agora !== ultima) mandados.current.push(agora)
    return { op: agora.op, ops: mandados.current.map(m => m.op) }
  }
}
