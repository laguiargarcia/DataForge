import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { mensagem, useDados } from '../dados'
import { useDesfazer } from '../desfazer'
import { Esqueleto } from '../Esqueleto'
import { classeBotao } from '../listas'
import { entrarDeLado, useDeslizar } from '../partes'
import { lerPessoas, type Pessoa } from '../pessoas'
import { ErroPedido } from '../pedido'
import { desfazer, ESPERA, lerCarimbo, lerDias, lerEtiquetas, type Etiqueta, type Item, type ItemDoDia, type Leitura, type Mudanca } from './api'
import { Cabecalho } from './Cabecalho'
import { Criar } from './Criar'
import { classeTitulo, UmDia } from './Dia'
import { curto, diaLongo, doAparelho, gradeDoMes, mesAoLado, primeiroDoMes, semana, somar, tituloDaSemana, tituloDoDia, tituloDoMes } from './dias'
import { Editar } from './Editar'
import { passa, type De } from './Filtro'
import { useFocoQueFica } from './foco'
import { INICIO } from './Formulario'
import { useMarcar } from './marcar'
import { Mes } from './Mes'
import { Remarcar } from './Remarcar'
import { Semana } from './Semana'

// As telas de um dia à vista: Hoje (df-8j22x.18), Semana e Mês (df-8j22x.22). São uma só, com o mesmo dia escolhido: Hoje mostra
// o dia inteiro, e as outras duas os dias da semana ou do mês com as marcas e, embaixo, a lista do dia tocado. As setas e o dedo
// para o lado trocam o dia, a semana ou o mês; o "+" e uma hora vazia criam. Relê quando o carimbo muda (src/dados.ts): o que se
// cria num celular aparece no outro. O afazer se marca no círculo e vai para os Feitos; o que passou do dia fica em hoje, em
// Atrasados, com Remarcar; e o aviso de cada mudança a desfaz (df-8j22x.20). Um toque num item o edita, e o filtro mostra o de um
// só (df-8j22x.21). Cada item tem a cor da sua etiqueta (df-8j22x.24).

export type Vista = 'hoje' | 'semana' | 'mes'

/** O alto da tela enquanto não se sabe que dia é hoje. */
const NOMES: Record<Vista, string> = { hoje: 'Hoje', semana: 'Semana', mes: 'Mês' }

const VOLTA = 7               // dias lidos de cada lado do que está à vista: o vizinho já está na mão quando o dedo passa
const TIQUE = 20_000
const ATE_O_DIA_VIRAR = 30_000   // de quanto em quanto tempo relê com o dia do servidor diferente do do aparelho

type Dados = Leitura & { pessoas: Pessoa[]; etiquetas: Etiqueta[] }

/** O que muda de uma tela para a outra: os dias que ficam à vista com `dia` escolhido, quantos mais se leem de cada lado, um
 * dia que dá nome à semana ou ao mês, o dia a que as setas levam, o nome do que elas trocam e o alto da tela. */
const VISTAS: Record<Vista, Readonly<{
  dias: (dia: string) => string[]
  volta: number
  pagina: (dia: string) => string
  andar: (dia: string, n: number, hoje: string) => string
  passo: string
  titulo: (dia: string, hoje: string) => string
  sub: (dia: string, hoje: string) => string
}>> = {
  hoje: { dias: dia => [dia], volta: VOLTA, pagina: dia => dia, andar: somar, passo: 'Dia', titulo: tituloDoDia, sub: diaLongo },
  semana: {
    dias: semana, volta: VOLTA, pagina: dia => semana(dia)[0], andar: (dia, n) => somar(dia, 7 * n),
    passo: 'Semana', titulo: () => NOMES.semana, sub: tituloDaSemana,
  },
  mes: {
    dias: gradeDoMes, volta: 0,   // um mês de seis semanas já é tudo o que o servidor responde de uma vez
    pagina: primeiroDoMes,
    andar: (dia, n, hoje) => {
      const primeiro = mesAoLado(dia, n)
      return primeiro === primeiroDoMes(hoje) ? hoje : primeiro
    },
    passo: 'Mês', titulo: tituloDoMes, sub: dia => dia.slice(0, 4),
  },
}

/** O primeiro e o último dos dias à vista. */
const pontas = (vista: Vista, dia: string) => {
  const dias = VISTAS[vista].dias(dia)
  return { de: dias[0], ate: dias.at(-1) ?? dia }
}

/** Os dias em volta do escolhido ou, sem um, de hoje. Hoje quem diz é o servidor: o dia do aparelho é só por onde começar
 * a pedir, e um relógio errado a ponto de deixar de fora o que se devia ver custa um segundo pedido. */
async function lerDados(vista: Vista, escolhido: string | null, palpite: string): Promise<Dados> {
  const { volta } = VISTAS[vista]
  const emVolta = (dia: string) => {
    const { de, ate } = pontas(vista, dia)
    return { de: somar(de, -volta), ate: somar(ate, volta) }
  }
  const pedido = emVolta(escolhido ?? palpite)
  const [lido, pessoas, etiquetas] = await Promise.all([lerDias(pedido.de, pedido.ate), lerPessoas(), lerEtiquetas()])
  const { de, ate } = pontas(vista, lido.hoje)
  const falta = escolhido === null && (de < pedido.de || ate > pedido.ate)
  const certo = emVolta(lido.hoje)
  return { ...(falta ? await lerDias(certo.de, certo.ate) : lido), pessoas, etiquetas }
}

/** O relógio do aparelho enquanto a tela está aberta: a linha de agora anda, e à meia-noite a tela relê. */
function useRelogio(aberta: boolean) {
  const [agora, setAgora] = useState(() => doAparelho(new Date()))
  useEffect(() => {
    if (!aberta) return
    const olhar = () => setAgora(doAparelho(new Date()))
    olhar()
    const relogio = setInterval(olhar, TIQUE)
    return () => clearInterval(relogio)
  }, [aberta])
  return agora
}

const Seta = ({ rotulo, traco, aoTocar }: Readonly<{ rotulo: string; traco: string; aoTocar: () => void }>) => (
  <button type="button" aria-label={rotulo} onClick={aoTocar} className="size-11 shrink-0 rounded-full grid place-items-center text-acento active:bg-ativa">
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={traco} /></svg>
  </button>
)

/** O que não se conseguiu marcar ou desfazer, com a tela rolada ou não. */
const Falhas = ({ falhas, aoFechar }: Readonly<{ falhas: ReadonlyMap<string, string>; aoFechar: () => void }>) => (
  <div className="max-w-[444px] mx-auto mt-2 rounded-[18px] bg-alerta-fundo pl-4 pr-1 py-1 flex items-center gap-1 text-alerta">
    <div role="alert" className="flex-1 min-w-0 py-2 max-h-[30dvh] overflow-y-auto">
      {[...falhas].map(([qual, texto]) => <p key={qual} className="m-0 [overflow-wrap:anywhere]">{texto}</p>)}
    </div>
    <button type="button" onClick={aoFechar} className="h-11 px-3 shrink-0 font-semibold underline">Fechar</button>
  </div>
)

type Props = Readonly<{
  aberta: boolean
  vista: Vista
  /** O id de quem entrou, e de quem são os itens que se mostram. */
  eu: string; de: De
  /** O botão da conta e o filtro, da casca: ficam no alto de toda tela. */
  conta: ReactNode; filtro: ReactNode
  /** As pessoas da casa, a cada leitura: o filtro as oferece. */
  aoLerPessoas: (pessoas: readonly Pessoa[]) => void
}>

export function TelasComData({ aberta, vista, eu, de, conta, filtro, aoLerPessoas }: Props) {
  const relogio = useRelogio(aberta)
  const [escolhido, setEscolhido] = useState<string | null>(null)   // null: hoje, também depois da meia-noite
  const [criando, setCriando] = useState<string | null>(null)       // a hora em que começa o item da folha aberta
  const { pagina, andar: aoLado, passo, titulo, sub } = VISTAS[vista]
  const lida = escolhido && pagina(escolhido)   // de um dia a outro da mesma semana ou do mesmo mês não relê; de hoje (null) ou para ele, sim
  const ler = useCallback(() => lerDados(vista, lida, relogio.dia), [vista, lida, relogio.dia])
  const { carga, falha, reler, tentar } = useDados(aberta, ler, 'o calendário', lerCarimbo)
  const { aviso, oferecer } = useDesfazer()
  const [remarcando, setRemarcando] = useState<ItemDoDia | null>(null)
  const [editando, setEditando] = useState<ItemDoDia | null>(null)
  const dados = carga.fase === 'ok' ? carga.valor : null
  const hoje = dados?.hoje ?? null
  const dia = escolhido ?? hoje
  useEffect(() => { if (dados) aoLerPessoas(dados.pessoas) }, [dados, aoLerPessoas])
  const outro = dados?.pessoas.find(p => p.id === de && p.id !== eu)

  // Uma resposta chega, e o aviso se toca, com a tela talvez noutro dia: relê-se o que está à vista agora, não o de quando se pediu.
  const relerDeAgora = useRef(reler)
  useEffect(() => { relerDeAgora.current = reler }, [reler])
  const relerAgora = useCallback((manterFalha?: boolean) => relerDeAgora.current(manterFalha), [])

  // O que falhou fica à vista até a pessoa o fechar ou tentar de novo: o aviso de outra mudança não o tira.
  const [falhas, setFalhas] = useState<ReadonlyMap<string, string>>(new Map())
  const falhar = (qual: string, texto?: string) =>
    setFalhas(f => new Map([...f].filter(([outra]) => outra !== qual).concat(texto ? [[qual, texto]] : [])))

  /** Diz o que mudou e oferece desfazer. Sem resposta do servidor, desfazer se oferece de novo; recusado (alguém mexeu no item
   * depois), não. */
  const avisar = (texto: string, ops: readonly string[] = []) => oferecer(texto, ops.length === 0 ? undefined : () => {
    const qual = ops.join(' ')
    falhar(qual)
    desfazer(ops).then(() => relerAgora(), (e: unknown) => {
      falhar(qual, `Não foi possível desfazer: ${mensagem(e)}`)
      if (!(e instanceof ErroPedido && e.status < 500)) avisar(texto, ops)
      return relerAgora(true)
    })
  })
  const { alternar, comMarca, estaSaindo } = useMarcar({ lido: dados, reler: relerAgora, avisar, falhar })
  const cores = new Map(dados?.etiquetas.map(e => [e.id, e.cor]))
  const naTela = (lista: readonly ItemDoDia[]) =>
    lista.filter(i => passa(i, de)).map(i => ({ ...comMarca(i), cor: cores.get(i.etiqueta_id ?? '') }))
  const doDia = (qual: string | null) => dados?.dias.find(d => d.dia === qual)?.itens
  const lidos = doDia(dia)
  const itens = lidos && naTela([...(dia === hoje ? dados?.atrasados ?? [] : []), ...lidos])

  // O relógio do servidor atrás do daqui: à meia-noite a leitura ainda disse o dia velho, e o carimbo não muda quando ele vira.
  const desacertado = hoje !== null && hoje !== relogio.dia
  useEffect(() => {
    if (!aberta || !desacertado) return
    const espera = setInterval(() => { if (document.visibilityState === 'visible') void reler(true) }, ATE_O_DIA_VIRAR)
    return () => clearInterval(espera)
  }, [aberta, desacertado, reler])

  const irPara = (novo: string) => setEscolhido(novo === hoje ? null : novo)
  const andar = (n: number) => { if (dia && hoje) irPara(aoLado(dia, n, hoje)) }
  const gesto = useDeslizar(andar)
  const conteudo = useRef<HTMLDivElement>(null)
  const foco = useFocoQueFica(conteudo, dia)
  // O que entra de lado: a lista do dia ou, no Mês, a grade com ela, que um toque num dia do mesmo mês não move.
  const lugar = dia && (vista === 'mes' ? pagina(dia) : dia)
  const anterior = useRef({ vista, lugar })
  useEffect(() => {
    const antes = anterior.current
    anterior.current = { vista, lugar }
    if (antes.vista !== vista) window.scrollTo(0, 0)
    else if (antes.lugar && lugar && antes.lugar !== lugar) entrarDeLado(conteudo.current, lugar > antes.lugar ? 1 : -1)
  }, [vista, lugar])

  const aoRemarcar = (novo: string, ops: readonly string[]) => {
    setRemarcando(null)
    if (hoje) avisar(`Foi para ${curto(novo, hoje)}`, ops)
    void relerAgora()
  }

  const aoEditar = (antes: ItemDoDia, novo: Item | null, ops: readonly string[]) => {
    setEditando(null)
    const foiPara = hoje && novo?.de && novo.de !== antes.de ? `Foi para ${curto(novo.de, hoje)}` : 'Salvo'
    avisar(novo ? foiPara : 'Apagado', ops)
    void relerAgora()
  }

  // Só depois de relida a etiqueta nova está entre as da folha; sem isso, quem a criou tenta de novo, com o mesmo id. A folha está
  // presa à espera: a leitura, que não tem prazo, aqui tem.
  const relerEtiquetas = async () => {
    const prazo = new Promise<boolean>(acabou => { setTimeout(() => acabou(true), ESPERA) })
    if (await Promise.race([relerAgora(true), prazo])) throw new Error('não foi possível reler as etiquetas')
  }

  const aoCriar = (item: Item & Mudanca) => {
    setCriando(null)
    if (!item.de || !hoje) return
    avisar(`Criado para ${curto(item.de, hoje)}`, [item.op_id])
    irPara(item.de)
    // Noutra página, a troca já relê; na mesma, só pedindo.
    if ((item.de === hoje ? null : pagina(item.de)) === lida) void relerAgora()
  }

  const itensDe = (qual: string) => { const deles = doDia(qual); return deles && naTela(deles) }
  const dias = dia && hoje ? { dia, hoje, itensDe, escolher: irPara } : null
  const falta = !itens || VISTAS[vista].dias(dia ?? '').some(d => !doDia(d))
  return (
    // O aviso de criado fica acima do "+", que ocupa este tanto a partir da barra.
    <div className="[--altura-do-polegar:76px]">
      <Cabecalho titulo={dia && hoje ? titulo(dia, hoje) : NOMES[vista]} sub={dia && hoje ? sub(dia, hoje) : undefined} filtro={filtro}
        dias={dias && vista === 'semana' && <div {...gesto}><Semana {...dias} /></div>}
        aviso={falhas.size > 0 && <Falhas falhas={falhas} aoFechar={() => setFalhas(new Map())} />}>
        {dia && dia !== hoje && (
          <button type="button" onClick={() => setEscolhido(null)} className="h-11 px-1.5 shrink-0 text-[14px] font-bold text-acento">Hoje</button>
        )}
        {dia && <Seta rotulo={`${passo} anterior`} traco="M15 5l-7 7 7 7" aoTocar={() => andar(-1)} />}
        {dia && <Seta rotulo={`${passo} seguinte`} traco="M9 5l7 7-7 7" aoTocar={() => andar(1)} />}
        {conta}
      </Cabecalho>
      <main {...gesto} className={`${vista === 'semana' ? 'min-h-[calc(100dvh-303px)]' : 'min-h-[calc(100dvh-206px)]'} max-w-[480px] mx-auto px-[18px] pt-1 pb-[110px]`}>
        <div ref={conteudo} {...foco} className="grid gap-3.5 content-start outline-none">
          {falha && (
            <div role="alert" className="rounded-[18px] bg-alerta-fundo px-4 py-3 text-alerta">
              <p className="m-0 break-words">{falha}</p>
              {falta && <button type="button" onClick={() => void reler()} className="h-11 font-semibold underline">Tentar de novo</button>}
            </div>
          )}
          {carga.fase === 'erro' && (
            <div className="rounded-[18px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0 break-words">Não foi possível carregar o calendário: {carga.mensagem}</p>
              <button type="button" onClick={tentar} className={classeBotao}>Tentar de novo</button>
            </div>
          )}
          {dias && vista === 'mes' && (
            <>
              <Mes {...dias} />
              <h2 className={`${classeTitulo} text-secundario`}>{diaLongo(dias.dia, dias.hoje)}</h2>
            </>
          )}
          {carga.fase !== 'erro' && !itens && !falha && <Esqueleto className="rounded-[18px] bg-cartao" />}
          {itens && dia && hoje && dados && (
            <UmDia itens={itens} dia={dia} hoje={hoje} pessoas={dados.pessoas} outro={outro?.nome} abrir={setEditando}
              faixa={vista === 'hoje' ? { minuto: relogio.minuto, criarNaHora: setCriando } : undefined}
              alternar={alternar} estaSaindo={estaSaindo} remarcar={setRemarcando} />
          )}
        </div>
      </main>
      {dia && (
        <button type="button" aria-label="Criar" onClick={() => setCriando(INICIO)}
          className="fixed z-20 right-[max(18px,calc(50vw-222px))] bottom-[calc(80px+env(safe-area-inset-bottom))] size-[60px] rounded-[22px] bg-marca grid place-items-center shadow-[0_6px_18px_rgb(4_30_66/.25)] motion-safe:transition-transform active:scale-90">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
        </button>
      )}
      {criando !== null && dia && dados && (
        <Criar dia={dia} inicio={criando} dono={outro?.id ?? eu} eu={eu} pessoas={dados.pessoas}
          etiquetas={dados.etiquetas} relerEtiquetas={relerEtiquetas} aoCriar={aoCriar} aoFechar={() => setCriando(null)} />
      )}
      {editando && dados && (
        <Editar item={editando} eu={eu} pessoas={dados.pessoas}
          etiquetas={dados.etiquetas} relerEtiquetas={relerEtiquetas} aoMudar={(novo, ops) => aoEditar(editando, novo, ops)} aoFechar={() => setEditando(null)} />
      )}
      {remarcando && hoje && <Remarcar item={remarcando} hoje={hoje} aoRemarcar={aoRemarcar} aoFechar={() => setRemarcando(null)} />}
      {aviso}
    </div>
  )
}
