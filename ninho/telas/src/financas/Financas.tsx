import { type CSSProperties, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { lerPessoas, type Pessoa } from '../pessoas'
import type { Eu } from '../eu'
import { lerConferencia, lerMeses, type LinhaConferencia } from './api'
import { Avisos } from './Avisos'
import { useParaRevisar } from './paraRevisar'
import { Categorias } from './Categorias'
import { Conferencia } from './Conferencia'
import { temDiferenca } from './conferenciaLogica'
import { avisoSoLeitura, deQuemInicial, deQuemValido, extratosSoLeitura, opcoesDeQuem } from './deQuem'
import { Extratos } from './Extratos'
import { Historico } from './Historico'
import { Investimentos } from './Investimentos'
import { opcoesDeMes, vizinho } from './filtro'
import { deslocar, mesDe, mesValido, rotuloMes } from './formato'
import { Resumo } from './Resumo'
import { Transacoes } from './Transacoes'
import { Esqueleto } from '../Esqueleto'
import { AjustesDaCasca, Canto, CLASSE_TITULO, TituloDosAjustes } from '../Canto'
import { mudarEndereco, useVoltar } from '../voltar'

// A casca do módulo finanças (df-8x0m.23.19.3): o título, a troca entre as partes (na linha, Transações,
// Resumo e Investimentos; pelos Ajustes, Categorias, Conferência, Extratos e O que mudou) e a troca
// de mês, só nas partes que leem um mês (Transações e Resumo; df-j54dc). O mês e a parte ficam no endereço (?mes= e ?parte=) para
// recarregar a página no mesmo lugar. As Transações ficam montadas o tempo todo: um aplicar em curso
// e as edições não somem ao olhar o Resumo, e os avisos do aplicar aparecem em qualquer parte. Quando
// um aplicar termina, o Resumo aberto relê. O aviso do pipeline (Avisos) fica acima de tudo, em qualquer parte.
// Só o admin vê "De quem" (df-8x0m.23.6.8.10): de quem são os dados de todas as partes, no endereço (?pessoa=).
// Com outra pessoa (ou as contas sem dono) a tela só lê e diz por quê; o conteúdo se monta de novo a cada troca,
// para nada de uma pessoa ficar na tela da outra.

const PARTES = [
  { id: 'transacoes', rotulo: 'Transações' },
  { id: 'resumo', rotulo: 'Resumo' },
  { id: 'investimentos', rotulo: 'Investimentos' },
  { id: 'categorias', rotulo: 'Categorias' },
  { id: 'conferencia', rotulo: 'Conferência' },
  { id: 'extratos', rotulo: 'Extratos' },
  { id: 'historico', rotulo: 'O que mudou' },
] as const
type Parte = (typeof PARTES)[number]['id']
const PARTE_INICIAL: Parte = 'transacoes'
// As de pouco uso não estão na linha das partes: abrem pelos Ajustes (src/Ajustes.tsx, df-kzeez), ou pelo
// ?parte= do endereço, com o voltar para os Ajustes no lugar da linha.
const DOS_AJUSTES: ReadonlySet<Parte> = new Set(['categorias', 'conferencia', 'extratos', 'historico'])
const NA_LINHA = PARTES.filter(p => !DOS_AJUSTES.has(p.id))
const parteValida = (id: string | null | undefined) => PARTES.find(p => p.id === id)?.id
// Só estas mostram o mês (df-j54dc); as outras leem o que vale agora, e a troca de mês nelas não mudaria nada.
const DO_MES: ReadonlySet<Parte> = new Set(['transacoes', 'resumo'])
// A Conferência é trabalho de mesa: o conteúdo usa a largura de um PC (lista e detalhe lado a lado); as outras
// partes seguem na coluna estreita do celular. O cabeçalho fica onde está em todas as partes.
const LARGURA: Partial<Record<Parte, string>> = { conferencia: 'max-w-[1100px]' }
const LARGURA_PADRAO = 'max-w-[480px]'

/** O mês do endereço (?mes=AAAA-MM), para recarregar a página no mesmo mês; senão, o mês de hoje. */
function mesInicial(): string {
  const pedido = new URLSearchParams(location.search).get('mes')
  return mesValido(pedido) ? pedido : mesDe(new Date())
}

/** O ?pessoa= do endereço, que só o admin usa (src/financas/deQuem.ts). */
const pessoaPedida = () => new URLSearchParams(location.search).get('pessoa')

function parteInicial(): Parte {
  return parteValida(new URLSearchParams(location.search).get('parte')) ?? PARTE_INICIAL
}

const Seta = ({ d }: { d: string }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
)
const classeSeta = 'w-11 h-11 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40'

export function Financas({ eu }: Readonly<{ eu: Eu }>) {
  const [mes, setMes] = useState(mesInicial)
  const [parte, setParte] = useState(parteInicial)
  const [deQuem, setDeQuem] = useState(() => deQuemInicial(eu, pessoaPedida()))
  // As pessoas da casa, só para o admin: undefined enquanto não veio, null quando não veio.
  const [pessoas, setPessoas] = useState<Pessoa[] | null | undefined>(undefined)
  const [aplicados, setAplicados] = useState(0)   // quantos aplicar terminaram com esta tela aberta
  const aoAplicar = useCallback(() => setAplicados(n => n + 1), [])
  const [gravacoes, setGravacoes] = useState(0)   // quantas gravações das Categorias mudaram a versão das edições
  const aoGravar = useCallback(() => setGravacoes(n => n + 1), [])
  const [meses, setMeses] = useState<string[] | null>(null)   // null: ainda não veio, ou não veio (a troca anda um mês por vez)
  // Uma parte pedida pelos Ajustes abre aqui; o voltar dela (o do cabeçalho ou o do celular) volta aos Ajustes.
  const ajustes = useContext(AjustesDaCasca)
  const pedidaPelosAjustes = ajustes?.parte
  useEffect(() => {
    const id = parteValida(pedidaPelosAjustes?.id)
    if (id) setParte(id)
  }, [pedidaPelosAjustes])
  const dosAjustes = DOS_AJUSTES.has(parte)
  const voltarAosAjustes = () => {
    setParte(PARTE_INICIAL)
    ajustes?.voltarAosAjustes()
  }
  useVoltar(dosAjustes, voltarAosAjustes)
  // A bolinha da Conferência nos Ajustes (df-fjyxz): a conferência de quem entrou (não a do De quem), lida ao montar,
  // ao sair da Conferência e quando um aplicar termina. Com a Conferência aberta, é ela que diz, a cada leitura dela:
  // a mesma rota não é lida duas vezes. Uma leitura que falha não acende nada: a bolinha é um extra.
  const alertar = ajustes?.alertar
  const naConferencia = parte === 'conferencia'
  useEffect(() => {
    if (!alertar || naConferencia) return undefined
    let atual = true
    lerConferencia(null).then(d => { if (atual) alertar('conferencia', temDiferenca(d.intervalos)) }, () => undefined)
    return () => { atual = false }
  }, [alertar, aplicados, naConferencia])
  const aoLerConferencia = useCallback((linhas: LinhaConferencia[] | null) => alertar?.('conferencia', temDiferenca(linhas)), [alertar])
  const titulo = PARTES.find(p => p.id === parte)?.rotulo ?? ''

  useEffect(() => {
    // Só o ?mes=, o ?parte= e o ?pessoa= são desta tela: o resto do endereço (o ?tela= da casca) fica como está.
    // Um ?pessoa= que não vale (de quem não é admin, ou de quem a casa não tem) sai do endereço. Nenhum
    // deles entra no histórico: o voltar do celular não anda por meses nem por partes (src/voltar.ts).
    mudarEndereco(endereco => {
      endereco.set('mes', mes)
      if (parte === PARTE_INICIAL) endereco.delete('parte')
      else endereco.set('parte', parte)
      if (deQuem === null) endereco.delete('pessoa')
      else endereco.set('pessoa', deQuem)
    })
  }, [mes, parte, deQuem])
  useEffect(() => {
    if (!eu.admin) return
    lerPessoas().then(lidas => { setPessoas(lidas); setDeQuem(d => deQuemValido(d, lidas)) }, () => setPessoas(null))
  }, [eu.admin])
  // Uma escolha do endereço espera a lista de pessoas, que diz se ela existe; sem a lista, o servidor decide.
  const esperando = deQuem !== null && pessoas === undefined
  const paraRevisar = useParaRevisar(deQuem, aplicados, esperando)
  useEffect(() => {
    if (esperando) return
    let atual = true   // a resposta de uma escolha que já mudou (o admin trocou de pessoa antes dela chegar) não vale
    lerMeses(deQuem).then(lidos => { if (atual) setMeses(lidos) }, () => { if (atual) setMeses(null) })
    return () => { atual = false }
  }, [deQuem, esperando])
  // A altura do cartão "De quem", que fica acima do conteúdo: o detalhe fixo da Conferência a desconta (--de-quem),
  // para caber acima da barra com a página no topo.
  const cartaoDeQuem = useRef<HTMLElement>(null)
  const [alturaDeQuem, setAlturaDeQuem] = useState(0)
  useEffect(() => {
    const cartao = cartaoDeQuem.current
    if (!cartao) return
    const medir = new ResizeObserver(() => setAlturaDeQuem(cartao.offsetHeight))
    medir.observe(cartao)
    return () => medir.disconnect()
  }, [eu.admin])
  // A altura do cabeçalho fixo, que muda com a parte (o Mês só em algumas, a volta aos Ajustes em outras): o detalhe
  // fixo da Conferência para logo abaixo dele (--cabecalho).
  const cabecalho = useRef<HTMLElement>(null)
  const [alturaCabecalho, setAlturaCabecalho] = useState(0)
  useEffect(() => {
    const topo = cabecalho.current
    if (!topo) return
    const medir = new ResizeObserver(() => setAlturaCabecalho(topo.offsetHeight))
    medir.observe(topo)
    return () => medir.disconnect()
  }, [])

  const anterior = meses ? vizinho(meses, mes, -1) : deslocar(mes, -1)
  const proximo = meses ? vizinho(meses, mes, 1) : deslocar(mes, 1)

  // Os botões das partes não cabem numa linha de 320 px: a linha anda para o lado, e a parte aberta fica à vista. O respiro (p-1 com margem negativa) deixa o anel de foco inteiro, que o overflow cortaria.
  const partes = useRef<HTMLElement>(null)
  useEffect(() => {
    partes.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [parte])
  const largura = LARGURA[parte] ?? LARGURA_PADRAO
  const soLeitura = deQuem !== null
  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto" style={{ '--de-quem': `${alturaDeQuem}px`, '--cabecalho': `${alturaCabecalho}px` } as CSSProperties}>
      <header ref={cabecalho} className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-2 px-4">
        <div className="max-w-[480px] mx-auto">
          {dosAjustes ? <TituloDosAjustes titulo={titulo} aoVoltar={voltarAosAjustes} /> : (
            <div className="flex items-center justify-between gap-3">
              <h1 className={CLASSE_TITULO}>{titulo}</h1>
              <Canto />
            </div>
          )}
          {!dosAjustes && <nav ref={partes} className="flex overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden -mx-1 px-1 py-1 -mb-1" aria-label="Partes de Finanças">
            {NA_LINHA.map(({ id, rotulo }) => (
              <button key={id} type="button" aria-current={id === parte ? 'page' : undefined} onClick={() => setParte(id)}
                className={`h-11 px-2 rounded-[999px] font-semibold shrink-0 ${id === parte ? 'bg-marca text-texto' : 'text-secundario'}`}>
                {rotulo}
              </button>
            ))}
          </nav>}
          {DO_MES.has(parte) && <nav className="flex items-center justify-between mt-1" aria-label="Mês">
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
          </nav>}
        </div>
      </header>

      {/* Fora do cabeçalho fixo, que fica com a tela toda; o detalhe fixo da Conferência conta com a altura dele.
          Com os próprios dados, uma linha fina; com os de outra pessoa, o cartão que diz que é só para ler (df-j54dc). */}
      {eu.admin && (
        <section ref={cartaoDeQuem} aria-label="De quem" className={`${LARGURA_PADRAO} mx-auto px-4 pb-3`}>
          <div className={`flex flex-col gap-2 ${soLeitura ? 'rounded-[20px] px-4 py-3 bg-ativa' : 'px-1'}`}>
            <label className="flex items-center justify-between gap-3">
              <span className="font-medium text-secundario shrink-0">De quem</span>
              <select aria-label="De quem" value={deQuem ?? ''} onChange={e => setDeQuem(e.target.value || null)}
                className={`h-11 min-w-0 rounded-[10px] px-3 font-medium text-texto ${soLeitura ? 'bg-faixa' : 'bg-cartao'}`}>
                {opcoesDeQuem(eu, pessoas ?? null, deQuem).map(o => <option key={o.valor} value={o.valor}>{o.rotulo}</option>)}
              </select>
            </label>
            {soLeitura && <p className="m-0 break-words">{avisoSoLeitura(deQuem, pessoas ?? null)}</p>}
          </div>
        </section>
      )}
      {esperando ? <div className={`${LARGURA_PADRAO} mx-auto px-4`}><Esqueleto /></div> : (
        <main key={deQuem ?? ''} className={`${largura} mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-3`}>
          <Avisos aplicados={aplicados} paraRevisar={paraRevisar} />
          <Transacoes mes={mes} pessoa={deQuem} visivel={parte === 'transacoes'} aoAplicar={aoAplicar} gravacoes={gravacoes} />
          {parte === 'resumo' && <Resumo mes={mes} pessoa={deQuem} aplicados={aplicados} />}
          {parte === 'investimentos' && <Investimentos pessoa={deQuem} aplicados={aplicados} aoGravar={aoGravar} />}
          {parte === 'categorias' && <Categorias pessoa={deQuem} aplicados={aplicados} aoGravar={aoGravar} />}
          {parte === 'conferencia' && <Conferencia pessoa={deQuem} aplicados={aplicados} aoGravar={aoGravar}
            aoLer={deQuem === null ? aoLerConferencia : undefined} />}
          {parte === 'extratos' && (soLeitura
            ? <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">{extratosSoLeitura(deQuem)}</p>
            : <Extratos aoTerminar={aoAplicar} />)}
          {parte === 'historico' && <Historico pessoa={deQuem} />}
        </main>
      )}
    </div>
  )
}
