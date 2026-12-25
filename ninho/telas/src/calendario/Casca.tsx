import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Aviso } from '../Aviso'
import type { Pessoa } from '../pessoas'
import { SemNinguem, useSessao } from '../sessao'
import { ModuloDaTela, useCasca } from '../voltar'
import { Filtro, type De } from './Filtro'
import { Folha } from './Folha'
import { inicial } from './Linha'
import { SemData } from './SemData'
import { TelasComData, type Vista } from './TelasComData'

// A casca do ninho_calendario (df-8j22x.17, docs/architecture-v2/calendar.md, "The shell"): outra página do mesmo
// build, em /calendario/, com nome e ícone próprios. Quem entra, a pergunta "Quem é você?" e o pedido ao servidor são
// os do ninho (src/sessao.tsx). O módulo `calendario` fica fora da barra do ninho, e esta não mostra os do ninho:
// embaixo ficam as quatro telas do calendário.

const MODULO = 'calendario'

const HOJE = 'hoje'
const SEM_DATA = 'sem-data'

type Tela = Vista | typeof SEM_DATA
type Aba = { id: Tela; rotulo: string; icone: ReactNode }

const ABAS: Aba[] = [
  { id: HOJE, rotulo: 'Hoje', icone: <><circle cx="12" cy="12" r="4" /><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4" /></> },
  { id: 'semana', rotulo: 'Semana', icone: <><rect x="3" y="5" width="18" height="15" rx="4" /><path d="M9 5v15M15 5v15" /></> },
  { id: 'mes', rotulo: 'Mês', icone: <><rect x="3" y="5" width="18" height="16" rx="4" /><path d="M3 10h18M8 3v4M16 3v4" /></> },
  { id: SEM_DATA, rotulo: 'Sem data', icone: <path d="M4 13l2-8h12l2 8v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM4 13h5l1 3h4l1-3h5" /> },
]

/** No canto de toda tela, a inicial de quem entrou: abre a conta. */
const BotaoDaConta = ({ nome, aoTocar }: Readonly<{ nome: string; aoTocar: () => void }>) => (
  <button type="button" aria-label={`Conta de ${nome}`} onClick={aoTocar} className="size-11 shrink-0 grid place-items-center">
    <span className="size-8 rounded-full bg-marca grid place-items-center text-[14px] leading-none font-bold">{inicial(nome)}</span>
  </button>
)

/** Quem entrou e o Trocar de pessoa: sem ele, um toque no nome errado prende quem abriu o app da tela de início. */
const Conta = ({ nome, trocar, aoFechar }: Readonly<{ nome: string; trocar: () => void; aoFechar: () => void }>) => (
  <Folha rotulo="Conta" aoFechar={aoFechar}>
    <h2 className="m-0 mb-4 font-titulo text-[23px] leading-[1.15] font-bold text-acento break-words">{nome}</h2>
    <button type="button" onClick={trocar} className="w-full h-[50px] rounded-full bg-cartao font-bold text-center">Trocar de pessoa</button>
  </Folha>
)

function BarraDeAbas({ aberta, aoEscolher }: Readonly<{ aberta: Tela; aoEscolher: (id: Tela) => void }>) {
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
  const [aberta, setAberta] = useState<Tela>(HOJE)
  const [naConta, setNaConta] = useState(false)
  const [de, setDe] = useState<De>(null)
  const [escolhido, setEscolhido] = useState<string | null>(null)   // o dia das telas com data; null: hoje
  const [pessoas, setPessoas] = useState<readonly Pessoa[]>([])   // as que a tela aberta leu por último
  const eu = carga.fase === 'ok' ? carga.eu : null
  const dentro = eu?.modulos.includes(MODULO) ?? false
  // A sessão acabou, por Trocar de pessoa ou por um 401: quem entrar depois começa em Hoje, no dia de hoje, com a conta fechada e sem filtro.
  useEffect(() => {
    if (dentro) return
    setAberta(HOJE)
    setNaConta(false)
    setDe(null)
    setEscolhido(null)
  }, [dentro])
  const naSemData = aberta === SEM_DATA
  useEffect(() => { window.scrollTo(0, 0) }, [naSemData])   // de uma à outra a página é a mesma, e a rolagem ficaria
  // O voltar do celular, como no ninho: de outra aba volta a Hoje, e de Hoje sai do app (src/voltar.ts).
  const irAHoje = useCallback(() => setAberta(HOJE), [])
  useCasca(dentro ? aberta : null, HOJE, irAHoje)

  if (carga.fase !== 'ok') return <SemNinguem carga={carga} aoEntrar={entrar} />
  if (!dentro) {
    return <Aviso texto={`${carga.eu.nome}, você ainda não tem acesso ao calendário.`}
      botao={{ rotulo: 'Trocar de pessoa', aoTocar: encerrar }} />
  }
  const verDia = (dia: string | null) => {
    setEscolhido(dia)
    irAHoje()
  }
  const conta = <BotaoDaConta nome={carga.eu.nome} aoTocar={() => setNaConta(true)} />
  const filtro = <Filtro de={de} eu={carga.eu.id} pessoas={pessoas} escolher={setDe} />
  const vista = naSemData ? HOJE : aberta
  const comum = { eu: carga.eu.id, de, conta, filtro, aoLerPessoas: setPessoas }
  return (
    // O corte de lado: o conteúdo que entra deslizando não alarga a página.
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto overflow-x-clip pb-[calc(64px+env(safe-area-inset-bottom))]">
      {/* As três com data são uma tela só: o dia escolhido, o que falhou e o aviso de Desfazer passam de uma à outra. */}
      <div hidden={naSemData}>
        <ModuloDaTela value={vista}>
          <TelasComData aberta={!naSemData} vista={vista} {...comum} escolhido={escolhido} setEscolhido={setEscolhido} />
        </ModuloDaTela>
      </div>
      <div hidden={!naSemData}>
        <ModuloDaTela value={SEM_DATA}><SemData aberta={naSemData} {...comum} verDia={verDia} /></ModuloDaTela>
      </div>
      <BarraDeAbas aberta={aberta} aoEscolher={setAberta} />
      {naConta && (
        <ModuloDaTela value={aberta}><Conta nome={carga.eu.nome} trocar={encerrar} aoFechar={() => setNaConta(false)} /></ModuloDaTela>
      )}
    </div>
  )
}
