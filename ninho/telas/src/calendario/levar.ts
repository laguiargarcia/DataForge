import { useEffect, useRef, useState } from 'react'
import { mensagem } from '../dados'
import { mudar, novoId, type ItemDoDia } from './api'
import { curto } from './dias'
import { ondeFicou } from './mudancas'

// Levar um afazer sem data ao dia em que se soltou (df-8j22x.23). Ele sai da lista antes de o servidor responder e fica fora até
// uma leitura que já o traga no dia; se não foi, volta à lista e a tela diz por quê.

type Mandado = { dia: string; op: string }

type Opcoes = Readonly<{
  /** O que se leu por último: outro objeto a cada leitura. */
  lido: unknown
  hoje: string | null
  reler: (manterFalha?: boolean) => Promise<boolean>
  avisar: (mensagem: string, ops: readonly string[]) => void
  falhar: (qual: string, texto?: string) => void
}>

export function useLevar({ lido, hoje, reler, avisar, falhar }: Opcoes) {
  const [levados, setLevados] = useState<ReadonlyMap<string, { guardado: boolean }>>(new Map())
  const noCaminho = useRef(new Set<string>())
  // As idas de cada item que ficaram sem resposta: podem ter valido, e Desfazer passa por elas também. Uma leitura diz como o
  // item está, e o que vier depois dela é outra mudança.
  const semResposta = useRef(new Map<string, readonly Mandado[]>())
  useEffect(() => {
    setLevados(l => new Map([...l].filter(([, { guardado }]) => !guardado)))
    for (const id of semResposta.current.keys()) if (!noCaminho.current.has(id)) semResposta.current.delete(id)
  }, [lido])

  const tirar = (id: string) => setLevados(l => new Map([...l].filter(([outro]) => outro !== id)))

  const levar = (item: ItemDoDia, dia: string) => {
    if (!hoje || noCaminho.current.has(item.id)) return
    const { id } = item
    const antes = semResposta.current.get(id) ?? []
    const ultimo = antes.at(-1)
    const agora = ultimo?.dia === dia ? ultimo : { dia, op: novoId() }   // o mesmo dia de novo é a mesma mudança
    const mandados = agora === ultimo ? antes : [...antes, agora]
    semResposta.current.set(id, mandados)
    noCaminho.current.add(id)
    falhar(id)
    setLevados(l => new Map(l).set(id, { guardado: false }))
    mudar(id, { de: dia }, agora.op).then(
      novo => {
        noCaminho.current.delete(id)
        semResposta.current.delete(id)
        setLevados(l => new Map(l).set(id, { guardado: true }))
        avisar(ondeFicou(novo.de, hoje), mandados.map(m => m.op))
        void reler()
      },
      (e: unknown) => {
        noCaminho.current.delete(id)
        falhar(id, `Não foi possível levar “${item.titulo}” para ${curto(dia, hoje)}: ${mensagem(e)}`)
        void reler(true).then(() => { if (!noCaminho.current.has(id)) tirar(id) })
      },
    )
  }

  return { levar, levados }
}
