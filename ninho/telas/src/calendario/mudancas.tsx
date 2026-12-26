import { useCallback, useEffect, useRef, useState } from 'react'
import { mensagem } from '../dados'
import { useDesfazer } from '../desfazer'
import type { Pessoa } from '../pessoas'
import { ErroPedido } from '../pedido'
import { desfazer, ESPERA, type Etiqueta, type Item, type ItemDoDia } from './api'
import { curto } from './dias'
import { Editar } from './Editar'
import { useMarcar } from './marcar'

// O que toda tela do calendário faz com um item que mostra (df-8j22x.20, df-8j22x.21): marcar, editar, dizer o que mudou, com
// Desfazer só no que se apagou (df-8j22x.52), e deixar à vista o que falhou.

/** O que não se conseguiu marcar ou desfazer, com a tela rolada ou não. */
const Falhas = ({ falhas, aoFechar }: Readonly<{ falhas: ReadonlyMap<string, string>; aoFechar: () => void }>) => (
  <div className="max-w-[444px] mx-auto mt-2 rounded-[18px] bg-alerta-fundo pl-4 pr-1 py-1 flex items-center gap-1 text-alerta">
    <div role="alert" className="flex-1 min-w-0 py-2 max-h-[30dvh] overflow-y-auto">
      {[...falhas].map(([qual, texto]) => <p key={qual} className="m-0 [overflow-wrap:anywhere]">{texto}</p>)}
    </div>
    <button type="button" onClick={aoFechar} className="h-11 px-3 shrink-0 font-semibold underline">Fechar</button>
  </div>
)

/** O que o aviso diz de um item que passou a `de`. */
export const ondeFicou = (de: string | null, hoje: string) => (de === null ? 'Ficou sem data' : `Foi para ${curto(de, hoje)}`)

type Opcoes = Readonly<{
  /** O que se leu por último: outro objeto a cada leitura. */
  dados: Readonly<{ hoje: string; pessoas: readonly Pessoa[]; etiquetas: readonly Etiqueta[] }> | null
  reler: (manterFalha?: boolean) => Promise<boolean>
  eu: string
}>

export function useMudancas({ dados, reler, eu }: Opcoes) {
  const { aviso, oferecer } = useDesfazer()
  const [editando, setEditando] = useState<ItemDoDia | null>(null)

  // Uma resposta chega, e o aviso se toca, com a tela talvez noutro dia: relê-se o que está à vista agora, não o de quando se pediu.
  const relerDeAgora = useRef(reler)
  useEffect(() => { relerDeAgora.current = reler }, [reler])
  const relerAgora = useCallback((manterFalha?: boolean) => relerDeAgora.current(manterFalha), [])

  // O que falhou fica à vista até a pessoa o fechar ou tentar de novo: o aviso de outra mudança não o tira.
  const [falhas, setFalhas] = useState<ReadonlyMap<string, string>>(new Map())
  const falhar = (qual: string, texto?: string) =>
    setFalhas(f => new Map([...f].filter(([outra]) => outra !== qual).concat(texto ? [[qual, texto]] : [])))

  /** Diz o que mudou. */
  const avisar = (texto: string) => oferecer(texto)
  /** Diz que o item se apagou e oferece desfazer. Sem resposta do servidor, desfazer se oferece de novo; recusado (já não há o
   * que desfazer), não. */
  const avisarApagado = (op: string) => oferecer('Apagado', () => {
    falhar(op)
    desfazer(op).then(() => relerAgora(), (e: unknown) => {
      falhar(op, `Não foi possível desfazer: ${mensagem(e)}`)
      if (!(e instanceof ErroPedido && e.status < 500)) avisarApagado(op)
      return relerAgora(true)
    })
  })
  const { alternar, comMarca, estaSaindo } = useMarcar({ lido: dados, reler: relerAgora, avisar, falhar })
  const cores = new Map(dados?.etiquetas.map(e => [e.id, e.cor]))

  // Só depois de relida a etiqueta nova está entre as da folha; sem isso, quem a criou tenta de novo, com o mesmo id. A folha está
  // presa à espera: a leitura, que não tem prazo, aqui tem.
  const relerEtiquetas = async () => {
    const prazo = new Promise<boolean>(acabou => { setTimeout(() => acabou(true), ESPERA) })
    if (await Promise.race([relerAgora(true), prazo])) throw new Error('não foi possível reler as etiquetas')
  }

  const aoMudar = (antes: ItemDoDia, novo: Item, hoje: string) => {
    setEditando(null)
    avisar(novo.de === antes.de ? 'Salvo' : ondeFicou(novo.de, hoje))
    void relerAgora()
  }
  const aoApagar = (op: string) => {
    setEditando(null)
    avisarApagado(op)
    void relerAgora()
  }

  return {
    relerAgora, relerEtiquetas, avisar, falhar, alternar, estaSaindo,
    /** O item como a tela o mostra: com a marca que a pessoa acabou de lhe dar e a cor da etiqueta. */
    naTela: (i: ItemDoDia): ItemDoDia => ({ ...comMarca(i), cor: cores.get(i.etiqueta_id ?? '') }),
    /** Abre a folha do item, que primeiro só o mostra. */
    editar: setEditando,
    /** Para o cabeçalho da tela. */
    falhas: falhas.size > 0 && <Falhas falhas={falhas} aoFechar={() => setFalhas(new Map())} />,
    /** A folha do item e o aviso: vão no fim da tela. */
    porCima: (
      <>
        {editando && dados && (
          <Editar item={editando} hoje={dados.hoje} eu={eu} pessoas={dados.pessoas} etiquetas={dados.etiquetas} relerEtiquetas={relerEtiquetas}
            aoMudar={novo => aoMudar(editando, novo, dados.hoje)} aoApagar={aoApagar} aoFechar={() => setEditando(null)} />
        )}
        {aviso}
      </>
    ),
  }
}
