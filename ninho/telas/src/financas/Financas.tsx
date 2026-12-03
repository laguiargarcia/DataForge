import { useCallback, useEffect, useRef, useState } from 'react'
import { lerMeses } from './api'
import { Avisos } from './Avisos'
import { Categorias } from './Categorias'
import { Conferencia } from './Conferencia'
import { Extratos } from './Extratos'
import { Investimentos } from './Investimentos'
import { opcoesDeMes, vizinho } from './filtro'
import { deslocar, mesDe, mesValido, rotuloMes } from './formato'
import { Resumo } from './Resumo'
import { Transacoes } from './Transacoes'
import { Logo } from '../Logo'

// A casca do módulo finanças (df-8x0m.23.19.3): o título, a troca entre as partes (hoje Transações,
// Resumo, Investimentos, Categorias, Conferência e Extratos) e a troca
// de mês, que vale para a parte aberta. O mês e a parte ficam no endereço (?mes= e ?parte=) para
// recarregar a página no mesmo lugar. As Transações ficam montadas o tempo todo: um aplicar em curso
// e as edições não somem ao olhar o Resumo, e os avisos do aplicar aparecem em qualquer parte. Quando
// um aplicar termina, o Resumo aberto relê. O aviso do pipeline (Avisos) fica acima de tudo, em qualquer parte.

const PARTES = [
  { id: 'transacoes', rotulo: 'Transações' },
  { id: 'resumo', rotulo: 'Resumo' },
  { id: 'investimentos', rotulo: 'Investimentos' },
  { id: 'categorias', rotulo: 'Categorias' },
  { id: 'conferencia', rotulo: 'Conferência' },
  { id: 'extratos', rotulo: 'Extratos' },
] as const
type Parte = (typeof PARTES)[number]['id']
const PARTE_INICIAL: Parte = 'transacoes'
// A Conferência é trabalho de mesa: o conteúdo usa a largura de um PC (lista e detalhe lado a lado); as outras
// partes seguem na coluna estreita do celular. O cabeçalho fica onde está em todas as partes.
const LARGURA: Partial<Record<Parte, string>> = { conferencia: 'max-w-[1100px]' }
const LARGURA_PADRAO = 'max-w-[480px]'

/** O mês do endereço (?mes=AAAA-MM), para recarregar a página no mesmo mês; senão, o mês de hoje. */
function mesInicial(): string {
  const pedido = new URLSearchParams(location.search).get('mes')
  return mesValido(pedido) ? pedido : mesDe(new Date())
}

function parteInicial(): Parte {
  const pedida = new URLSearchParams(location.search).get('parte')
  return PARTES.find(p => p.id === pedida)?.id ?? PARTE_INICIAL
}

const Seta = ({ d }: { d: string }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
)
const classeSeta = 'w-11 h-11 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40'

export function Financas() {
  const [mes, setMes] = useState(mesInicial)
  const [parte, setParte] = useState(parteInicial)
  const [aplicados, setAplicados] = useState(0)   // quantos aplicar terminaram com esta tela aberta
  const aoAplicar = useCallback(() => setAplicados(n => n + 1), [])
  const [gravacoes, setGravacoes] = useState(0)   // quantas gravações das Categorias mudaram a versão das edições
  const aoGravar = useCallback(() => setGravacoes(n => n + 1), [])
  const [meses, setMeses] = useState<string[] | null>(null)   // null: ainda não veio, ou não veio (a troca anda um mês por vez)

  useEffect(() => {
    // Só o ?mes= e o ?parte= são desta tela: o resto do endereço (o ?tela= da casca) fica como está.
    const endereco = new URLSearchParams(location.search)
    endereco.set('mes', mes)
    if (parte === PARTE_INICIAL) endereco.delete('parte')
    else endereco.set('parte', parte)
    history.replaceState(null, '', `?${endereco}`)
  }, [mes, parte])
  useEffect(() => { lerMeses().then(setMeses, () => setMeses(null)) }, [])

  const anterior = meses ? vizinho(meses, mes, -1) : deslocar(mes, -1)
  const proximo = meses ? vizinho(meses, mes, 1) : deslocar(mes, 1)

  // Os botões das partes não cabem numa linha de 320 px: a linha anda para o lado, e a parte aberta fica à vista. O respiro (p-1 com margem negativa) deixa o anel de foco inteiro, que o overflow cortaria.
  const partes = useRef<HTMLElement>(null)
  useEffect(() => {
    partes.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [parte])
  const largura = LARGURA[parte] ?? LARGURA_PADRAO
  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-2 px-4">
        <div className="max-w-[480px] mx-auto">
          <div className="flex items-center justify-between gap-3">
            <h1 className="m-0 font-titulo text-[30px] leading-tight font-bold text-acento">
              {PARTES.find(p => p.id === parte)?.rotulo}
            </h1>
            <Logo />
          </div>
          <nav ref={partes} className="flex overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden -mx-1 px-1 py-1 -mb-1" aria-label="Partes de Finanças">
            {PARTES.map(({ id, rotulo }) => (
              <button key={id} type="button" aria-current={id === parte ? 'page' : undefined} onClick={() => setParte(id)}
                className={`h-11 px-2 rounded-[999px] font-semibold shrink-0 ${id === parte ? 'bg-marca text-texto' : 'text-secundario'}`}>
                {rotulo}
              </button>
            ))}
          </nav>
          <nav className="flex items-center justify-between mt-1" aria-label="Mês">
            <button type="button" className={classeSeta} aria-label="Mês anterior" disabled={!anterior}
              onClick={() => anterior && setMes(anterior)}>
              <Seta d="M15 18l-6-6 6-6" />
            </button>
            {meses ? (
              <select aria-label="Mês" value={mes} onChange={e => setMes(e.target.value)}
                className="h-11 rounded-[10px] bg-faixa px-3 font-medium text-texto">
                {opcoesDeMes(meses, mes).map(m => <option key={m} value={m}>{rotuloMes(m)}</option>)}
              </select>
            ) : <span className="font-medium">{rotuloMes(mes)}</span>}
            <button type="button" className={classeSeta} aria-label="Próximo mês" disabled={!proximo}
              onClick={() => proximo && setMes(proximo)}>
              <Seta d="M9 18l6-6-6-6" />
            </button>
          </nav>
        </div>
      </header>

      <main className={`${largura} mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-3`}>
        <Avisos aplicados={aplicados} />
        <Transacoes mes={mes} visivel={parte === 'transacoes'} aoAplicar={aoAplicar} gravacoes={gravacoes} />
        {parte === 'resumo' && <Resumo mes={mes} aplicados={aplicados} />}
        {parte === 'investimentos' && <Investimentos aplicados={aplicados} aoGravar={aoGravar} />}
        {parte === 'categorias' && <Categorias aplicados={aplicados} aoGravar={aoGravar} />}
        {parte === 'conferencia' && <Conferencia aplicados={aplicados} aoGravar={aoGravar} />}
        {parte === 'extratos' && <Extratos aoTerminar={aoAplicar} />}
      </main>
    </div>
  )
}
