import { useEffect, useState } from 'react'
import { lerParaRevisar, type DeQuem } from './api'
import { SEM_DONO } from './deQuem'

// A contagem "N para revisar" (df-8ghce.5; o toque nela abre a fila, df-8ghce.6). O Avisos a mostra
// na linha de quando é o dado, sem altura própria. Relê como o Avisos: ao abrir, quando a página volta a ficar
// visível, quando um aplicar termina e quando uma marca de revisado é gravada ou desfeita. Zero, "Sem dono" (sem fila) e uma leitura que falha dão 0: o aviso é um
// extra e não derruba o resto da tela.

/** O trecho que vai ao lado da frase de quando é o dado; vazio quando não há o que revisar. */
export const textoParaRevisar = (n: number) => (n > 0 ? `· ${n} para revisar` : '')

export function useParaRevisar(pessoa: DeQuem, aplicados: number, esperando: boolean): number {
  const [n, setN] = useState(0)
  const [voltas, setVoltas] = useState(0)   // quantas vezes a página voltou a ficar visível
  useEffect(() => {
    const aoVoltar = () => { if (document.visibilityState === 'visible') setVoltas(v => v + 1) }
    document.addEventListener('visibilitychange', aoVoltar)
    return () => document.removeEventListener('visibilitychange', aoVoltar)
  }, [])
  useEffect(() => {
    let atual = true   // uma resposta velha, de antes de outra releitura, não troca a que já chegou
    if (esperando) return undefined   // a escolha do endereço ainda não foi conferida com a lista de pessoas
    if (pessoa === SEM_DONO) setN(0)
    else lerParaRevisar(pessoa).then(lido => { if (atual) setN(lido) }, () => { if (atual) setN(0) })
    return () => { atual = false }
  }, [pessoa, aplicados, voltas, esperando])
  return n
}
