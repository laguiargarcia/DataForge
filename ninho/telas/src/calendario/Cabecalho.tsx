import type { ReactNode } from 'react'

/** O alto de uma tela do calendário: o nome dela, o que o completa (`sub`, a data) e, à direita, os botões; embaixo, o `filtro` e, na
 * Semana, os `dias`. O `aviso` fica à vista sob ele, também com a tela rolada. */
type Props = Readonly<{ titulo: string; sub?: string; filtro: ReactNode; dias?: ReactNode; aviso?: ReactNode; children: ReactNode }>

export function Cabecalho({ titulo, sub, filtro, dias, aviso, children }: Props) {
  return (
    <header className="sticky top-0 z-10 bg-fundo pt-[max(16px,env(safe-area-inset-top))] pb-2 px-[18px]">
      <div className="max-w-[444px] mx-auto min-h-[52px] flex items-center gap-1">
        <div className="flex-1 min-w-0">
          <h1 className="m-0 py-0.5 -my-0.5 truncate font-titulo text-[27px] leading-[1.1] font-bold text-acento">{titulo}</h1>
          {sub && <p className="m-0 mt-[3px] text-[14px] leading-[1.3] font-semibold text-secundario">{sub}</p>}
        </div>
        {children}
      </div>
      {filtro}
      {dias}
      {aviso}
    </header>
  )
}
