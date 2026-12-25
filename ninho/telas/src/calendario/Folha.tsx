import { useEffect, useRef, type PointerEvent, type ReactNode, type RefObject } from 'react'
import { useFolgaDoTeclado } from '../listas'
import { animar } from '../partes'
import { useVoltar } from '../voltar'

// A folha que sobe de baixo (df-8j22x.18): desce com o dedo na alça, com um toque fora dela, com Esc e com o voltar do
// celular. É um <dialog>, que já prende o foco e esconde a tela de trás do leitor de tela. Presa, nada disso a fecha: quem
// a abriu está à espera de uma resposta que precisa dela.

const DESCE = 90   // px que o dedo puxa para a folha descer; menos que isso, ela volta

type Props = Readonly<{
  rotulo: string
  aoFechar: () => void
  /** Não fecha por enquanto. */
  presa?: boolean
  /** Onde o foco começa: num campo, o teclado abre junto. */
  foco?: RefObject<HTMLElement | null>
  children: ReactNode
}>

export function Folha({ rotulo, aoFechar, presa = false, foco, children }: Props) {
  const dialogo = useRef<HTMLDialogElement>(null)
  const veu = useRef<HTMLButtonElement>(null)
  const folha = useRef<HTMLDivElement>(null)
  const dedo = useRef<number | null>(null)   // onde ele pousou na alça
  const puxado = useRef(0)
  const teclado = useFolgaDoTeclado()
  useVoltar(true, () => !presa && aoFechar())

  useEffect(() => {
    const antes = document.activeElement
    const pagina = document.documentElement
    if (!dialogo.current?.open) dialogo.current?.showModal()
    // No iPhone, o teclado que abre com o campo ainda fora da tela empurra tudo para cima: com foco, a folha já nasce no lugar.
    foco?.current?.focus({ preventScroll: true })
    pagina.style.overflow = 'hidden'   // a tela de trás não rola com o dedo na folha
    void animar(veu.current, [{ opacity: 0 }, { opacity: 1 }], { duration: 250 })
    if (!foco) void animar(folha.current, [{ transform: 'translateY(100%)' }, { transform: 'none' }],
      { duration: 380, easing: 'cubic-bezier(.2,.9,.25,1)' })
    return () => {
      pagina.style.overflow = ''
      if (antes instanceof HTMLElement) antes.focus({ preventScroll: true })
    }
  }, [foco])

  // Trocar o que a folha mostra tira da página o botão tocado: o foco fica nela, e o leitor de tela diz o nome novo.
  const nome = useRef(rotulo)
  useEffect(() => {
    if (nome.current !== rotulo) dialogo.current?.focus({ preventScroll: true })
    nome.current = rotulo
  }, [rotulo])

  const mover = (y: number) => {
    puxado.current = y
    if (folha.current) folha.current.style.transform = y > 0 ? `translateY(${y}px)` : ''
  }
  const descer = () => {
    if (presa) return
    if (folha.current) folha.current.inert = true   // já está fechando: nada mais se envia dela
    void animar(veu.current, [{ opacity: 1 }, { opacity: 0 }], { duration: 180, fill: 'forwards' })
    void animar(folha.current, [{ transform: `translateY(${puxado.current}px)` }, { transform: 'translateY(100%)' }],
      { duration: 200, easing: 'ease-in', fill: 'forwards' }).then(aoFechar)
  }
  const pousar = (e: PointerEvent) => {
    dedo.current = e.clientY
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const puxar = (e: PointerEvent) => {
    if (dedo.current !== null) mover(Math.max(0, e.clientY - dedo.current))
  }
  const soltar = () => {
    if (dedo.current === null) return
    dedo.current = null
    if (puxado.current > DESCE && !presa) return descer()
    void animar(folha.current, [{ transform: `translateY(${puxado.current}px)` }, { transform: 'none' }], { duration: 200, easing: 'ease-out' })
    mover(0)
  }

  return (
    <dialog ref={dialogo} tabIndex={-1} aria-label={rotulo} onCancel={e => { e.preventDefault(); descer() }} onClose={() => { if (presa) dialogo.current?.showModal(); else aoFechar() }}
      className="fixed inset-0 m-0 p-0 outline-none w-full h-full max-w-none max-h-none overflow-hidden bg-transparent font-sans text-[16px] text-texto backdrop:bg-transparent">
      <button ref={veu} type="button" aria-label="Fechar" onClick={descer} className="absolute inset-0 w-full bg-texto/40 touch-none" />
      <div ref={folha} style={{ bottom: teclado, maxHeight: `calc(92dvh - ${teclado}px)` }}
        className="absolute inset-x-0 max-w-[480px] mx-auto rounded-t-[28px] bg-fundo flex flex-col">
        <div data-testid="alca" onPointerDown={pousar} onPointerMove={puxar} onPointerUp={soltar} onPointerCancel={soltar}
          className="h-9 shrink-0 grid place-items-center touch-none cursor-grab">
          <span className="w-[42px] h-[5px] rounded-full bg-secundario/40" />
        </div>
        <div className="overflow-y-auto overscroll-contain px-[18px] pb-[calc(18px+env(safe-area-inset-bottom))]">{children}</div>
      </div>
    </dialog>
  )
}
