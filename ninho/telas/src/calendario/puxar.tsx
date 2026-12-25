import { useEffect, useState, type PointerEvent as ToqueReact, type ReactNode } from 'react'
import type { ItemDoDia } from './api'

// Arrastar um afazer sem data pelos dois tracinhos até um dia (df-8j22x.23). O dia que o recebe é o elemento com `data-dia`
// embaixo do dedo. Só com o dedo ou o mouse: o mesmo se faz na folha do item, com um toque nele.

type Ponto = Readonly<{ clientX: number; clientY: number }>
type Puxado = { item: ItemDoDia; dedo: number; x: number; y: number; sobre: string | undefined }

const diaEm = ({ clientX, clientY }: Ponto) => document.elementFromPoint(clientX, clientY)?.closest<HTMLElement>('[data-dia]')?.dataset.dia

const em = (ponto: Ponto) => ({ x: ponto.clientX, y: ponto.clientY, sobre: diaEm(ponto) })

export function usePuxar(aoSoltar: (item: ItemDoDia, dia: string) => void) {
  const [puxado, setPuxado] = useState<Puxado | null>(null)
  // Na janela, e não na linha: ela pode sair da lista com o dedo ainda na tela, se o outro mexeu no item.
  useEffect(() => {
    if (!puxado) return
    const mover = (e: PointerEvent) => { if (e.pointerId === puxado.dedo) setPuxado({ ...puxado, ...em(e) }) }
    const largar = (e: PointerEvent) => { if (e.pointerId === puxado.dedo) setPuxado(null) }
    const soltar = (e: PointerEvent) => {
      largar(e)
      const dia = e.pointerId === puxado.dedo ? diaEm(e) : undefined
      if (dia) aoSoltar(puxado.item, dia)
    }
    globalThis.addEventListener('pointermove', mover)
    globalThis.addEventListener('pointerup', soltar)
    globalThis.addEventListener('pointercancel', largar)
    return () => {
      globalThis.removeEventListener('pointermove', mover)
      globalThis.removeEventListener('pointerup', soltar)
      globalThis.removeEventListener('pointercancel', largar)
    }
  }, [puxado, aoSoltar])
  const pousar = (item: ItemDoDia, e: ToqueReact) => {
    if (e.isPrimary && e.button === 0) setPuxado({ item, dedo: e.pointerId, ...em(e) })   // um segundo dedo não troca o que se arrasta
  }
  return {
    /** O dia que receberia o item se o dedo o soltasse agora. */
    sobre: puxado?.sobre,
    /** Os dois tracinhos do fim da linha. */
    tracinhos: (item: ItemDoDia): ReactNode => (
      <span aria-hidden="true" data-testid="tracinhos" onPointerDown={e => pousar(item, e)}
        className="size-11 -mr-3 shrink-0 grid place-items-center text-secundario touch-none select-none [-webkit-touch-callout:none] cursor-grab">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M5 9h14M5 15h14" /></svg>
      </span>
    ),
    /** O item segue o dedo, bem acima dele: junto, taparia os dias. */
    fantasma: puxado && (
      <div aria-hidden="true" data-testid="fantasma" style={{ left: puxado.x, top: puxado.y }}
        className="fixed z-40 -translate-x-1/2 -translate-y-[calc(100%+56px)] max-w-[240px] px-4 py-2.5 rounded-[16px] bg-marca font-semibold truncate pointer-events-none select-none">
        {puxado.item.titulo}
      </div>
    ),
  }
}
