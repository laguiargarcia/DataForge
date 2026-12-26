import { useCallback, useEffect, useRef, useState } from 'react'
import { aoMudarAFila, enfileirar, pendentes as naFilaDe, type Mudanca } from './guarda/fila'
import { lerPartes, mudarDireto, mudarPartes, podeGuardar, type Copia, type Lida } from './guarda/leitura'
import { pedir } from './pedido'

// O que uma tela de módulo lê do servidor e como ela muda (df-8x0m.23.22.3): comum à Lista e aos
// Desejos. Os dados são dos dois: lidos ao abrir a tela e de novo cada vez que ela ou a página volta
// a aparecer, porque a outra pessoa pode ter mexido. A tela que dá `copia` segue sem rede: mostra a
// cópia local do que leu, e a mudança que ela marca com `naFila` espera a rede na fila (df-4x4ht.3;
// src/guarda/leitura.ts e fila.ts). Sem `copia`, precisa de rede.

/** Leva já ao servidor uma mudança, sem a fila: é a `acao` do `alterar` de uma mudança que a tela marca com `naFila`,
 * e o que faz o navegador que não guarda (src/guarda/leitura.ts). */
export const mandar = <T = unknown>(feita: Mudanca) => pedir<T>(feita.metodo, feita.rota, feita.corpo)

export type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

export const mensagem = (e: unknown) => (e instanceof Error ? e.message : String(e))

// Como acabou uma leitura: a tela mostra o que o servidor mandou; veio a cópia; falhou; ou outra leitura, ou uma
// mudança, passou à frente dela.
type Fim = 'servidor' | 'copia' | 'falhou' | 'outra'

/** De quanto em quanto tempo uma tela com `carimbo` pergunta se algo mudou (df-7xeyb). */
export const INTERVALO = 10_000

/** Lê com `ler` (uma função estável, do módulo) enquanto a tela está `aberta`; `oQue` entra no aviso
 * de uma releitura que falha ("Não foi possível reler <oQue>: ..."). Com `carimbo` (estável também),
 * a cada INTERVALO com a página visível pergunta o carimbo e relê quando ele mudou. Com `copia` (estável
 * também: de quem é e o recurso de cada parte do valor), o que é lido fica na cópia local; sem resposta
 * do servidor, e enquanto a pessoa tem mudança na fila, a tela mostra a cópia (`daCopia`), lida do
 * servidor em `lidaEm`. Num navegador que não guarda (podeGuardar), `copia` não muda nada. */
export function useDados<T>(aberta: boolean, ler: () => Promise<T>, oQue: string, carimbo?: () => Promise<string>, copia?: Copia<T>) {
  const guardada = copia && podeGuardar() ? copia : undefined
  const [carga, setCarga] = useState<Carga<T>>({ fase: 'carregando' })
  const [origem, setOrigem] = useState<{ daCopia: boolean; lidaEm: string | null }>({ daCopia: false, lidaEm: null })
  // Quantas mudanças ainda estão no caminho: a tela fica ocupada até a última voltar, não só a primeira.
  const [pendentes, setPendentes] = useState(0)
  const [falha, setFalha] = useState<string | null>(null)
  // Só a leitura mais recente vale: uma resposta atrasada não apaga outra mais nova nem uma mudança
  // feita depois que ela foi pedida (alterar também conta).
  const ultima = useRef(0)
  // O que a tela mostra, fora do estado: a mudança parte dele no toque, sem esperar o React desenhar.
  const naTela = useRef<Lida<T> | null>(null)
  const emCurso = useRef(0)   // as mudanças no caminho, para o carimbo não ler no meio delas
  // As mudanças a caminho da fila e da cópia, uma de cada vez e na ordem dos toques. A leitura pedida nesse meio
  // espera por elas: já é mais nova que o toque e ainda não acharia a mudança na fila nem na cópia, e a tela a
  // perderia até a fila sair (df-4x4ht.20).
  const aCaminhoDaFila = useRef<Promise<void>>(Promise.resolve())

  const mostrar = useCallback((lida: Lida<T>) => {
    naTela.current = lida
    setCarga({ fase: 'ok', valor: lida.valor })
    setOrigem({ daCopia: lida.daCopia, lidaEm: lida.lidaEm })
  }, [])

  const lerTudo = useCallback((): Promise<Lida<T>> => {
    if (guardada) return aCaminhoDaFila.current.then(() => lerPartes(guardada, ler))
    return ler().then(valor => ({ valor, daCopia: false, lidaEm: new Date().toISOString() }))
  }, [guardada, ler])

  // Com os dados já na tela, uma releitura que falha (o iPhone desbloqueado com a rede ainda voltando)
  // mantém o que está lá e mostra o aviso; o estado de erro com "Tentar de novo" é só para a primeira
  // carga. Uma releitura boa tira o aviso, salvo quando ela fecha uma mudança que falhou (`manterFalha`).
  // `aposMudar`: a leitura que fecha uma mudança que foi direto ao servidor não troca a tela pela cópia: sem
  // resposta do servidor, é a releitura que falhou, como numa tela sem cópia; com mudança da pessoa na fila,
  // a tela fica como está e relê quando a fila esvaziar.
  const lerDeNovo = useCallback((manterFalha: boolean, aposMudar: boolean): Promise<Fim> => {
    const esta = ++ultima.current
    const naoLeu = (e: unknown) => {
      if (!manterFalha) setFalha(`Não foi possível reler ${oQue}: ${mensagem(e)}`)
    }
    return lerTudo().then(
      (lida): Fim => {
        if (ultima.current !== esta) return 'outra'
        if (lida.daCopia && aposMudar && naTela.current) {
          if (lida.erro !== undefined) naoLeu(lida.erro)
          return 'copia'
        }
        mostrar(lida)
        if (!manterFalha) setFalha(null)
        return lida.daCopia ? 'copia' : 'servidor'
      },
      (e: unknown): Fim => {
        if (ultima.current !== esta) return 'outra'
        if (naTela.current) naoLeu(e)
        else setCarga({ fase: 'erro', mensagem: mensagem(e) })
        return 'falhou'
      },
    )
  }, [lerTudo, mostrar, oQue])

  /** Lê de novo. Responde se a leitura falhou sendo ainda a mais recente. */
  const reler = useCallback((manterFalha = false): Promise<boolean> =>
    lerDeNovo(manterFalha, false).then(fim => fim === 'falhou'), [lerDeNovo])

  // A casca mantém a tela montada e escondida: ler só quando ela está aberta, e reler quando a
  // página volta a ficar visível (outra aba, o iPhone desbloqueado).
  useEffect(() => {
    if (!aberta) return
    reler()
    const aoVoltar = () => { if (document.visibilityState === 'visible') reler() }
    document.addEventListener('visibilitychange', aoVoltar)
    return () => document.removeEventListener('visibilitychange', aoVoltar)
  }, [aberta, reler])

  // A outra pessoa mexe com a tela aberta: o carimbo é barato, a leitura só vem quando ele muda. Não
  // mexe no que se digita (o campo não é dos dados) e não pergunta com uma mudança no caminho, que
  // relê sozinha; a primeira volta relê sempre, porque o carimbo da abertura não se conhece. Uma
  // falha aqui (do carimbo ou da leitura) não avisa nem apaga um aviso: a próxima volta tenta de novo.
  useEffect(() => {
    if (!aberta || !carimbo) return
    let visto: string | null = null
    let vale = true   // um carimbo que chega depois de `ler` mudar pediria a leitura de antes, por cima da nova
    const olhar = () => {
      if (document.visibilityState !== 'visible' || emCurso.current > 0 || !naTela.current) return
      carimbo().then(async atual => {
        if (!vale || atual === visto || emCurso.current > 0) return
        // Uma leitura que falhou, ou que caiu na cópia, fica para a próxima volta: só o servidor tem este carimbo.
        const fim = await lerDeNovo(true, false)
        if (fim === 'servidor' || fim === 'outra') visto = atual
      }, () => {})
    }
    const relogio = setInterval(olhar, INTERVALO)
    return () => {
      vale = false
      clearInterval(relogio)
    }
  }, [aberta, carimbo, lerDeNovo])

  // A fila da pessoa esvaziou (a última mudança foi enviada, ou recusada): o servidor tem tudo o que a
  // tela mostrava da cópia, e ela relê dele. Com mudança ainda na fila, a tela fica com a cópia.
  useEffect(() => {
    if (!aberta || !guardada) return
    return aoMudarAFila(() => {
      void naFilaDe(guardada.pessoa).then(fila => { if (fila.length === 0) void reler() }, () => {})
    })
  }, [aberta, guardada, reler])

  // Cada mudança vai ao servidor e depois relê tudo, com a ordem do servidor e o que a outra pessoa
  // tenha mudado; se falhar, relê também (o que se mudou pode ter sido apagado do outro lado).
  // Uma mudança com `antes` já aparece no toque; a releitura confirma ou desfaz. Sem rede, a mudança
  // falha e a releitura também: aí a tela volta ao que mostrava antes do toque, em vez de ficar com
  // uma mudança que não aconteceu (df-8x0m.23.22.7).
  // Numa tela com cópia, a mudança com `antes` e `naFila` não espera o servidor nem chama `acao`: fica
  // na tela, vai para a fila (que a envia quando há rede; a tela relê quando a fila esvazia) e é refeita
  // na cópia, com `antes`, para a página recarregada e a outra tela do recurso a verem. A que vai direto
  // ao servidor é refeita na cópia quando ele a aceita: a leitura seguinte pode cair na cópia.
  // `depois` é o que a tela faz quando a mudança está feita (fechar o formulário, voltar ao índice): guardada na
  // fila e na cópia, que é de onde a tela que aparece a seguir vai ler; ou aceita pelo servidor, quando foi direto
  // a ele. Recusada, `depois` não roda.
  const alterar = useCallback((acao: () => Promise<unknown>, antes?: (valor: T) => T, naFila?: Mudanca, depois?: () => void) => {
    setFalha(null)
    ++ultima.current   // uma leitura pedida antes do toque e respondida depois não desfaz a mudança
    const anterior = antes ? naTela.current : null
    const mudada = anterior && antes ? { ...anterior, valor: antes(anterior.valor) } : null
    if (mudada) mostrar(mudada)
    const pelaRede = () => {
      setPendentes(n => n + 1)
      emCurso.current += 1
      const feita = guardada ? mudarDireto(guardada, acao, antes) : acao()
      feita
        .then(() => {
          depois?.()
          return lerDeNovo(false, true)
        }, async (e: unknown) => {
          setFalha(mensagem(e))
          if (await lerDeNovo(true, false) === 'falhou' && anterior) mostrar(anterior)
        })
        .finally(() => {
          emCurso.current -= 1
          setPendentes(n => n - 1)
        })
    }
    if (!naFila || !guardada || !antes || !mudada) {
      pelaRede()
      return
    }
    // A fila antes da cópia: se a página morrer entre as duas, a mudança que a cópia não mostra ainda é
    // enviada; ao contrário, a cópia mostraria uma mudança que nunca sairia. A cópia que não grava não
    // segura a mudança, que já está na fila; a fila que não guarda manda a mudança como numa tela sem cópia.
    const guardar = async (): Promise<boolean> => {
      try {
        await enfileirar(guardada.pessoa, naFila)
      } catch {
        return false
      }
      await mudarPartes(guardada, antes).catch(() => undefined)
      return true
    }
    const guardou = aCaminhoDaFila.current.then(guardar)
    aCaminhoDaFila.current = guardou.then(() => undefined)
    void guardou.then(naFilaENaCopia => {
      if (naFilaENaCopia) depois?.()
      else pelaRede()
    })
  }, [lerDeNovo, mostrar, guardada])

  /** A primeira carga falhou: volta ao esqueleto e lê de novo. */
  const tentar = useCallback(() => { setCarga({ fase: 'carregando' }); reler() }, [reler])

  return { carga, ocupado: pendentes > 0, falha, reler, alterar, tentar, daCopia: origem.daCopia, lidaEm: origem.lidaEm }
}
