import { useContext, useEffect, useRef, type TouchEvent } from 'react'
import { ModuloDaTela, temCamada } from './voltar'

// As partes de uma tela (df-75a62): as de Finanças na linha (Transações, Resumo, Investimentos) e os tipos de
// lista (Compras, Desejos). A linha de pílulas troca de parte num toque; deslizar o dedo de lado no conteúdo
// troca para a vizinha. Ao trocar, a página volta ao alto e a parte entra do lado de onde veio.

export type Parte<T extends string> = Readonly<{ id: T; rotulo: string }>

/** Quanto o dedo anda de lado (px) para valer um deslizar. */
const DISTANCIA = 60

/** Para que lado um gesto leva: 1 (o dedo foi para a esquerda: a parte seguinte), -1 (para a direita: a
 * anterior), 0 (curto demais, ou mais de pé do que deitado: é uma rolagem). */
export const ladoDoGesto = (dx: number, dy: number) =>
  Math.abs(dx) >= DISTANCIA && Math.abs(dx) > 2 * Math.abs(dy) ? -Math.sign(dx) : 0

/** Um gesto que começa num campo, ou dentro de algo que já rola de lado (a linha das partes), é dele. */
function deOutro(alvo: EventTarget, tela: Element) {
  for (let el = alvo instanceof Element ? alvo : null; el && el !== tela; el = el.parentElement) {
    if (el.matches('input, textarea, select')) return true
    if (el.scrollWidth > el.clientWidth && ['auto', 'scroll'].includes(getComputedStyle(el).overflowX)) return true
  }
  return false
}

/** O gesto e a entrada de uma parte: `conteudo` é o que entra deslizando, `gesto` vai no elemento que ouve o
 * dedo. Com uma camada aberta no módulo (uma lista, um detalhe, uma parte dos Ajustes; src/voltar.ts) o
 * gesto não troca nada. */
export function useTrocaDePartes<T extends string>(partes: readonly Parte<T>[], atual: T, escolher: (id: T) => void) {
  const modulo = useContext(ModuloDaTela)
  const conteudo = useRef<HTMLDivElement>(null)
  const inicio = useRef<{ x: number; y: number } | null>(null)
  const indice = partes.findIndex(p => p.id === atual)
  const anterior = useRef(indice)
  useEffect(() => {
    const de = anterior.current
    anterior.current = indice
    if (de === indice) return
    window.scrollTo(0, 0)
    const el = conteudo.current
    // Sem animação fora de um navegador (o jsdom não tem `animate`) e para quem pede menos movimento.
    if (de < 0 || indice < 0 || !el?.animate || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    // Anda pelo `left` de um relative, não por transform: um transform prenderia os fixos de dentro (o "+ Nova lista").
    const lado = Math.sign(indice - de) * 48
    el.animate([{ position: 'relative', left: `${lado}px`, opacity: 0 }, { position: 'relative', left: '0', opacity: 1 }],
      { duration: 200, easing: 'ease-out' })
  }, [indice])
  const gesto = {
    onTouchStart: (e: TouchEvent) => {
      const t = e.touches[0]
      inicio.current = e.touches.length === 1 && !deOutro(e.target, e.currentTarget) ? { x: t.clientX, y: t.clientY } : null
    },
    onTouchEnd: (e: TouchEvent) => {
      const de = inicio.current
      inicio.current = null
      if (!de || indice < 0 || temCamada(modulo)) return
      const t = e.changedTouches[0]
      const lado = ladoDoGesto(t.clientX - de.x, t.clientY - de.y)
      const vizinha = lado === 0 ? undefined : partes[indice + lado]
      if (vizinha) escolher(vizinha.id)
    },
  }
  return { conteudo, gesto }
}

type LinhaProps<T extends string> = Readonly<{ rotulo: string; partes: readonly Parte<T>[]; atual: T; escolher: (id: T) => void }>

/** A linha de pílulas das partes. Não cabendo em 320 px, anda para o lado, e a parte aberta fica à vista; o
 * respiro (p-1 com margem negativa) deixa o anel de foco inteiro, que o overflow cortaria. */
export function LinhaDePartes<T extends string>({ rotulo, partes, atual, escolher }: LinhaProps<T>) {
  const linha = useRef<HTMLElement>(null)
  useEffect(() => {
    linha.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [atual])
  return (
    <nav ref={linha} className="flex overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden -mx-1 px-1 py-1 -mb-1" aria-label={rotulo}>
      {partes.map(({ id, rotulo: nome }) => (
        <button key={id} type="button" aria-current={id === atual ? 'page' : undefined} onClick={() => escolher(id)}
          className={`h-11 px-2 rounded-[999px] font-semibold shrink-0 ${id === atual ? 'bg-marca text-texto' : 'text-secundario'}`}>
          {nome}
        </button>
      ))}
    </nav>
  )
}
