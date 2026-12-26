import { type CSSProperties, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { andamento, COPIA, lerConferencia, lerMeses, pedirColetaDaTela, type LinhaConferencia } from './api'
import { Avisos } from './Avisos'
import { Bancos, lerDeQuemEntrou, lerDoAdmin } from './Bancos'
import { Categorias } from './Categorias'
import { Checagem, type EstadoDaColeta } from './coleta'
import { Conferencia } from './Conferencia'
import { temDiferenca } from './conferenciaLogica'
import { avisoSoLeitura, extratosSoLeitura, VistaDaCasca } from './deQuem'
import { Extratos } from './Extratos'
import { Historico } from './Historico'
import { Investimentos } from './Investimentos'
import { DonoDaCopia, lerGuardando, useRede } from './leitura'
import { umMes } from './filtro'
import { mesDe } from './formato'
import { SeletorDeMes } from './Mes'
import { Resumo } from './Resumo'
import { Transacoes } from './Transacoes'
import { Esqueleto } from '../Esqueleto'
import type { Eu } from '../eu'
import { AjustesDaCasca, Canto, CLASSE_TITULO, TituloDosAjustes } from '../Canto'
import { mudarEndereco, useVoltar } from '../voltar'
import { LinhaDePartes, useTrocaDePartes } from '../partes'

// A casca do módulo finanças (df-8x0m.23.19.3): o título, a troca entre as partes (na linha, Resumo,
// Investimentos e Transações; pelos Ajustes, Categorias, Conferência, Extratos, Bancos e O que mudou) e a troca
// de mês (src/financas/Mes.tsx), só no Resumo, a única parte que lê um mês (df-j54dc): ele soma um período de meses
// (df-ynlyt), e as Transações mostram todos os meses e filtram o período nos Filtros (df-65be2). Finanças abre sempre
// no Resumo do mês de hoje (df-ys7ut), e volta a ele ao voltar de outro módulo (df-0pqkt) e ao tocar em Resumo com o
// Resumo aberto (df-ynlyt): nem o mês nem a parte ficam no endereço, que o celular guarda ao reabrir o app. As
// Transações ficam montadas o tempo todo: um aplicar em curso
// e as edições não somem ao olhar o Resumo, e os avisos do aplicar aparecem em qualquer parte. Quando
// um aplicar termina, o Resumo aberto relê. O aviso do pipeline (Avisos) fica acima de tudo, em qualquer parte.
// Ao abrir (e ao voltar a ficar visível), a tela pede a checagem da coleta, em segundo plano (src/financas/coleta.ts;
// df-7p0bm.4): o andamento é uma palavra ao lado da idade do dado, e no fim as partes relêem sem voltar ao esqueleto.
// De quem são os dados de todas as partes é escolha do admin, nos Ajustes (src/financas/deQuem.ts; df-8x0m.23.6.8.10,
// df-hncv6). Com outra pessoa (ou as contas sem dono) a tela só lê, diz por quê e oferece voltar às dele; o conteúdo
// se monta de novo a cada troca, para nada de uma pessoa ficar na tela da outra.
// O que cada parte lê fica na cópia local de quem entrou, e é ela que a tela mostra quando o servidor não responde
// (src/financas/leitura.ts; df-4x4ht.15): as partes sabem de quem é a cópia por DonoDaCopia. Sem rede cada parte só
// lê e diz de quando é a cópia, e a checagem da coleta não é pedida; quando a rede volta, a checagem, os meses, as
// bolinhas e as partes são pedidos de novo (df-4x4ht.16).

const PARTES = [
  { id: 'resumo', rotulo: 'Resumo' },
  { id: 'investimentos', rotulo: 'Investimentos' },
  { id: 'transacoes', rotulo: 'Transações' },
  { id: 'categorias', rotulo: 'Categorias' },
  { id: 'conferencia', rotulo: 'Conferência' },
  { id: 'extratos', rotulo: 'Extratos' },
  { id: 'bancos', rotulo: 'Bancos' },
  { id: 'historico', rotulo: 'O que mudou' },
] as const
type Parte = (typeof PARTES)[number]['id']
const PARTE_INICIAL: Parte = 'resumo'
// As de pouco uso não estão na linha das partes: abrem pelos Ajustes (src/Ajustes.tsx, df-kzeez), com o voltar
// para os Ajustes no lugar da linha.
const DOS_AJUSTES: ReadonlySet<Parte> = new Set(['categorias', 'conferencia', 'extratos', 'bancos', 'historico'])
const NA_LINHA = PARTES.filter(p => !DOS_AJUSTES.has(p.id))
const parteValida = (id: string | null | undefined) => PARTES.find(p => p.id === id)?.id
// Só esta mostra o mês (df-j54dc, df-65be2); as outras leem o que vale agora ou todos os meses, e a troca de mês nelas
// não mudaria nada.
const DO_MES: ReadonlySet<Parte> = new Set(['resumo'])
// A Conferência é trabalho de mesa: o conteúdo usa a largura de um PC (lista e detalhe lado a lado); as outras
// partes seguem na coluna estreita do celular. O cabeçalho fica onde está em todas as partes.
const LARGURA: Partial<Record<Parte, string>> = { conferencia: 'max-w-[1100px]' }
const LARGURA_PADRAO = 'max-w-[480px]'
const mesDeHoje = () => umMes(mesDe(new Date()))

export function Financas({ escolhida, eu }: Readonly<{ escolhida: boolean; eu: Eu }>) {
  const [periodo, setPeriodo] = useState(mesDeHoje)
  const [voltas, setVoltas] = useState(0)   // quantas vezes o mês voltou ao de hoje: cada uma monta a troca de mês de novo, fechada
  const [parte, setParte] = useState<Parte>(PARTE_INICIAL)
  const voltarAoMesDeHoje = useCallback(() => {
    setPeriodo(mesDeHoje())
    setVoltas(n => n + 1)
  }, [])
  // Tocar em Resumo com o Resumo aberto volta ao mês de hoje (df-ynlyt).
  const escolherParte = (id: Parte) => {
    if (id === 'resumo' && parte === 'resumo') voltarAoMesDeHoje()
    setParte(id)
  }
  // Deixar Finanças por outro módulo esquece o mês e a parte (Lucas, 2026-12-14; df-0pqkt): a volta é ao Resumo do mês
  // de hoje. Os Ajustes, que abrem por cima, não são outro módulo: fechá-los devolve a tela onde estava.
  useEffect(() => {
    if (escolhida) return
    voltarAoMesDeHoje()
    setParte(PARTE_INICIAL)
  }, [escolhida, voltarAoMesDeHoje])
  const { deQuem, pessoas, escolher } = useContext(VistaDaCasca)
  const [aplicados, setAplicados] = useState(0)   // quantos aplicar e coletas terminaram com esta tela aberta
  const aoAplicar = useCallback(() => setAplicados(n => n + 1), [])
  const [coletas, setColetas] = useState(0)   // quantas coletas que a tela seguiu terminaram
  const [coleta, setColeta] = useState<EstadoDaColeta>('nada')
  const [checagem] = useState(() => new Checagem({ pedirColeta: pedirColetaDaTela, andamento }, setColeta))
  useEffect(() => () => checagem.parar(), [checagem])
  const { semRede, voltas: redeVoltou } = useRede()
  const semRedeAgora = useRef(semRede)
  semRedeAgora.current = semRede
  // Trocar de módulo não para a rodada seguida: a tela segue montada, e os dados relidos esperam a volta. Sem rede a
  // checagem não é pedida, nem ao abrir nem quando o app volta à frente: ela não teria como chegar, e o pedido
  // pendurado seguraria a seguinte. É pedida quando a rede volta (`redeVoltou`, que não conta a volta que a
  // própria releitura provoca: src/financas/leitura.ts::ENTRE_VOLTAS) e, depois disso, quando o app volta à frente.
  useEffect(() => {
    if (!escolhida) return undefined
    const checar = () => {
      if (document.visibilityState !== 'visible' || semRedeAgora.current) return
      void checagem.checar().then(haNovo => {
        if (!haNovo) return
        setColetas(n => n + 1)
        setAplicados(n => n + 1)
      })
    }
    checar()
    document.addEventListener('visibilitychange', checar)
    return () => document.removeEventListener('visibilitychange', checar)
  }, [escolhida, checagem, redeVoltou])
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
    lerGuardando(eu.id, COPIA.conferencia(null), () => lerConferencia(null))
      .then(lida => { if (atual) alertar('conferencia', temDiferenca(lida.valor.intervalos)) }, () => undefined)
    return () => { atual = false }
  }, [alertar, aplicados, redeVoltou, naConferencia, eu.id])
  const aoLerConferencia = useCallback((linhas: LinhaConferencia[] | null) => alertar?.('conferencia', temDiferenca(linhas)), [alertar])
  // A bolinha dos Bancos (df-qrc49.9), do mesmo jeito: o servidor diz se uma conexão de quem entrou pede atenção. Lê
  // o mesmo que a parte Bancos, para as duas terem uma cópia só: sem rede, a bolinha e a parte dizem o mesmo.
  const nosBancos = parte === 'bancos'
  useEffect(() => {
    if (!alertar || nosBancos) return undefined
    let atual = true
    lerGuardando(eu.id, COPIA.bancos, eu.admin ? lerDoAdmin : lerDeQuemEntrou)
      .then(lida => { if (atual) alertar('bancos', lida.valor.atencao) }, () => undefined)
    return () => { atual = false }
  }, [alertar, aplicados, redeVoltou, nosBancos, eu.id, eu.admin])
  const aoLerBancos = useCallback((atencao: boolean) => alertar?.('bancos', atencao), [alertar])
  const titulo = PARTES.find(p => p.id === parte)?.rotulo ?? ''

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
  useEffect(() => {
    if (esperando) return
    let atual = true   // a resposta de uma escolha que já mudou (o admin trocou de pessoa antes dela chegar) não vale
    lerGuardando(eu.id, COPIA.meses(deQuem), () => lerMeses(deQuem))
      .then(lida => { if (atual) setMeses(lida.valor) }, () => { if (atual) setMeses(null) })
    return () => { atual = false }
  }, [deQuem, esperando, redeVoltou, eu.id])
  // A altura do cartão que diz de quem são os dados (só com os de outra pessoa), acima do conteúdo: o detalhe fixo da
  // Conferência a desconta (--de-quem), para caber acima da barra com a página no topo.
  const soLeitura = deQuem !== null
  // Os Bancos não mudam com a escolha do admin (ele já vê os de todos, e mexe só nos dele): ali o cartão não aparece.
  const comCartaoDeQuem = soLeitura && parte !== 'bancos'
  const cartaoDeQuem = useRef<HTMLElement>(null)
  const [alturaDeQuem, setAlturaDeQuem] = useState(0)
  useEffect(() => {
    const cartao = cartaoDeQuem.current
    if (!cartao) return
    const medir = new ResizeObserver(() => setAlturaDeQuem(cartao.offsetHeight))
    medir.observe(cartao)
    return () => medir.disconnect()
  }, [comCartaoDeQuem])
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

  // Deslizar o dedo de lado troca entre as partes da linha (src/partes.tsx).
  const { conteudo, gesto } = useTrocaDePartes(NA_LINHA, parte, setParte)
  const largura = LARGURA[parte] ?? LARGURA_PADRAO
  return (
    <DonoDaCopia value={eu.id}><div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto" style={{ '--de-quem': `${comCartaoDeQuem ? alturaDeQuem : 0}px`, '--cabecalho': `${alturaCabecalho}px` } as CSSProperties}>
      <header ref={cabecalho} className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-2 px-4">
        <div className="max-w-[480px] mx-auto">
          {dosAjustes ? <TituloDosAjustes titulo={titulo} aoVoltar={voltarAosAjustes} /> : (
            <div className="flex items-center justify-between gap-3">
              <h1 className={CLASSE_TITULO}>{titulo}</h1>
              <Canto />
            </div>
          )}
          {!dosAjustes && <LinhaDePartes rotulo="Partes de Finanças" partes={NA_LINHA} atual={parte} escolher={escolherParte} />}
          {DO_MES.has(parte) && <SeletorDeMes key={`${parte}-${voltas}`} periodo={periodo}
            meses={meses} varios aoEscolher={setPeriodo} />}
        </div>
      </header>

      {/* Fora do cabeçalho fixo, que fica com a tela toda; o detalhe fixo da Conferência conta com a altura dele.
          Só com os dados de outra pessoa: o cartão diz que é só para ler e volta aos de quem entrou (df-j54dc, df-hncv6). */}
      {comCartaoDeQuem && (
        <section ref={cartaoDeQuem} aria-label="De quem" className={`${LARGURA_PADRAO} mx-auto px-4 pb-3`}>
          <div className="rounded-[20px] px-4 py-3 bg-ativa flex flex-col gap-2 items-start">
            <p className="m-0 break-words">{avisoSoLeitura(deQuem, pessoas ?? null)}</p>
            <button type="button" onClick={() => escolher(null)} className="h-11 px-4 rounded-[999px] bg-cartao font-semibold">Voltar para as suas</button>
          </div>
        </section>
      )}
      {esperando ? <div className={`${LARGURA_PADRAO} mx-auto px-4`}><Esqueleto /></div> : (
        <main key={deQuem ?? ''} ref={conteudo} {...gesto} className={`${largura} mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-3`}>
          <Avisos aplicados={aplicados} coleta={coleta} />
          <Transacoes pessoa={deQuem} visivel={parte === 'transacoes'} aoAplicar={aoAplicar} gravacoes={gravacoes} coletas={coletas} />
          {parte === 'resumo' && <Resumo periodo={periodo} pessoa={deQuem} aplicados={aplicados} />}
          {parte === 'investimentos' && <Investimentos pessoa={deQuem} aplicados={aplicados} aoGravar={aoGravar} />}
          {parte === 'categorias' && <Categorias pessoa={deQuem} aplicados={aplicados} aoGravar={aoGravar} />}
          {parte === 'conferencia' && <Conferencia pessoa={deQuem} aplicados={aplicados} aoGravar={aoGravar}
            aoLer={deQuem === null ? aoLerConferencia : undefined} />}
          {parte === 'extratos' && (soLeitura
            ? <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">{extratosSoLeitura(deQuem)}</p>
            : <Extratos aoTerminar={aoAplicar} />)}
          {parte === 'bancos' && <Bancos eu={eu} aoLer={aoLerBancos} aoColetar={aoAplicar} />}
          {parte === 'historico' && <Historico pessoa={deQuem} />}
        </main>
      )}
    </div></DonoDaCopia>
  )
}
