import { useEffect, useRef, type MouseEvent, type PointerEvent } from 'react'

// Segurar o dedo (ou o botão do mouse) parado sobre um elemento por meio segundo: nas Transações liga a seleção
// (df-66255), no índice de Compras abre a edição da lista (df-2cxyr). O dedo que anda
// está rolando a página, e o navegador cancela o toque: nada dispara. O Android avisa do toque longo pelo menu de
// contexto, antes do meio segundo e às vezes cancelando o toque: com o dedo, o menu de contexto também é segurar.

export const TEMPO_DE_SEGURAR = 500
const FOLGA = 10   // px que o dedo pode tremer sem deixar de estar parado

/** `toques` vai no elemento; `segurou()` diz, uma vez, se o clique que chega é o fim de um segurar (e não vale como toque). */
export function useSegurar(aoSegurar: (() => void) | undefined) {
  const relogio = useRef<number | undefined>(undefined)
  const segurou = useRef(false)
  const inicio = useRef({ x: 0, y: 0, dedo: false })
  const soltar = () => { window.clearTimeout(relogio.current); relogio.current = undefined }
  const disparar = () => { soltar(); segurou.current = true; aoSegurar?.() }
  useEffect(() => soltar, [])
  return {
    segurou: () => { const sim = segurou.current; segurou.current = false; return sim },
    toques: {
      onPointerDown: (e: PointerEvent) => {
        soltar()
        segurou.current = false
        if (!aoSegurar || e.button > 0) return
        inicio.current = { x: e.clientX, y: e.clientY, dedo: e.pointerType !== 'mouse' }
        relogio.current = window.setTimeout(disparar, TEMPO_DE_SEGURAR)
      },
      onPointerMove: (e: PointerEvent) => {
        if (Math.hypot(e.clientX - inicio.current.x, e.clientY - inicio.current.y) > FOLGA) soltar()
      },
      onPointerUp: soltar,
      onPointerLeave: soltar,
      onPointerCancel: soltar,
      onContextMenu: (e: MouseEvent) => {
        if (!aoSegurar || !inicio.current.dedo) return
        e.preventDefault()
        if (!segurou.current) disparar()
      },
    },
  }
}
