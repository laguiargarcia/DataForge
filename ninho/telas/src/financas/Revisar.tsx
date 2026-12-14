import { useEffect, useState } from 'react'
import { lerParaRevisar, type DeQuem } from './api'
import { SEM_DONO } from './deQuem'

// O aviso "N para revisar" no topo de toda parte (df-8ghce.5): só leitura, não filtra nem abre nada (df-8ghce.6).
// Relê como o Avisos: ao abrir, quando a página volta a ficar visível e quando um aplicar termina. Zero, "Sem dono"
// (sem fila) e uma leitura que falha não mostram nada: o aviso é um extra e não derruba o resto da tela.

export const textoParaRevisar = (n: number) => `${n} para revisar`

export function Revisar({ pessoa, aplicados }: Readonly<{ pessoa: DeQuem; aplicados: number }>) {
  const [n, setN] = useState(0)
  const [voltas, setVoltas] = useState(0)   // quantas vezes a página voltou a ficar visível
  useEffect(() => {
    const aoVoltar = () => { if (document.visibilityState === 'visible') setVoltas(v => v + 1) }
    document.addEventListener('visibilitychange', aoVoltar)
    return () => document.removeEventListener('visibilitychange', aoVoltar)
  }, [])
  useEffect(() => {
    let atual = true   // uma resposta velha, de antes de outra releitura, não troca a que já chegou
    if (pessoa === SEM_DONO) setN(0)
    else lerParaRevisar(pessoa).then(lido => { if (atual) setN(lido) }, () => { if (atual) setN(0) })
    return () => { atual = false }
  }, [pessoa, aplicados, voltas])

  if (n <= 0) return null
  return <p role="status" className="m-0 px-1 text-[14px] font-medium text-secundario">{textoParaRevisar(n)}</p>
}
