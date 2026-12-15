import { useState, type Dispatch, type RefObject, type SetStateAction } from 'react'
import { desmarcarRevisados, marcarRevisados, type Transacao } from './api'
import { mensagem } from './aplicar'

// Marcar e desmarcar "revisado" na lista das Transações (df-8ghce.6): grava, mostra na lista e avisa a contagem do
// topo, sem reler a lista; o aviso "Lote" oferece o desfazer. Um lote que termina com a pessoa em outro mês (ou
// saindo da fila) não deixa aviso: o que foi gravado aparece nas linhas ao voltar, como no lote de categoria.

/** O que o último lote fez e o que o desfaz. */
export type Lote = { texto: string; desfazer: (() => void) | null; falhou: boolean }

export type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

type Entradas = {
  /** O contexto da lista (o mês ou a fila): um lote que acaba em outro não deixa aviso. */
  contexto: RefObject<string>
  setTransacoes: Dispatch<SetStateAction<Carga<Transacao[]>>>
  setLote: (lote: Lote | null) => void
  setAberta: (id: string | null) => void
  setMarcadas: (marcadas: null) => void
  /** Uma marca foi gravada ou desfeita: a contagem do topo relê. */
  aoRevisar: () => void
}

const aviso = (ids: string[], desfazer: () => void): Lote =>
  ({ texto: ids.length === 1 ? '1 transação revisada.' : `${ids.length} transações revisadas.`, falhou: false, desfazer })

export function useRevisao({ contexto, setTransacoes, setLote, setAberta, setMarcadas, aoRevisar }: Entradas) {
  // Um "Revisado" (ou o desfazer dele) grava: o botão da categoria não diz "Mudando…".
  const [revisando, setRevisando] = useState(false)

  const gravar = (ids: string[], revisado: boolean) =>
    (revisado ? marcarRevisados(ids) : desmarcarRevisados(ids)).then(() => {
      const mudadas = new Set(ids)
      setTransacoes(atual => (atual.fase === 'ok'
        ? { fase: 'ok', valor: atual.valor.map(t => (mudadas.has(t.id) ? { ...t, revisado } : t)) } : atual))
      aoRevisar()
    })

  const desfazer = (ids: string[]) => {
    const doContexto = contexto.current
    const vale = () => contexto.current === doContexto
    setRevisando(true)
    void gravar(ids, false)
      .then(() => { if (vale()) setLote(null) },
        (e: unknown) => { if (vale()) setLote({ texto: `Não foi possível desfazer: ${mensagem(e)}`, falhou: true, desfazer: () => desfazer(ids) }) })
      .finally(() => setRevisando(false))
  }

  /** Para a linha aberta: rejeita com o motivo, que a linha mostra. */
  const revisarUma = (id: string) => {
    const doContexto = contexto.current
    return gravar([id], true).then(() => {
      if (contexto.current !== doContexto) return
      setAberta(null)
      setLote(aviso([id], () => desfazer([id])))
    })
  }

  /** Para a barra de seleção: o resultado, bom ou ruim, vai para o aviso. */
  const revisarVarias = (ids: string[]) => {
    const doContexto = contexto.current
    setRevisando(true)
    void gravar(ids, true)
      .then(() => aviso(ids, () => desfazer(ids)),
        (e: unknown): Lote => ({ texto: `Não foi possível marcar como revisadas: ${mensagem(e)}`, falhou: true, desfazer: null }))
      .then(resultado => {
        if (contexto.current !== doContexto) return
        setMarcadas(null)
        setLote(resultado)
      })
      .finally(() => setRevisando(false))
  }

  return { revisando, revisarUma, revisarVarias }
}
