import { useCallback, useEffect, useRef, useState } from 'react'
import { mensagem } from './aplicar'

// A leitura de uma parte das Finanças: lê ao abrir, e relê em silêncio, sem voltar ao esqueleto, depois de cada
// gravação e, em segundo plano, quando um aplicar ou uma coleta termina.

export type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

/** Lê com `ler` (uma função estável, do módulo ou de um useCallback) ao montar e a cada mudança de `aplicados`.
 * `carregar(true)`, para depois de uma gravação, relê mantendo na tela o que já está, e mostra o erro se falhar; a
 * releitura de `aplicados`, que a pessoa não pediu, falha calada e deixa o que estava na tela (df-f3rxy).
 * A promessa de `carregar` resolve quando a tela já mostra a leitura que vale, mesmo se outra tomou o lugar da pedida.
 * `alterar` muda o valor lido com o que acabou de ser gravado, sem reler. */
export function useLeitura<T>(ler: () => Promise<T>, aplicados: number) {
  const [carga, setCarga] = useState<Carga<T>>({ fase: 'carregando' })
  // Cada leitura tem o seu número: só a última vale, e sair da tela invalida a que estiver no ar.
  const leitura = useRef(0)
  // A leitura que vale, para quem espera uma que perdeu o lugar esperar por esta; null fora da tela.
  const valendo = useRef<Promise<void> | null>(null)
  // Quantas vezes `alterar` mudou o valor: a resposta pedida antes da última não a conhece (df-1xv0d).
  const alteracoes = useRef(0)
  // Uma leitura que tem de mostrar a falha ainda não respondeu: a de segundo plano que toma o lugar dela a mostra.
  const mostrarFalha = useRef(false)
  const pedir = useCallback((deFundo: boolean): Promise<void> => {
    const minha = ++leitura.current
    if (!deFundo) mostrarFalha.current = true
    const tentar = (): Promise<void> => {
      const antes = alteracoes.current
      return ler().then(
        valor => {
          if (leitura.current !== minha) return valendo.current ?? undefined
          if (alteracoes.current !== antes) return tentar()
          mostrarFalha.current = false
          setCarga({ fase: 'ok', valor })
          return undefined
        },
        e => {
          if (leitura.current !== minha) return valendo.current ?? undefined
          const mostrar = mostrarFalha.current
          mostrarFalha.current = false
          setCarga(atual => (mostrar || atual.fase !== 'ok' ? { fase: 'erro', mensagem: mensagem(e) } : atual))
          return undefined
        },
      )
    }
    valendo.current = tentar()
    return valendo.current
  }, [ler])
  const carregar = useCallback((silencioso: boolean) => {
    if (!silencioso) setCarga({ fase: 'carregando' })
    return pedir(false)
  }, [pedir])
  const alterar = useCallback((mudar: (valor: T) => T) => {
    alteracoes.current++
    setCarga(atual => (atual.fase === 'ok' ? { fase: 'ok', valor: mudar(atual.valor) } : atual))
  }, [])
  // Outro `ler` (outra pessoa, outro período) é outro dado: volta ao esqueleto, mesmo se `aplicados` mudou junto.
  const lidos = useRef({ ler, aplicados })
  useEffect(() => {
    if (lidos.current.ler === ler && lidos.current.aplicados !== aplicados) void pedir(true)
    else void carregar(false)
    lidos.current = { ler, aplicados }
    return () => { leitura.current++; valendo.current = null }
  }, [ler, pedir, carregar, aplicados])
  return { carga, carregar, alterar }
}
