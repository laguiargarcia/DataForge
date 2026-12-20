import { useCallback, useEffect, useRef, useState } from 'react'
import { mensagem } from './aplicar'

// A leitura de uma parte das Finanças que também grava (Categorias, Investimentos): lê ao abrir, e relê em
// silêncio, sem voltar ao esqueleto, depois de cada gravação e quando um aplicar ou uma coleta termina.

export type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

/** Lê com `ler` (uma função estável, do módulo) ao montar e a cada mudança de `aplicados`; `carregar(true)`
 * relê mantendo na tela o que já está. */
export function useLeitura<T>(ler: () => Promise<T>, aplicados: number) {
  const [carga, setCarga] = useState<Carga<T>>({ fase: 'carregando' })
  // Cada leitura tem o seu número: só a última vale, e sair da tela invalida a que estiver no ar.
  const leitura = useRef(0)
  const carregar = useCallback((silencioso: boolean) => {
    const minha = ++leitura.current
    if (!silencioso) setCarga({ fase: 'carregando' })
    return ler().then(
      valor => { if (leitura.current === minha) setCarga({ fase: 'ok', valor }) },
      e => { if (leitura.current === minha) setCarga({ fase: 'erro', mensagem: mensagem(e) }) },
    )
  }, [ler])
  const lidos = useRef(aplicados)
  useEffect(() => {
    carregar(lidos.current !== aplicados)
    lidos.current = aplicados
    return () => { leitura.current++ }
  }, [carregar, aplicados])
  return { carga, carregar }
}
