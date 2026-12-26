import { useEffect, useRef, useState } from 'react'
import { mensagem } from '../dados'
import { novoId } from '../guarda/fila'
import { marcar, type ItemDoDia } from './api'

// Marcar e desmarcar um afazer (df-8j22x.20). O toque já se vê, antes de o servidor responder: a marca fica por cima do que se
// leu até uma leitura que já a traga. Se o servidor não a guardou, ela sai, a tela volta ao que era e diz por quê.

/** Quanto (ms) a linha feita fica no lugar, com o círculo cheio e depois saindo, antes de ir para os Feitos. */
export const TEMPO_DE_SAIR = 720

type Marca = { feito: boolean; guardada: boolean }
type Marcas = ReadonlyMap<string, Marca>

const chave = (i: ItemDoDia) => `${i.id} ${i.ocorrencia}`

const sem = <T,>(daqui: ReadonlyMap<string, T>, k: string) => new Map([...daqui].filter(([outra]) => outra !== k))

type Opcoes = Readonly<{
  /** O que se leu por último: outro objeto a cada leitura. */
  lido: unknown
  reler: (manterFalha?: boolean) => Promise<boolean>
  avisar: (mensagem: string) => void
  /** Diz a falha de uma marca, que fica até a pessoa a fechar; sem `texto`, tira a que houver. */
  falhar: (qual: string, texto?: string) => void
}>

export function useMarcar({ lido, reler, avisar, falhar }: Opcoes) {
  const [marcas, setMarcas] = useState<Marcas>(new Map())
  const [saindo, setSaindo] = useState<ReadonlyMap<string, true>>(new Map())
  const noCaminho = useRef(new Set<string>())
  // Só a leitura pedida depois da resposta chega aqui (src/dados.ts): ela já traz o que foi guardado.
  useEffect(() => setMarcas(m => new Map([...m].filter(([, marca]) => !marca.guardada))), [lido])

  const alternar = (item: ItemDoDia) => {
    const k = chave(item)
    if (noCaminho.current.has(k)) return   // o segundo toque no mesmo círculo não desfaz o primeiro
    noCaminho.current.add(k)
    const feito = !item.feito
    const op = novoId()
    const saida = new Promise<void>(foi => { setTimeout(foi, feito ? TEMPO_DE_SAIR : 0) }).then(() => setSaindo(s => sem(s, k)))
    falhar(k)
    setMarcas(m => new Map(m).set(k, { feito, guardada: false }))
    if (feito) setSaindo(s => new Map(s).set(k, true))
    Promise.all([marcar(item, feito, op), saida]).then(
      ([{ mudou }]) => {
        setMarcas(m => new Map(m).set(k, { feito, guardada: true }))
        if (mudou) avisar(feito ? 'Feito' : 'De volta ao que falta')
        else avisar(feito ? 'Já estava feito' : 'Já estava no que falta')
        void reler()
      },
      (e: unknown) => {
        setMarcas(m => sem(m, k))
        falhar(k, `Não foi possível ${feito ? 'marcar' : 'desmarcar'} “${item.titulo}”: ${mensagem(e)}`)
        void reler(true)
      },
    ).finally(() => noCaminho.current.delete(k))
  }

  return {
    alternar,
    /** O item com a marca que ainda não veio numa leitura. */
    comMarca: (i: ItemDoDia): ItemDoDia => ({ ...i, feito: marcas.get(chave(i))?.feito ?? i.feito }),
    /** A linha que se acabou de marcar e ainda está no lugar dela. */
    estaSaindo: (i: ItemDoDia) => i.feito && saindo.has(chave(i)),
  }
}
