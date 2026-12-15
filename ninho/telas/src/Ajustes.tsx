import { useEffect, useId, useState, type ReactNode } from 'react'
import { BotaoVoltar, Bolinha, CLASSE_TITULO } from './Canto'
import { Logo } from './Logo'

// Os Ajustes (df-kzeez, aprovado por Lucas em 2026-12-14): o que não é de uso diário sai da barra e das
// partes de Finanças e fica aqui, atrás da engrenagem do cabeçalho de cada tela (src/Canto.tsx). Finanças:
// Categorias, Conferência e Extratos, para quem tem o módulo, e "Ver as finanças de", só para o admin (df-hncv6); Casa: o Painel, só para o admin; Conta: quem
// entrou e o Sair, com os dois toques. Os Ajustes cobrem a tela, sem a barra, e fecham pelo Voltar ou pelo
// voltar do celular (src/voltar.ts). Uma parte que pede atenção (a Conferência com diferença; df-fjyxz) tem a
// bolinha ao lado do nome, a mesma da engrenagem.

/** Quanto (ms) o "Sair?" espera pelo segundo toque antes de voltar a "Sair". */
export const PRAZO_SAIR = 4000

/** As partes de Finanças que ficam nos Ajustes, na ordem em que aparecem; `alerta`: o que a bolinha quer dizer. */
export const PARTES_DOS_AJUSTES = [
  { id: 'categorias', rotulo: 'Categorias', sub: 'O dicionário e as regras' },
  { id: 'conferencia', rotulo: 'Conferência', sub: 'Os saldos entre coletas', alerta: 'A diferença acumulada não fecha.' },
  { id: 'extratos', rotulo: 'Extratos', sub: 'Os PDFs dos bancos' },
  { id: 'historico', rotulo: 'O que mudou', sub: 'As mudanças de categorias e correções' },
] as const

const Seta = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
)

function Secao({ titulo, children }: Readonly<{ titulo: string; children: ReactNode }>) {
  return (
    <section aria-label={titulo} className="flex flex-col gap-1">
      <h2 className="m-0 px-1 text-[14px] font-semibold text-secundario">{titulo}</h2>
      <ul className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">{children}</ul>
    </section>
  )
}

function Item({ rotulo, sub, alerta, aoTocar }: Readonly<{ rotulo: string; sub: string; alerta?: string; aoTocar: () => void }>) {
  const aviso = useId()
  return (
    <li className="border-b border-linha last:border-b-0">
      <button type="button" onClick={aoTocar} aria-label={rotulo} aria-describedby={alerta ? aviso : undefined}
        className="w-full min-h-14 px-4 py-2 flex items-center gap-3 text-left">
        <span className="flex-1 min-w-0 flex flex-col">
          <span className="font-semibold flex items-center gap-2">
            {rotulo}
            {alerta && <Bolinha />}
            {alerta && <span id={aviso} hidden>{alerta}</span>}
          </span>
          <span className="text-[14px] text-secundario">{sub}</span>
        </span>
        <span className="shrink-0 text-secundario"><Seta /></span>
      </button>
    </li>
  )
}

/** O Sair: o primeiro toque pede a confirmação no próprio botão, que volta ao normal sozinho; o segundo sai. */
function Sair({ aoSair }: Readonly<{ aoSair: () => void }>) {
  const [saindo, setSaindo] = useState(false)
  useEffect(() => {
    if (!saindo) return
    const prazo = setTimeout(() => setSaindo(false), PRAZO_SAIR)
    return () => clearTimeout(prazo)
  }, [saindo])
  return (
    <>
      <button type="button" onClick={() => (saindo ? aoSair() : setSaindo(true))}
        className={`h-11 px-5 rounded-[999px] font-semibold shrink-0 ${saindo ? 'bg-alerta-fundo text-alerta' : 'bg-fundo text-texto'}`}>
        {saindo ? 'Sair?' : 'Sair'}
      </button>
      {/* Para quem ouve a tela: o que o "Sair?" quer dizer. */}
      <span aria-live="polite" className="sr-only">{saindo ? 'Toque em Sair de novo para confirmar.' : ''}</span>
    </>
  )
}

/** A escolha do admin de ver as finanças de outra pessoa (src/financas/deQuem.ts): valor vazio é quem entrou. */
type VerComo = Readonly<{ opcoes: { valor: string; rotulo: string }[]; valor: string; escolher: (valor: string) => void }>

type Props = Readonly<{
  nome: string; financas: boolean; painel: boolean
  /** As partes que pedem atenção (src/Canto.tsx::Ajustes): o item delas ganha a bolinha. */
  alertas: ReadonlySet<string>
  /** Só para o admin com o módulo Finanças. */
  verComo?: VerComo
  fechar: () => void; abrirParte: (id: string) => void; abrirPainel: () => void; sair: () => void
}>

export function Ajustes({ nome, financas, painel, alertas, verComo, fechar, abrirParte, abrirPainel, sair }: Props) {
  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto flex items-center gap-2">
          <BotaoVoltar rotulo="Voltar" aoVoltar={fechar} />
          <h1 className={`${CLASSE_TITULO} flex-1`}>Ajustes</h1>
          <Logo />
        </div>
      </header>

      <main className="max-w-[480px] mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-4">
        {financas && (
          <Secao titulo="Finanças">
            {PARTES_DOS_AJUSTES.map(p => (
              <Item key={p.id} rotulo={p.rotulo} sub={p.sub} alerta={'alerta' in p && alertas.has(p.id) ? p.alerta : undefined}
                aoTocar={() => abrirParte(p.id)} />
            ))}
            {verComo && (
              <li>
                <label className="min-h-14 px-4 py-2 flex items-center justify-between gap-3">
                  <span className="min-w-0 flex flex-col">
                    <span className="font-semibold">Ver as finanças de</span>
                    <span className="text-[14px] text-secundario">As de outra pessoa, só para ler</span>
                  </span>
                  <select value={verComo.valor} onChange={e => verComo.escolher(e.target.value)}
                    className="h-11 min-w-0 rounded-[10px] bg-faixa px-3 font-medium text-texto">
                    {verComo.opcoes.map(o => <option key={o.valor} value={o.valor}>{o.rotulo}</option>)}
                  </select>
                </label>
              </li>
            )}
          </Secao>
        )}
        {painel && (
          <Secao titulo="Casa">
            <Item rotulo="Painel" sub="De quem é cada conta, backup e deploy" aoTocar={abrirPainel} />
          </Secao>
        )}
        <section aria-label="Conta" className="flex flex-col gap-1">
          <h2 className="m-0 px-1 text-[14px] font-semibold text-secundario">Conta</h2>
          <div className="rounded-[20px] bg-cartao px-4 py-3 flex items-center justify-between gap-3">
            <span className="min-w-0 break-words">Entrou como <span className="font-semibold">{nome}</span></span>
            <Sair aoSair={sair} />
          </div>
        </section>
      </main>
    </div>
  )
}
