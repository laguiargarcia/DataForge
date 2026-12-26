// Se há rede até o servidor do ninho, pelo que os pedidos dizem (src/pedido.ts::aoResponder), e o que a casca liga
// para quem entrou: o envio da fila e a conta do que espera (src/guarda/fila.ts).

import { createContext, useEffect, useState, useSyncExternalStore } from 'react'
import { lerEuOuNinguem, type Eu } from '../eu'
import { aoResponder } from '../pedido'
import { aoMudarAFila, ligarEnvio, pendentes, recusadas, type Pendente, type Recusada } from './fila'

let semRede = false
const ouvintes = new Set<() => void>()

function mudar(agora: boolean): void {
  semRede = agora
  for (const ouvinte of ouvintes) ouvinte()
}

aoResponder(respondido => mudar(!respondido))

// O `online` do navegador não diz que o servidor responde: é só a hora de perguntar, para o aviso não ficar na
// tela até o próximo toque da pessoa. Quem responde é o pedido, pelo `aoResponder`.
function perguntar(): void {
  if (semRede) lerEuOuNinguem().catch(() => undefined)
}

const caiu = () => mudar(true)

function ouvir(ouvinte: () => void): () => void {
  // Várias telas ficam montadas, e o navegador ignora o mesmo ouvinte posto de novo: um de cada evento, que fica
  // enquanto a página viver.
  globalThis.addEventListener('offline', caiu)
  globalThis.addEventListener('online', perguntar)
  ouvintes.add(ouvinte)
  return () => {
    ouvintes.delete(ouvinte)
  }
}

/** Verdade depois de um pedido sem resposta ou do `offline` do navegador; falso depois de um pedido respondido.
 * Nunca pelo `navigator.onLine` nem pelo `online` sozinho: com a Tailscale desligada o navegador diz que há
 * rede, e o servidor do ninho não responde. */
export function useSemRede(): boolean {
  return useSyncExternalStore(ouvir, () => semRede)
}

/** Liga o envio da fila de quem entrou (`ligarEnvio`) enquanto essa pessoa está dentro: para quando ela sai ou
 * outra entra. A casca do ninho é quem chama, e só ela. */
export function useEnvio(eu: Eu | null): void {
  useEffect(() => (eu ? ligarEnvio(eu) : undefined), [eu])
}

// O que `ler` dá da fila da pessoa, lido de novo a cada mudança da fila; vazio sem ninguém e até a primeira leitura.
function useDaFila<T>(pessoaId: string | null, ler: (pessoaId: string) => Promise<T[]>): T[] {
  const [lido, setLido] = useState<{ pessoa: string | null; itens: T[] }>({ pessoa: pessoaId, itens: [] })
  useEffect(() => {
    if (pessoaId === null) return
    let vale = true
    const lerDeNovo = () => {
      ler(pessoaId).then(itens => {
        if (vale) setLido({ pessoa: pessoaId, itens })
      }, () => {})
    }
    lerDeNovo()
    const parar = aoMudarAFila(lerDeNovo)
    return () => {
      vale = false
      parar()
    }
  }, [pessoaId, ler])
  // O que foi lido de quem estava dentro antes não é de quem entrou agora.
  return lido.pessoa === pessoaId ? lido.itens : []
}

/** As mudanças da pessoa que esperam o envio, a mais antiga primeiro; lê de novo quando a fila muda. */
export const usePendentes = (pessoaId: string | null): Pendente[] => useDaFila(pessoaId, pendentes)

/** Quantas mudanças da pessoa esperam o envio; conta de novo quando a fila muda. */
export const useEsperam = (pessoaId: string | null): number => usePendentes(pessoaId).length

/** As mudanças da pessoa que o servidor recusou, a mais antiga primeiro; lê de novo quando a fila muda. */
export const useRecusadas = (pessoaId: string): Recusada[] => useDaFila(pessoaId, recusadas)

/** Quantas mudanças de quem entrou esperam o envio: a casca diz, e o canto de cada tela mostra (src/Canto.tsx). */
export const Esperam = createContext(0)
