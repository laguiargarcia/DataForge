import { useEffect, useId, useState, type FormEvent, type ReactNode } from 'react'
import { BotaoVoltar, Bolinha, CLASSE_TITULO } from './Canto'
import { LIMITE_NOME, trocarNome, type Eu } from './eu'
import { Logo } from './Logo'

// Os Ajustes (df-kzeez, aprovado por Lucas em 2026-12-14): o que não é de uso diário sai da barra e das
// partes de Finanças e fica aqui, atrás da engrenagem do cabeçalho de cada tela (src/Canto.tsx). Finanças:
// Categorias, Conferência e Extratos, para quem tem o módulo, e "Ver as finanças de", só para o admin (df-hncv6); Casa: o Painel, só para o admin; Conta: o nome
// de quem entrou, que a própria pessoa troca, e o "Trocar de pessoa" (df-szrn9), com os dois toques, que leva
// ao "Quem é você?". Os Ajustes cobrem a tela, sem a barra, e fecham pelo Voltar ou pelo
// voltar do celular (src/voltar.ts). Uma parte que pede atenção (a Conferência com diferença; df-fjyxz) tem a
// bolinha ao lado do nome, a mesma da engrenagem.

/** Quanto (ms) o "Trocar?" espera pelo segundo toque antes de voltar a "Trocar de pessoa". */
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

/** O Trocar de pessoa: o primeiro toque pede a confirmação no próprio botão, que volta ao normal sozinho; o segundo encerra a sessão. */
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
        {saindo ? 'Trocar?' : 'Trocar de pessoa'}
      </button>
      {/* Para quem ouve a tela: o que o "Trocar?" quer dizer. */}
      <span aria-live="polite" className="sr-only">{saindo ? 'Toque em Trocar de novo para confirmar.' : ''}</span>
    </>
  )
}

/** O nome de quem entrou, num campo: é por ele que a pessoa se acha no "Quem é você?". O Salvar só acende com
 * um nome diferente; a recusa do servidor (um nome que outra pessoa tem) fica sob o campo, com o digitado. */
function Nome({ nome, aoRenomear }: Readonly<{ nome: string; aoRenomear: (eu: Eu) => void }>) {
  const [texto, setTexto] = useState(nome)
  const [gravando, setGravando] = useState(false)
  const [falha, setFalha] = useState<string | null>(null)
  const novo = texto.trim()
  function salvar(evento: FormEvent) {
    evento.preventDefault()
    if (gravando || !novo || novo === nome) return
    setGravando(true)
    setFalha(null)
    trocarNome(novo).then(
      eu => { setTexto(eu.nome); aoRenomear(eu) },
      (e: unknown) => setFalha(e instanceof Error ? e.message : String(e)),
    ).finally(() => setGravando(false))
  }
  return (
    <form onSubmit={salvar} className="flex flex-col gap-2">
      <div className="flex flex-col gap-1">
        <label htmlFor="ajustes-nome" className="text-[14px] text-secundario">Seu nome</label>
        <div className="flex items-center gap-2">
          <input id="ajustes-nome" type="text" value={texto} maxLength={LIMITE_NOME} disabled={gravando} autoComplete="off" autoCapitalize="words"
            enterKeyHint="done" onChange={e => setTexto(e.target.value)}
            className="flex-1 min-w-0 h-11 px-3 rounded-[12px] bg-fundo border border-linha text-texto text-[16px]" />
          <button type="submit" disabled={gravando || !novo || novo === nome}
            className="h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40">
            {gravando ? 'Salvando…' : 'Salvar'}
          </button>
        </div>
      </div>
      {falha && <p role="alert" className="m-0 px-3 py-2 rounded-[12px] bg-alerta-fundo text-alerta">{falha}</p>}
    </form>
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
  aoRenomear: (eu: Eu) => void
}>

export function Ajustes({ nome, financas, painel, alertas, verComo, fechar, abrirParte, abrirPainel, sair, aoRenomear }: Props) {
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
          <div className="rounded-[20px] bg-cartao px-4 py-3 flex flex-col gap-3">
            <Nome nome={nome} aoRenomear={aoRenomear} />
            <div className="flex items-center justify-between gap-3 border-t border-linha pt-3">
              <span className="min-w-0 text-[14px] text-secundario">Outra pessoa vai usar este aparelho?</span>
              <Sair aoSair={sair} />
            </div>
          </div>
        </section>
      </main>
    </div>
  )
}
