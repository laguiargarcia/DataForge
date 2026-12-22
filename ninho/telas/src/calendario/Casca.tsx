import { useCallback, useState, type ReactNode } from 'react'
import { Aviso } from '../Aviso'
import { SemNinguem, useSessao } from '../sessao'
import { useCasca } from '../voltar'

// A casca do ninho_calendario (df-8j22x.17, docs/architecture-v2/calendar.md, "The shell"): outra página do mesmo
// build, em /calendario/, com nome e ícone próprios. Quem entra, a pergunta "Quem é você?" e o pedido ao servidor são
// os do ninho (src/sessao.tsx). O módulo `calendario` fica fora da barra do ninho, e esta não mostra os do ninho:
// embaixo ficam as quatro telas do calendário.

const MODULO = 'calendario'

type Aba = { id: string; rotulo: string; icone: ReactNode }

const HOJE = 'hoje'
const ABAS: Aba[] = [
  { id: HOJE, rotulo: 'Hoje', icone: <><circle cx="12" cy="12" r="4" /><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4" /></> },
  { id: 'semana', rotulo: 'Semana', icone: <><rect x="3" y="5" width="18" height="15" rx="4" /><path d="M9 5v15M15 5v15" /></> },
  { id: 'mes', rotulo: 'Mês', icone: <><rect x="3" y="5" width="18" height="16" rx="4" /><path d="M3 10h18M8 3v4M16 3v4" /></> },
  { id: 'sem-data', rotulo: 'Sem data', icone: <path d="M4 13l2-8h12l2 8v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM4 13h5l1 3h4l1-3h5" /> },
]

/** O nome da tela e, no canto, a inicial de quem entrou: a pessoa aparece por letra, nunca por cor de etiqueta. */
function Cabecalho({ titulo, nome }: Readonly<{ titulo: string; nome: string }>) {
  return (
    <header className="max-w-[480px] mx-auto pt-[max(16px,env(safe-area-inset-top))] pb-2 px-[18px] flex items-center gap-1">
      <h1 className="m-0 flex-1 min-w-0 font-titulo text-[27px] leading-[1.1] font-bold text-acento">{titulo}</h1>
      <span className="size-11 shrink-0 grid place-items-center">
        <span role="img" aria-label={nome} className="size-8 rounded-full bg-marca grid place-items-center text-[14px] leading-none font-bold">
          {[...nome][0]?.toUpperCase()}
        </span>
      </span>
    </header>
  )
}

function BarraDeAbas({ aberta, aoEscolher }: Readonly<{ aberta: string; aoEscolher: (id: string) => void }>) {
  return (
    <nav aria-label="Telas" className="fixed bottom-0 inset-x-0 z-20 bg-cartao border-t border-linha pb-[env(safe-area-inset-bottom)]">
      <div className="max-w-[480px] mx-auto px-1.5 flex">
        {ABAS.map(({ id, rotulo, icone }) => (
          <button key={id} type="button" aria-current={id === aberta ? 'page' : undefined} onClick={() => aoEscolher(id)}
            className={`flex-1 h-16 grid justify-items-center content-center gap-0.5 text-[13px] font-semibold ${id === aberta ? 'text-texto' : 'text-secundario'}`}>
            <span className={`w-[54px] h-[30px] rounded-full grid place-items-center motion-safe:transition-colors ${id === aberta ? 'bg-marca' : ''}`}>
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{icone}</svg>
            </span>
            {rotulo}
          </button>
        ))}
      </div>
    </nav>
  )
}

export function Casca() {
  const { carga, entrar, encerrar } = useSessao()
  const [aberta, setAberta] = useState(HOJE)
  const eu = carga.fase === 'ok' ? carga.eu : null
  const dentro = eu?.modulos.includes(MODULO) ?? false
  // O voltar do celular, como no ninho: de outra aba volta a Hoje, e de Hoje sai do app (src/voltar.ts).
  const irAHoje = useCallback(() => setAberta(HOJE), [])
  useCasca(dentro ? aberta : null, HOJE, irAHoje)

  if (carga.fase !== 'ok') return <SemNinguem carga={carga} aoEntrar={entrar} />
  if (!dentro) {
    return <Aviso texto={`${carga.eu.nome}, você ainda não tem acesso ao calendário.`}
      botao={{ rotulo: 'Trocar de pessoa', aoTocar: encerrar }} />
  }
  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto pb-[calc(64px+env(safe-area-inset-bottom))]">
      {ABAS.map(({ id, rotulo }) => (
        <div key={id} hidden={id !== aberta}>
          <Cabecalho titulo={rotulo} nome={carga.eu.nome} />
          <main className="max-w-[480px] mx-auto px-[18px] pt-1">
            <p className="m-0 px-4 py-[26px] rounded-[18px] bg-cartao text-secundario text-center">Nada por aqui ainda.</p>
          </main>
        </div>
      ))}
      <BarraDeAbas aberta={aberta} aoEscolher={setAberta} />
    </div>
  )
}
