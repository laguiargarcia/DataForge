import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { guardaDe } from '../guarda/copia'
import { lerComCopia, mudarPartes, podeGuardar, type Lida, type Parte } from '../guarda/leitura'
import { mensagem } from './aplicar'

// A leitura de uma parte das Finanças: lê ao abrir, e relê em silêncio, sem voltar ao esqueleto, depois de cada
// gravação e, em segundo plano, quando um aplicar ou uma coleta termina. O que o servidor responde fica na cópia
// local de quem entrou, e é ela que a parte mostra quando ele não responde (df-4x4ht.15;
// docs/architecture-v2/mobile-client.md, "What each screen does without a network").

export type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

/** Quem entrou: em cujo banco do aparelho as leituras das Finanças guardam a cópia (src/financas/Financas.tsx).
 * null, fora da tela de Finanças: as leituras vão só ao servidor. */
export const DonoDaCopia = createContext<string | null>(null)

/** Lê do servidor com `ler` e guarda o que veio na cópia de `dono`, em `copia`; sem resposta, devolve a cópia
 * (src/guarda/leitura.ts::lerComCopia). Sem dono, sem `copia` ou num navegador que não guarda (podeGuardar), lê só
 * do servidor, e a falha é a de `ler`. */
export function lerGuardando<T>(dono: string | null, copia: Parte | undefined, ler: () => Promise<T>): Promise<Lida<T>> {
  if (dono === null || !copia || !podeGuardar()) {
    return ler().then(valor => ({ valor, daCopia: false, lidaEm: new Date().toISOString() }))
  }
  return lerComCopia(guardaDe(dono), copia.chave, copia.versao, ler)
}

/** Lê com `ler` (uma função estável, do módulo ou de um useCallback) ao montar e a cada mudança de `aplicados`.
 * `carregar(true)`, para depois de uma gravação, relê mantendo na tela o que já está, e mostra o erro se falhar; a
 * releitura de `aplicados`, que a pessoa não pediu, falha calada e deixa o que estava na tela (df-f3rxy).
 * A promessa de `carregar` resolve quando a tela já mostra a leitura que vale, mesmo se outra tomou o lugar da pedida.
 * `alterar` muda o valor lido com o que acabou de ser gravado, sem reler.
 * Com `copia` (onde a leitura fica no aparelho: src/financas/api.ts::COPIA), a leitura passa por `lerGuardando`: sem
 * resposta do servidor a parte mostra a cópia, e `daCopia` e `lidaEm` dizem, com a carga em 'ok', que o valor na
 * tela é do aparelho e quando saiu do servidor. `alterar` muda a cópia também. */
export function useLeitura<T>(ler: () => Promise<T>, aplicados: number, copia?: Parte) {
  const dono = useContext(DonoDaCopia)
  const chave = copia?.chave
  const versao = copia?.versao
  // A mesma chave e a mesma versão são a mesma cópia, mesmo que quem chama monte o objeto a cada desenho.
  const onde = useMemo(() => (chave === undefined || versao === undefined ? undefined : { chave, versao }), [chave, versao])
  const [carga, setCarga] = useState<Carga<T>>({ fase: 'carregando' })
  const [origem, setOrigem] = useState<{ daCopia: boolean; lidaEm: string | null }>({ daCopia: false, lidaEm: null })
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
      return lerGuardando(dono, onde, ler).then(
        lida => {
          if (leitura.current !== minha) return valendo.current ?? undefined
          if (alteracoes.current !== antes) return tentar()
          mostrarFalha.current = false
          setCarga({ fase: 'ok', valor: lida.valor })
          setOrigem({ daCopia: lida.daCopia, lidaEm: lida.lidaEm })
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
  }, [ler, dono, onde])
  const carregar = useCallback((silencioso: boolean) => {
    if (!silencioso) setCarga({ fase: 'carregando' })
    return pedir(false)
  }, [pedir])
  const alterar = useCallback((mudar: (valor: T) => T) => {
    alteracoes.current++
    setCarga(atual => (atual.fase === 'ok' ? { fase: 'ok', valor: mudar(atual.valor) } : atual))
    // A cópia leva a mesma mudança: sem ela, a parte aberta depois sem rede mostraria o valor de antes da gravação.
    if (dono !== null && onde && podeGuardar()) {
      void mudarPartes<{ valor: T }>({ pessoa: dono, partes: { valor: onde } }, guardado => ({ valor: mudar(guardado.valor) }))
        .catch(() => undefined)
    }
  }, [dono, onde])
  // Outro `ler` (outra pessoa, outro período) é outro dado: volta ao esqueleto, mesmo se `aplicados` mudou junto.
  const lidos = useRef({ ler, aplicados })
  useEffect(() => {
    if (lidos.current.ler === ler && lidos.current.aplicados !== aplicados) void pedir(true)
    else void carregar(false)
    lidos.current = { ler, aplicados }
    return () => { leitura.current++; valendo.current = null }
  }, [ler, pedir, carregar, aplicados])
  return { carga, carregar, alterar, daCopia: origem.daCopia, lidaEm: origem.lidaEm }
}
