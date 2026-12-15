import { type CSSProperties, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { lerConferencia, lerMeses, type DeQuem, type LinhaConferencia } from './api'
import { Avisos } from './Avisos'
import { useParaRevisar } from './paraRevisar'
import { Categorias } from './Categorias'
import { Conferencia } from './Conferencia'
import { temDiferenca } from './conferenciaLogica'
import { avisoSoLeitura, extratosSoLeitura, VistaDaCasca } from './deQuem'
import { Extratos } from './Extratos'
import { Historico } from './Historico'
import { Investimentos } from './Investimentos'
import { opcoesDeMes, vizinho } from './filtro'
import { deslocar, mesDe, rotuloMes } from './formato'
import { Resumo } from './Resumo'
import { Transacoes } from './Transacoes'
import { Esqueleto } from '../Esqueleto'
import { AjustesDaCasca, Canto, CLASSE_TITULO, TituloDosAjustes } from '../Canto'
import { mudarEndereco, useVoltar } from '../voltar'

// A casca do módulo finanças (df-8x0m.23.19.3): o título, a troca entre as partes (na linha, Transações,
// Resumo e Investimentos; pelos Ajustes, Categorias, Conferência, Extratos e O que mudou) e a troca
// de mês, só nas partes que leem um mês (Transações e Resumo; df-j54dc). Finanças abre sempre no Resumo do mês de hoje
// (df-ys7ut): nem o mês nem a parte ficam no endereço, que o celular guarda ao reabrir o app. As Transações ficam montadas o tempo todo: um aplicar em curso
// e as edições não somem ao olhar o Resumo, e os avisos do aplicar aparecem em qualquer parte. Quando
// um aplicar termina, o Resumo aberto relê. O aviso do pipeline (Avisos) fica acima de tudo, em qualquer parte.
// De quem são os dados de todas as partes é escolha do admin, nos Ajustes (src/financas/deQuem.ts; df-8x0m.23.6.8.10,
// df-hncv6). Com outra pessoa (ou as contas sem dono) a tela só lê, diz por quê e oferece voltar às dele; o conteúdo
// se monta de novo a cada troca, para nada de uma pessoa ficar na tela da outra.

const PARTES = [
  { id: 'resumo', rotulo: 'Resumo' },
  { id: 'transacoes', rotulo: 'Transações' },
  { id: 'investimentos', rotulo: 'Investimentos' },
  { id: 'categorias', rotulo: 'Categorias' },
  { id: 'conferencia', rotulo: 'Conferência' },
  { id: 'extratos', rotulo: 'Extratos' },
  { id: 'historico', rotulo: 'O que mudou' },
] as const
type Parte = (typeof PARTES)[number]['id']
const PARTE_INICIAL: Parte = 'resumo'
// As de pouco uso não estão na linha das partes: abrem pelos Ajustes (src/Ajustes.tsx, df-kzeez), com o voltar
// para os Ajustes no lugar da linha.
const DOS_AJUSTES: ReadonlySet<Parte> = new Set(['categorias', 'conferencia', 'extratos', 'historico'])
const NA_LINHA = PARTES.filter(p => !DOS_AJUSTES.has(p.id))
const parteValida = (id: string | null | undefined) => PARTES.find(p => p.id === id)?.id
// Só estas mostram o mês (df-j54dc); as outras leem o que vale agora, e a troca de mês nelas não mudaria nada.
const DO_MES: ReadonlySet<Parte> = new Set(['transacoes', 'resumo'])
// A Conferência é trabalho de mesa: o conteúdo usa a largura de um PC (lista e detalhe lado a lado); as outras
// partes seguem na coluna estreita do celular. O cabeçalho fica onde está em todas as partes.
const LARGURA: Partial<Record<Parte, string>> = { conferencia: 'max-w-[1100px]' }
const LARGURA_PADRAO = 'max-w-[480px]'


const Seta = ({ d }: { d: string }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
)
const classeSeta = 'w-11 h-11 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40'

export function Financas() {
  const [mes, setMes] = useState(() => mesDe(new Date()))
  const [parte, setParte] = useState<Parte>(PARTE_INICIAL)
  const { deQuem, pessoas, escolher } = useContext(VistaDaCasca)
  const [aplicados, setAplicados] = useState(0)   // quantos aplicar terminaram com esta tela aberta
  const aoAplicar = useCallback(() => setAplicados(n => n + 1), [])
  const [gravacoes, setGravacoes] = useState(0)   // quantas gravações das Categorias mudaram a versão das edições
  const aoGravar = useCallback(() => setGravacoes(n => n + 1), [])
  const [meses, setMeses] = useState<string[] | null>(null)   // null: ainda não veio, ou não veio (a troca anda um mês por vez)
  // O toque em "N para revisar" abre a fila: os não revisados de todos os meses, no lugar da lista do mês. Cada pessoa
  // tem a sua: trocar "De quem" volta ao mês, e a fila nunca se liga sozinha ao montar.
  // A fila é de quem estava na tela quando abriu: com outra pessoa ela não vale nem por um quadro.
  const [filaDe, setFilaDe] = useState<{ de: DeQuem } | null>(null)
  const fila = filaDe !== null && filaDe.de === deQuem
  const setFila = useCallback((aberta: boolean) => setFilaDe(aberta ? { de: deQuem } : null), [deQuem])
  useEffect(() => { setFilaDe(null) }, [deQuem])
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
  const naFila = fila && parte === 'transacoes'
  useVoltar(naFila, () => setFila(false))   // o Voltar da fila, como o do celular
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
  const titulo = naFila ? 'Para revisar' : PARTES.find(p => p.id === parte)?.rotulo ?? ''

  useEffect(() => {
    // O mês e a parte não ficam no endereço (df-ys7ut): sai o ?mes= e o ?parte= que versões antigas guardavam. O
    // resto (o ?tela= e o ?pessoa= da casca) fica como está.
    mudarEndereco(endereco => {
      endereco.delete('mes')
      endereco.delete('parte')
    })
  }, [])
  // Uma escolha do endereço espera a lista de pessoas, que diz se ela existe; sem a lista, o servidor decide.
  const esperando = deQuem !== null && pessoas === undefined
  const [revisoes, setRevisoes] = useState(0)   // quantas marcas de revisado foram gravadas ou desfeitas: a contagem relê
  const aoRevisar = useCallback(() => setRevisoes(n => n + 1), [])
  const paraRevisar = useParaRevisar(deQuem, aplicados + revisoes, esperando)
  useEffect(() => {
    if (esperando) return
    let atual = true   // a resposta de uma escolha que já mudou (o admin trocou de pessoa antes dela chegar) não vale
    lerMeses(deQuem).then(lidos => { if (atual) setMeses(lidos) }, () => { if (atual) setMeses(null) })
    return () => { atual = false }
  }, [deQuem, esperando])
  // A altura do cartão que diz de quem são os dados (só com os de outra pessoa), acima do conteúdo: o detalhe fixo da
  // Conferência a desconta (--de-quem), para caber acima da barra com a página no topo.
  const soLeitura = deQuem !== null
  const cartaoDeQuem = useRef<HTMLElement>(null)
  const [alturaDeQuem, setAlturaDeQuem] = useState(0)
  useEffect(() => {
    const cartao = cartaoDeQuem.current
    if (!cartao) return
    const medir = new ResizeObserver(() => setAlturaDeQuem(cartao.offsetHeight))
    medir.observe(cartao)
    return () => medir.disconnect()
  }, [soLeitura])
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
  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto" style={{ '--de-quem': `${soLeitura ? alturaDeQuem : 0}px`, '--cabecalho': `${alturaCabecalho}px` } as CSSProperties}>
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
          {DO_MES.has(parte) && !naFila && <nav className="flex items-center justify-between mt-1" aria-label="Mês">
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
          Só com os dados de outra pessoa: o cartão diz que é só para ler e volta aos de quem entrou (df-j54dc, df-hncv6). */}
      {soLeitura && (
        <section ref={cartaoDeQuem} aria-label="De quem" className={`${LARGURA_PADRAO} mx-auto px-4 pb-3`}>
          <div className="rounded-[20px] px-4 py-3 bg-ativa flex flex-col gap-2 items-start">
            <p className="m-0 break-words">{avisoSoLeitura(deQuem, pessoas ?? null)}</p>
            <button type="button" onClick={() => escolher(null)} className="h-11 px-4 rounded-[999px] bg-cartao font-semibold">Voltar para as suas</button>
          </div>
        </section>
      )}
      {esperando ? <div className={`${LARGURA_PADRAO} mx-auto px-4`}><Esqueleto /></div> : (
        <main key={deQuem ?? ''} className={`${largura} mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-3`}>
          <Avisos aplicados={aplicados} paraRevisar={paraRevisar}
            aoTocarParaRevisar={soLeitura ? undefined : () => { setParte('transacoes'); setFila(true) }} />
          <Transacoes mes={mes} pessoa={deQuem} visivel={parte === 'transacoes'} aoAplicar={aoAplicar} gravacoes={gravacoes}
            fila={fila} aoSairDaFila={() => setFila(false)} aoRevisar={aoRevisar} />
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
