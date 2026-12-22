import { useCallback, useEffect, useRef, useState } from 'react'

// O que uma tela de módulo lê do servidor e como ela muda (df-8x0m.23.22.3): comum à Lista e aos
// Desejos. Os dados são dos dois: lidos ao abrir a tela e de novo cada vez que ela ou a página volta
// a aparecer, porque a outra pessoa pode ter mexido. Precisa de rede: sem guarda local nem fila
// (df-8x0m.23.8).

export type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

export const mensagem = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** De quanto em quanto tempo uma tela com `carimbo` pergunta se algo mudou (df-7xeyb). */
export const INTERVALO = 10_000

/** Lê com `ler` (uma função estável, do módulo) enquanto a tela está `aberta`; `oQue` entra no aviso
 * de uma releitura que falha ("Não foi possível reler <oQue>: ..."). Com `carimbo` (estável também),
 * a cada INTERVALO com a página visível pergunta o carimbo e relê quando ele mudou. */
export function useDados<T>(aberta: boolean, ler: () => Promise<T>, oQue: string, carimbo?: () => Promise<string>) {
  const [carga, setCarga] = useState<Carga<T>>({ fase: 'carregando' })
  // Quantas mudanças ainda estão no caminho: a tela fica ocupada até a última voltar, não só a primeira.
  const [pendentes, setPendentes] = useState(0)
  const [falha, setFalha] = useState<string | null>(null)
  // Só a leitura mais recente vale: uma resposta atrasada não apaga outra mais nova nem uma mudança
  // feita depois que ela foi pedida (alterar também conta).
  const ultima = useRef(0)
  const carregou = useRef(false)
  const emCurso = useRef(0)   // as mudanças no caminho, para o carimbo não ler no meio delas

  // Com os dados já na tela, uma releitura que falha (o iPhone desbloqueado com a rede ainda voltando)
  // mantém o que está lá e mostra o aviso; o estado de erro com "Tentar de novo" é só para a primeira
  // carga. Uma releitura boa tira o aviso, salvo quando ela fecha uma mudança que falhou (`manterFalha`).
  // Responde se a leitura falhou sendo ainda a mais recente (quem pediu pode ter o que desfazer).
  const reler = useCallback((manterFalha = false): Promise<boolean> => {
    const esta = ++ultima.current
    let falhou = false
    return ler().then(
      valor => {
        if (ultima.current !== esta) return
        carregou.current = true
        setCarga({ fase: 'ok', valor })
        if (!manterFalha) setFalha(null)
      },
      e => {
        if (ultima.current !== esta) return
        falhou = true
        if (!carregou.current) setCarga({ fase: 'erro', mensagem: mensagem(e) })
        else if (!manterFalha) setFalha(`Não foi possível reler ${oQue}: ${mensagem(e)}`)
      },
    ).then(() => falhou)
  }, [ler, oQue])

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
      if (document.visibilityState !== 'visible' || emCurso.current > 0 || !carregou.current) return
      carimbo().then(async atual => {
        if (!vale || atual === visto || emCurso.current > 0) return
        if (!await reler(true)) visto = atual   // uma leitura que falhou fica para a próxima volta
      }, () => {})
    }
    const relogio = setInterval(olhar, INTERVALO)
    return () => {
      vale = false
      clearInterval(relogio)
    }
  }, [aberta, carimbo, reler])

  // Cada mudança vai ao servidor e depois relê tudo, com a ordem do servidor e o que a outra pessoa
  // tenha mudado; se falhar, relê também (o que se mudou pode ter sido apagado do outro lado).
  // Uma mudança com `antes` já aparece no toque; a releitura confirma ou desfaz. Sem rede, a mudança
  // falha e a releitura também: aí a tela volta ao que mostrava antes do toque, em vez de ficar com
  // uma mudança que não aconteceu (df-8x0m.23.22.7).
  const alterar = useCallback((acao: () => Promise<unknown>, antes?: (valor: T) => T) => {
    setPendentes(n => n + 1)
    emCurso.current += 1
    setFalha(null)
    ++ultima.current   // uma leitura pedida antes do toque e respondida depois não desfaz a mudança
    let anterior: Carga<T> | null = null
    if (antes) {
      setCarga(c => {
        if (c.fase !== 'ok') return c
        anterior = c
        return { fase: 'ok', valor: antes(c.valor) }
      })
    }
    acao()
      .then(() => reler(), async (e: unknown) => {
        setFalha(mensagem(e))
        if (await reler(true) && anterior) setCarga(anterior)
      })
      .finally(() => {
        emCurso.current -= 1
        setPendentes(n => n - 1)
      })
  }, [reler])

  /** A primeira carga falhou: volta ao esqueleto e lê de novo. */
  const tentar = useCallback(() => { setCarga({ fase: 'carregando' }); reler() }, [reler])

  return { carga, ocupado: pendentes > 0, falha, reler, alterar, tentar }
}
