import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { guardaDe } from '../guarda/copia'
import { lerComCopia, mudarPartes, podeGuardar, type Lida, type Parte } from '../guarda/leitura'
import { useSemRede } from '../guarda/rede'
import { mensagem } from './aplicar'

// A leitura de uma parte das Finanças: lê ao abrir, e relê em silêncio, sem voltar ao esqueleto, depois de cada
// gravação e, em segundo plano, quando um aplicar ou uma coleta termina. O que o servidor responde fica na cópia
// local de quem entrou, e é ela que a parte mostra quando ele não responde (df-4x4ht.15;
// docs/architecture-v2/mobile-client.md, "What each screen does without a network"). Sem rede, ou com a cópia na tela,
// a parte só lê (`soCopia`): o que grava, envia ou aplica fica desligado, com o aviso de src/financas/AvisoDaCopia.tsx.
// Ela sai da cópia quando a rede volta, que a faz reler, e quando chega a resposta que passou do prazo (df-4x4ht.16).

/** O que `lerGuardando` devolve: o valor, se veio da cópia e quando saiu do servidor. */
export type { Lida }

export type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

/** Quem entrou: em cujo banco do aparelho as leituras das Finanças guardam a cópia (src/financas/Financas.tsx).
 * null, fora da tela de Finanças: as leituras vão só ao servidor. */
export const DonoDaCopia = createContext<string | null>(null)

/** O mínimo (ms) entre duas voltas da rede que contam. A releitura de uma volta pode ela mesma apagar e acender o
 * "Sem rede" (uma rota que quebra com um 500 sem `detail`, respondida antes das outras): sem este mínimo, cada volta
 * pediria a seguinte, sem parar. */
export const ENTRE_VOLTAS = 10_000

/** Se o servidor do ninho responde (src/guarda/rede.ts::useSemRede) e quantas vezes a rede voltou com a tela
 * montada: cada volta é a hora de reler o que ficou na tela enquanto ele não respondia. A que vem menos de
 * ENTRE_VOLTAS depois da última contada não conta: quem ficou na cópia tem o "Tentar de novo" do aviso. */
export function useRede(): { semRede: boolean; voltas: number } {
  const semRede = useSemRede()
  const [voltas, setVoltas] = useState(0)
  const estavaSemRede = useRef(semRede)
  const ultimaVolta = useRef(-Infinity)
  useEffect(() => {
    const voltou = estavaSemRede.current && !semRede
    estavaSemRede.current = semRede
    if (!voltou || performance.now() - ultimaVolta.current < ENTRE_VOLTAS) return
    ultimaVolta.current = performance.now()
    setVoltas(n => n + 1)
  }, [semRede])
  return { semRede, voltas }
}

/** Lê do servidor com `ler` e guarda o que veio na cópia de `dono`, em `copia`; sem resposta, devolve a cópia
 * (src/guarda/leitura.ts::lerComCopia). Sem dono, sem `copia` ou num navegador que não guarda (podeGuardar), lê só
 * do servidor, e a falha é a de `ler`. `mudou`: se a tela mudou a cópia depois de o pedido sair (o `alterar` de
 * useLeitura). `tardia`: chamada com a resposta do servidor que chegou depois de a cópia ser devolvida, quando ela
 * vale mais que a cópia (entrou nela, ou só não entrou porque o aparelho não gravou): o servidor responde, e quem
 * mostra a cópia pode trocá-la por ela. */
export async function lerGuardando<T>(
  dono: string | null, copia: Parte | undefined, ler: () => Promise<T>, mudou: () => boolean = () => false,
  tardia?: (lida: Lida<T>) => void,
): Promise<Lida<T>> {
  if (dono === null || !copia || !podeGuardar()) {
    return ler().then(valor => ({ valor, daCopia: false, lidaEm: new Date().toISOString() }))
  }
  const guarda = guardaDe(dono)
  const saiuEm = new Date().toISOString()
  let doServidor: Promise<T> | undefined
  const lida = await lerComCopia(guarda, copia.chave, copia.versao, () => {
    doServidor = ler()
    return doServidor
  })
  // Com cópia, lerComCopia dá um prazo ao servidor e larga a resposta que chega depois dele. Aqui ela ainda vai
  // para a cópia: numa rede lenta as transações (centenas de kB) passam do prazo, e sem isto a cópia nunca andaria.
  // Ela vale pela hora em que o pedido saiu: só entra numa cópia mais velha que isso (a de um pedido que saiu depois
  // não é desfeita), e não entra se a tela mudou a cópia nesse meio tempo, que a resposta pode ser de antes da mudança.
  if (lida.daCopia) {
    void doServidor?.then(async valor => {
      const agora = await guarda.ler<T>(copia.chave, copia.versao)
      if (!agora || agora.lidaEm >= saiuEm || mudou()) return
      // A cópia que não se grava (o aparelho sem espaço) não segura a parte nela: a resposta vai à tela do mesmo jeito.
      await guarda.gravar(copia.chave, copia.versao, valor, saiuEm).catch(() => undefined)
      tardia?.({ valor, daCopia: false, lidaEm: saiuEm })
    }).catch(() => undefined)
  }
  return lida
}

/** Lê com `ler` (uma função estável, do módulo ou de um useCallback) ao montar, a cada mudança de `aplicados` e
 * quando a rede volta.
 * `carregar(true)`, para depois de uma gravação, relê mantendo na tela o que já está, e mostra o erro se falhar; a
 * releitura de `aplicados` e a da rede que voltou, que a pessoa não pediu, falham caladas e deixam o que estava na
 * tela (df-f3rxy).
 * Depois de uma gravação, a leitura que cai na cópia é uma releitura que falhou, até o servidor responder uma: a
 * cópia não tem o que foi gravado.
 * A promessa de `carregar` resolve quando a tela já mostra a leitura que vale, mesmo se outra tomou o lugar da pedida.
 * `alterar` muda o valor lido com o que acabou de ser gravado, sem reler. `reler` pede a leitura outra vez sem
 * tirar da tela o que está nela, e sem resposta fica o que estava: é o "Tentar de novo" do aviso da cópia, que não
 * pode levar o que a pessoa tem aberto.
 * Com `copia` (onde a leitura fica no aparelho: src/financas/api.ts::COPIA), a leitura passa por `lerGuardando`: sem
 * resposta do servidor a parte mostra a cópia, e `daCopia` e `lidaEm` dizem, com a carga em 'ok', que o valor na
 * tela é do aparelho e quando saiu do servidor. `alterar` muda a cópia também. A resposta do servidor que chega
 * depois de a cópia ir para a tela toma o lugar dela, se nenhuma outra leitura nem um `alterar` veio antes: numa
 * rede lenta a parte não fica presa na cópia.
 * `soCopia`: o valor na tela é da cópia, ou o servidor não responde: nada do que a parte grava teria como chegar. */
export function useLeitura<T>(ler: () => Promise<T>, aplicados: number, copia?: Parte) {
  const dono = useContext(DonoDaCopia)
  const { semRede, voltas } = useRede()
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
  // Houve uma gravação que nenhuma leitura respondida pelo servidor fechou ainda: até lá a cópia, que é de antes
  // dela, não serve (nem no "Tentar de novo"). Outro `ler` é outro dado, e começa sem isto.
  const aposGravar = useRef(false)
  const pedir = useCallback((deFundo: boolean): Promise<void> => {
    const minha = ++leitura.current
    if (!deFundo) mostrarFalha.current = true
    const falhou = (e: unknown) => {
      const mostrar = mostrarFalha.current
      mostrarFalha.current = false
      setCarga(atual => (mostrar || atual.fase !== 'ok' ? { fase: 'erro', mensagem: mensagem(e) } : atual))
    }
    const mostrar = (lida: Lida<T>) => {
      mostrarFalha.current = false
      aposGravar.current = false
      setCarga({ fase: 'ok', valor: lida.valor })
      setOrigem({ daCopia: lida.daCopia, lidaEm: lida.lidaEm })
    }
    const tentar = (): Promise<void> => {
      const antes = alteracoes.current
      const mudou = () => alteracoes.current !== antes
      const tardia = (lida: Lida<T>) => { if (leitura.current === minha && !mudou()) mostrar(lida) }
      return lerGuardando(dono, onde, ler, mudou, tardia).then(
        lida => {
          if (leitura.current !== minha) return valendo.current ?? undefined
          if (mudou()) return tentar()
          if (lida.daCopia && aposGravar.current) falhou(lida.erro)
          else mostrar(lida)
          return undefined
        },
        e => {
          if (leitura.current !== minha) return valendo.current ?? undefined
          falhou(e)
          return undefined
        },
      )
    }
    valendo.current = tentar()
    return valendo.current
  }, [ler, dono, onde])
  const carregar = useCallback((silencioso: boolean) => {
    if (!silencioso) setCarga({ fase: 'carregando' })
    else aposGravar.current = true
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
  // A rede que volta pede a mesma releitura de segundo plano que um aplicar que termina.
  const deFundo = aplicados + voltas
  const lidos = useRef({ ler, deFundo })
  useEffect(() => {
    if (lidos.current.ler === ler && lidos.current.deFundo !== deFundo) void pedir(true)
    else {
      aposGravar.current = false
      void carregar(false)
    }
    lidos.current = { ler, deFundo }
    return () => { leitura.current++; valendo.current = null }
  }, [ler, pedir, carregar, deFundo])
  const reler = useCallback(() => pedir(true), [pedir])
  return { carga, carregar, reler, alterar, daCopia: origem.daCopia, lidaEm: origem.lidaEm, soCopia: semRede || origem.daCopia }
}
