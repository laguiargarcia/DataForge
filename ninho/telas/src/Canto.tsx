import { createContext, useContext } from 'react'
import { Logo } from './Logo'

// O canto direito do cabeçalho de cada tela (df-kzeez): a engrenagem que abre os Ajustes e o logo. Os
// Ajustes são da casca (src/Ajustes.tsx), que dá aqui como abri-los e como voltar a eles; fora da casca
// (um teste de componente) não há engrenagem.

/** O que a casca dá às telas sobre os Ajustes. `parte`: a parte de Finanças que os Ajustes pediram
 * (`vez` muda a cada pedido, para o mesmo pedido de novo valer). */
export type Ajustes = {
  /** O módulo da tela inicial: aberto nela, o Painel não tem para onde voltar. */
  inicial: string | undefined
  abrir: () => void
  /** O voltar de uma página aberta pelos Ajustes: vai à tela inicial com os Ajustes abertos por cima. */
  voltarAosAjustes: () => void
  parte: { id: string; vez: number } | null
}
export const AjustesDaCasca = createContext<Ajustes | null>(null)

const Engrenagem = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
  </svg>
)

/** A engrenagem (um alvo de 44 px, no tom secundário) e o logo, lado a lado. Abaixo de 360 px (o iPhone de
 * 320 px) o logo sai do canto: com ele, um título como "Investimentos" não caberia nem a 24 px. */
export function Canto() {
  const ajustes = useContext(AjustesDaCasca)
  return (
    <div className="shrink-0 flex items-center gap-1">
      {ajustes && (
        <button type="button" aria-label="Ajustes" onClick={ajustes.abrir}
          className="w-11 h-11 rounded-[999px] flex items-center justify-center text-secundario">
          <Engrenagem />
        </button>
      )}
      <span className="hidden min-[360px]:block"><Logo /></span>
    </div>
  )
}

const SetaVoltar = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6" /></svg>
)

/** O botão de voltar do cabeçalho, de 44 px: só a seta, ou a seta e o `texto` de para onde volta. */
export function BotaoVoltar({ rotulo, texto, aoVoltar }: Readonly<{ rotulo: string; texto?: string; aoVoltar: () => void }>) {
  return (
    <button type="button" aria-label={rotulo} onClick={aoVoltar}
      className={`h-11 -ml-2 shrink-0 rounded-[999px] flex items-center justify-center text-acento ${texto ? 'pr-3 font-semibold' : 'w-11'}`}>
      <SetaVoltar />{texto}
    </button>
  )
}

/** O cabeçalho de uma página aberta pelos Ajustes (uma parte de Finanças, o Painel): numa linha o voltar
 * para eles e o canto, na outra o título, que assim tem a largura toda até no iPhone de 320 px. */
export function TituloDosAjustes({ titulo, aoVoltar }: Readonly<{ titulo: string; aoVoltar: () => void }>) {
  return (
    <>
      <div className="flex items-center justify-between gap-2">
        <BotaoVoltar rotulo="Voltar para os ajustes" texto="Ajustes" aoVoltar={aoVoltar} />
        <Canto />
      </div>
      <h1 className={CLASSE_TITULO}>{titulo}</h1>
    </>
  )
}

/** O título de uma tela: grande, e um pouco menor nas telas estreitas, para caber ao lado do canto. */
export const CLASSE_TITULO = 'm-0 min-w-0 font-titulo text-[clamp(24px,7vw,30px)] leading-tight font-bold text-acento'
