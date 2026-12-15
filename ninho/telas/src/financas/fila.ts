import { useCallback, useEffect, useState } from 'react'
import type { DeQuem } from './api'

// A fila "para revisar" (df-8ghce.6): o toque em "N para revisar" abre os não revisados de todos os meses no lugar da lista
// do mês. A fila é de quem estava na tela quando abriu: com outra pessoa ela não vale nem por um quadro, e trocar
// "De quem" a fecha. Nunca se liga sozinha ao montar.
export function useFila(deQuem: DeQuem) {
  const [aberta, setAberta] = useState<{ de: DeQuem } | null>(null)
  const fila = aberta !== null && aberta.de === deQuem
  const setFila = useCallback((ligada: boolean) => setAberta(ligada ? { de: deQuem } : null), [deQuem])
  useEffect(() => { setAberta(null) }, [deQuem])
  return { fila, setFila }
}
