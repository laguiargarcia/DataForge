import { useState } from 'react'
import { desmarcarRevisados, marcarRevisados, type Transacao } from './api'
import { mensagem } from './aplicar'

// Marcar e desmarcar "revisado" na lista das Transações (df-8ghce.6): grava e mostra na lista, sem relê-la; o aviso
// "Lote" oferece o desfazer.

/** O que o último lote fez e o que o desfaz. */
export type Lote = { texto: string; desfazer: (() => void) | null; falhou: boolean }

type Entradas = {
  /** Muda a lista na tela; a releitura que estiver no ar não a desfaz (leitura.ts). */
  alterarTransacoes: (mudar: (atuais: Transacao[]) => Transacao[]) => void
  setLote: (lote: Lote | null) => void
  setAberta: (id: string | null) => void
  setMarcadas: (marcadas: null) => void
}

const aviso = (ids: string[], desfazer: () => void): Lote =>
  ({ texto: ids.length === 1 ? '1 transação revisada.' : `${ids.length} transações revisadas.`, falhou: false, desfazer })

export function useRevisao({ alterarTransacoes, setLote, setAberta, setMarcadas }: Entradas) {
  // Um "Revisado" (ou o desfazer dele) grava: o botão da categoria não diz "Mudando…".
  const [revisando, setRevisando] = useState(false)

  const gravar = (ids: string[], revisado: boolean) =>
    (revisado ? marcarRevisados(ids) : desmarcarRevisados(ids)).then(() => {
      const mudadas = new Set(ids)
      alterarTransacoes(atuais => atuais.map(t => (mudadas.has(t.id) ? { ...t, revisado } : t)))
    })

  const desfazer = (ids: string[]) => {
    setRevisando(true)
    void gravar(ids, false)
      .then(() => setLote(null),
        (e: unknown) => setLote({ texto: `Não foi possível desfazer: ${mensagem(e)}`, falhou: true, desfazer: () => desfazer(ids) }))
      .finally(() => setRevisando(false))
  }

  /** Para a linha aberta: rejeita com o motivo, que a linha mostra. */
  const revisarUma = (id: string) => gravar([id], true).then(() => {
    setAberta(null)
    setLote(aviso([id], () => desfazer([id])))
  })

  /** Para a barra de seleção: o resultado, bom ou ruim, vai para o aviso. */
  const revisarVarias = (ids: string[]) => {
    setRevisando(true)
    void gravar(ids, true)
      .then(() => aviso(ids, () => desfazer(ids)),
        (e: unknown): Lote => ({ texto: `Não foi possível marcar como revisadas: ${mensagem(e)}`, falhou: true, desfazer: null }))
      .then(resultado => {
        setMarcadas(null)
        setLote(resultado)
      })
      .finally(() => setRevisando(false))
  }

  return { revisando, revisarUma, revisarVarias }
}
