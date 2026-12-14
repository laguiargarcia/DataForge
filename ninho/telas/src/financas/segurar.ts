import { useEffect, useRef, type MouseEvent, type PointerEvent } from 'react'

// Segurar o dedo (ou o botão do mouse) parado sobre um elemento por meio segundo (df-66255). O dedo que anda
// está rolando a página, e o navegador cancela o toque: nada dispara.

export const TEMPO_DE_SEGURAR = 500
const FOLGA = 10   // px que o dedo pode tremer sem deixar de estar parado

/** `toques` vai no elemento; `segurou()` diz, uma vez, se o clique que chega é o fim de um segurar (e não vale como toque). */
export function useSegurar(aoSegurar: (() => void) | undefined) {
  const relogio = useRef<number | undefined>(undefined)
  const segurou = useRef(false)
  const inicio = useRef({ x: 0, y: 0, dedo: false })
  const soltar = () => { window.clearTimeout(relogio.current); relogio.current = undefined }
  useEffect(() => soltar, [])
  return {
    segurou: () => { const sim = segurou.current; segurou.current = false; return sim },
    toques: {
      onPointerDown: (e: PointerEvent) => {
        soltar()
        segurou.current = false
        if (!aoSegurar || e.button > 0) return
        inicio.current = { x: e.clientX, y: e.clientY, dedo: e.pointerType !== 'mouse' }
        relogio.current = window.setTimeout(() => { relogio.current = undefined; segurou.current = true; aoSegurar() }, TEMPO_DE_SEGURAR)
      },
      onPointerMove: (e: PointerEvent) => {
        if (Math.hypot(e.clientX - inicio.current.x, e.clientY - inicio.current.y) > FOLGA) soltar()
      },
      onPointerUp: soltar,
      onPointerLeave: soltar,
      onPointerCancel: soltar,
      // O Android abre o menu de contexto no toque longo: aqui o toque longo é o segurar.
      onContextMenu: (e: MouseEvent) => { if (aoSegurar && inicio.current.dedo) e.preventDefault() },
    },
  }
}
