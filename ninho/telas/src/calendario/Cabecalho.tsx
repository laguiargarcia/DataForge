import type { ReactNode } from 'react'

/** O alto de uma tela do calendário: o nome dela, o que o completa (`sub`, a data) e, à direita, os botões; embaixo, o `filtro` e, na
 * Semana e em Sem data, os `dias`. O nome nunca quebra nem se corta: sem lugar ao lado dele, num celular estreito, os botões descem uma linha. O `aviso` fica à vista sob ele, também com a tela rolada. */
type Props = Readonly<{ titulo: string; sub?: string; filtro: ReactNode; dias?: ReactNode; aviso?: ReactNode; children: ReactNode }>

export function Cabecalho({ titulo, sub, filtro, dias, aviso, children }: Props) {
  return (
    <header className="sticky top-0 z-10 bg-fundo pt-[max(16px,env(safe-area-inset-top))] pb-2 px-[18px]">
      <div className="max-w-[444px] mx-auto min-h-[52px] flex flex-wrap items-center gap-1">
        <div className="flex-1 min-w-min">
          <h1 className="m-0 whitespace-nowrap font-titulo text-[27px] leading-[1.1] font-bold text-acento">{titulo}</h1>
          {sub && <p className="m-0 mt-[3px] text-[14px] leading-[1.3] font-semibold text-secundario">{sub}</p>}
        </div>
        <div className="ml-auto flex items-center gap-1">{children}</div>
      </div>
      {filtro}
      {dias}
      {aviso}
    </header>
  )
}
