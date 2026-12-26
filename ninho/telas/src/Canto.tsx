import { createContext, useContext, useId } from 'react'
import { Esperam, useSemRede } from './guarda/rede'
import { Logo } from './Logo'

// O canto direito do cabeçalho de cada tela (df-kzeez): a engrenagem que abre os Ajustes e o logo. Os
// Ajustes são da casca (src/Ajustes.tsx), que dá aqui como abri-los e como voltar a eles; fora da casca
// (um teste de componente) não há engrenagem. Uma página aberta pelos Ajustes não tem a engrenagem: o
// voltar dela já leva a eles (df-fjyxz). Enquanto o servidor não responde, o logo dá lugar ao aviso de sem rede
// (df-4x4ht.4): o cabeçalho fica preso no alto de toda tela, e o aviso com ele.

/** O que a casca dá às telas sobre os Ajustes. `parte`: a parte de Finanças que os Ajustes pediram
 * (`vez` muda a cada pedido, para o mesmo pedido de novo valer). */
export type Ajustes = {
  /** O módulo da tela inicial: aberto nela, o Painel não tem para onde voltar. */
  inicial: string | undefined
  abrir: () => void
  /** O voltar de uma página aberta pelos Ajustes: vai à tela inicial com os Ajustes abertos por cima. */
  voltarAosAjustes: () => void
  parte: { id: string; vez: number } | null
  /** As partes dos Ajustes que pedem atenção (df-fjyxz): a engrenagem e o item delas ganham a bolinha. */
  alertas: ReadonlySet<string>
  /** Uma tela diz se uma parte dos Ajustes pede atenção (a Conferência, pelas Finanças). */
  alertar: (parte: string, sim: boolean) => void
}
export const AjustesDaCasca = createContext<Ajustes | null>(null)

const Engrenagem = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
  </svg>
)

/** A bolinha de quem pede atenção (df-fjyxz): pequena, no tom de alerta. Só se vê; quem a põe diz o mesmo em
 * texto pelo aria-describedby. */
export const Bolinha = ({ className = '' }: Readonly<{ className?: string }>) => (
  <span aria-hidden="true" className={`block w-2 h-2 rounded-[999px] bg-alerta ${className}`} />
)

const NuvemCortada = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M22.6 17A5 5 0 0 0 18 10h-1.3a8 8 0 0 0-7-6M5 5a8 8 0 0 0 4 15h9a5 5 0 0 0 1.7-.3" />
    <path d="M2 2l20 20" />
  </svg>
)

/** O logo e, sem rede, o aviso no lugar dele, com quantas mudanças da pessoa esperam o envio. O logo segue lá,
 * invisível, e o aviso fica por cima: o cabeçalho não muda de tamanho quando a rede cai ou volta. Abaixo de 360 px
 * as palavras não cabem ao lado do título, como o logo não cabe: fica só o desenho. Quem lê a tela ouve o texto
 * que `Canto` põe na região de avisos, e não este. */
function LogoOuSemRede({ semRede, esperam }: Readonly<{ semRede: boolean; esperam: number }>) {
  return (
    <>
      {semRede && <span className="shrink-0 text-secundario min-[360px]:hidden"><NuvemCortada /></span>}
      <span className="relative hidden min-[360px]:block">
        <span className={semRede ? 'invisible' : undefined}><Logo /></span>
        {semRede && (
          <span aria-hidden="true" className="absolute inset-y-0 right-0 flex flex-col justify-center items-end whitespace-nowrap text-[13px] leading-tight font-semibold text-secundario">
            Sem rede
            {esperam > 0 && <span className="font-medium">{esperam} a enviar</span>}
          </span>
        )}
      </span>
    </>
  )
}

// O que quem lê a tela ouve do aviso; com rede, nada.
function falado(semRede: boolean, esperam: number): string {
  if (!semRede) return ''
  if (esperam === 0) return 'Sem rede.'
  return esperam === 1 ? 'Sem rede. 1 mudança espera o envio.' : `Sem rede. ${esperam} mudanças esperam o envio.`
}

/** A engrenagem (um alvo de 44 px, no tom secundário) e o logo, lado a lado; com uma parte dos Ajustes pedindo
 * atenção, a engrenagem ganha a bolinha. Abaixo de 360 px (o iPhone de 320 px) o logo sai do canto: com ele, um
 * título como "Investimentos" não caberia nem a 24 px. `engrenagem` false: só o logo (as páginas dos Ajustes).
 * Sem rede até o servidor (src/guarda/rede.ts), o logo dá lugar ao aviso. */
export function Canto({ engrenagem = true }: Readonly<{ engrenagem?: boolean }>) {
  const ajustes = useContext(AjustesDaCasca)
  const aviso = useId()
  const alerta = (ajustes?.alertas.size ?? 0) > 0
  const semRede = useSemRede()
  const esperam = useContext(Esperam)
  return (
    <div className="shrink-0 flex items-center gap-1">
      {engrenagem && ajustes && (
        <button type="button" aria-label="Ajustes" aria-describedby={alerta ? aviso : undefined} onClick={ajustes.abrir}
          className="relative w-11 h-11 rounded-[999px] flex items-center justify-center text-secundario">
          <Engrenagem />
          {alerta && <Bolinha className="absolute top-2 right-2 ring-2 ring-fundo" />}
          {alerta && <span id={aviso} hidden>Há o que conferir nos Ajustes.</span>}
        </button>
      )}
      {/* A região existe desde o começo, para o leitor de tela anunciar o aviso quando ele entra. */}
      <span aria-live="polite" className="sr-only">{falado(semRede, esperam)}</span>
      <LogoOuSemRede semRede={semRede} esperam={esperam} />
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
 * para eles e o logo (sem a engrenagem: o voltar já leva aos Ajustes), na outra o título, que assim tem a
 * largura toda até no iPhone de 320 px. */
export function TituloDosAjustes({ titulo, aoVoltar }: Readonly<{ titulo: string; aoVoltar: () => void }>) {
  return (
    <>
      <div className="flex items-center justify-between gap-2">
        <BotaoVoltar rotulo="Voltar para os ajustes" texto="Ajustes" aoVoltar={aoVoltar} />
        <Canto engrenagem={false} />
      </div>
      <h1 className={CLASSE_TITULO}>{titulo}</h1>
    </>
  )
}

/** O título de uma tela: grande, e um pouco menor nas telas estreitas, para caber ao lado do canto. */
export const CLASSE_TITULO = 'm-0 min-w-0 font-titulo text-[clamp(24px,7vw,30px)] leading-tight font-bold text-acento'
