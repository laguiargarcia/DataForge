import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { mensagem, useDados } from '../dados'
import { useDesfazer } from '../desfazer'
import { Esqueleto } from '../Esqueleto'
import { classeBotao } from '../listas'
import { entrarDeLado, useDeslizar } from '../partes'
import { lerPessoas, type Pessoa } from '../pessoas'
import { ErroPedido } from '../pedido'
import { desfazer, lerCarimbo, lerDias, type Item, type ItemDoDia, type Leitura, type Mudanca } from './api'
import { Cabecalho } from './Cabecalho'
import { Criar } from './Criar'
import { curto, diaLongo, doAparelho, entre, somar, tituloDoDia } from './dias'
import { Editar } from './Editar'
import { passa, type De } from './Filtro'
import { useFocoQueFica } from './foco'
import { INICIO } from './Formulario'
import { Horas, type ComHoras } from './Horas'
import { Linha } from './Linha'
import { useMarcar } from './marcar'
import { Remarcar } from './Remarcar'

// A tela Hoje (df-8j22x.18): um dia por vez, os lembretes, o que há a fazer e os horários, com o dia inteiro acima da faixa das
// horas. As setas e o dedo para o lado trocam o dia; o "+" e uma hora vazia criam. Relê quando o carimbo muda (src/dados.ts):
// o que se cria num celular aparece no outro. O afazer se marca no círculo e vai para os Feitos, recolhidos no fim; o que passou
// do dia fica em hoje, em Atrasados, com Remarcar; e o aviso de cada mudança a desfaz (df-8j22x.20). Um toque num item o edita, e o
// filtro mostra o de um só (df-8j22x.21).

const VOLTA = 7               // dias lidos de cada lado do dia à vista: o vizinho já está na mão quando o dedo passa
const TIQUE = 20_000
const ATE_O_DIA_VIRAR = 30_000   // de quanto em quanto tempo relê com o dia do servidor diferente do do aparelho

type Dados = Leitura & { pessoas: Pessoa[] }

const lerEmVolta = (dia: string) => lerDias(somar(dia, -VOLTA), somar(dia, VOLTA))

/** Os dias em volta do escolhido ou, sem um, de hoje. Hoje quem diz é o servidor: o dia do aparelho é só por onde começar
 * a pedir, e um relógio muito errado custa um segundo pedido. */
async function lerDados(escolhido: string | null, palpite: string): Promise<Dados> {
  const [lido, pessoas] = await Promise.all([lerEmVolta(escolhido ?? palpite), lerPessoas()])
  const longe = escolhido === null && Math.abs(entre(palpite, lido.hoje)) > VOLTA
  return { ...(longe ? await lerEmVolta(lido.hoje) : lido), pessoas }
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

/** O compromisso que toma o dia: sem horas, ou com horas que começaram antes e acabam depois dele. */
const tomaODia = (i: ItemDoDia, dia: string) => i.inicio === null || (i.de !== null && i.ate !== null && i.de < dia && i.ate > dia)

/** Os itens de um dia nas partes da tela, cada uma na ordem do servidor. O que passou do último dia só é atrasado em `hoje`; o que
 * se acabou de marcar (`fica`) ainda está no lugar de antes. */
function partesDoDia(itens: readonly ItemDoDia[], dia: string, hoje: string, fica: (i: ItemDoDia) => boolean) {
  const compromissos = itens.filter(i => i.tipo === 'compromisso')
  const afazeres = itens.filter(i => i.tipo === 'afazer')
  const abertos = afazeres.filter(i => !i.feito || fica(i))
  const atrasou = (i: ItemDoDia) => dia === hoje && i.ate !== null && i.ate < hoje
  return {
    atrasados: abertos.filter(atrasou),
    lembretes: itens.filter(i => i.tipo === 'lembrete'),
    aFazer: abertos.filter(i => !atrasou(i)),
    feitos: afazeres.filter(i => i.feito && !fica(i)),
    inteiros: compromissos.filter(i => tomaODia(i, dia)),
    comHoras: compromissos.filter((i): i is ComHoras => !tomaODia(i, dia)),
  }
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

type RecolhidoProps = Readonly<{ rotulo: string; children: ReactNode }>

/** Uma lista que só se vê com um toque no título dela. */
const Recolhido = ({ rotulo, children }: RecolhidoProps) => (
  <details className="group">
    <summary className={`${classeTitulo} min-h-11 flex items-center gap-1.5 text-secundario list-none cursor-pointer [&::-webkit-details-marker]:hidden`}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
        className="motion-safe:transition-transform group-open:rotate-90"><path d="M9 5l7 7-7 7" /></svg>
      {rotulo}
    </summary>
    {children}
  </details>
)

const classeTitulo = 'm-0 px-1 text-[14px] font-bold'

type DiaProps = Readonly<{
  itens: readonly ItemDoDia[]; dia: string; hoje: string; pessoas: readonly Pessoa[]; minuto: number; criarNaHora: (inicio: string) => void
  /** O nome de quem se escolheu no filtro, sem ser quem entrou: primeiro vem quando está ocupado. */
  outro?: string
  abrir: (item: ItemDoDia) => void
  alternar: (item: ItemDoDia) => void; estaSaindo: (item: ItemDoDia) => boolean; remarcar: (item: ItemDoDia) => void
}>

function UmDia({ itens, dia, hoje, pessoas, minuto, criarNaHora, outro, abrir, alternar, estaSaindo, remarcar }: DiaProps) {
  if (itens.length === 0) return <p className="m-0 p-5 rounded-[18px] bg-cartao text-secundario text-center">Dia livre</p>
  const { atrasados, lembretes, aFazer, inteiros, comHoras, feitos } = partesDoDia(itens, dia, hoje, estaSaindo)
  const lista = (rotulo: string, linhas: readonly ItemDoDia[], aoRemarcar?: (item: ItemDoDia) => void) => linhas.length > 0 && (
    <ul aria-label={rotulo} className="m-0 p-0 list-none rounded-[18px] bg-cartao overflow-hidden">
      {linhas.map(i => (
        <Linha key={i.id} item={i} dia={dia} hoje={hoje} pessoas={pessoas} aoAbrir={abrir} aoAlternar={alternar} aoRemarcar={aoRemarcar} saindo={estaSaindo(i)} />
      ))}
    </ul>
  )
  const horarios = inteiros.length + comHoras.length > 0 && (
    <section className="grid gap-[7px]">
      <h2 className={`${classeTitulo} text-secundario`}>{outro ? `Horários de ${outro}` : 'Horários'}</h2>
      {lista('Dia inteiro', inteiros)}
      {comHoras.length > 0 && (
        <Horas itens={comHoras} dia={dia} hoje={hoje} pessoas={pessoas} agora={dia === hoje ? minuto : null} aoAbrir={abrir} aoTocarNaHora={criarNaHora} />
      )}
    </section>
  )
  return (
    <>
      {outro && horarios}
      {atrasados.length > 0 && (
        <section className="grid gap-[7px]">
          <h2 className={`${classeTitulo} text-alerta`}>Atrasados</h2>
          {lista('Atrasados', atrasados, remarcar)}
        </section>
      )}
      {!outro && lista('Lembretes', lembretes)}
      {aFazer.length > 0 && (
        <section className="grid gap-[7px]">
          <h2 className={`${classeTitulo} text-secundario`}>A fazer</h2>
          {lista('A fazer', aFazer)}
        </section>
      )}
      {!outro && horarios}
      {outro && lembretes.length > 0 && (
        <Recolhido key={`lembretes ${dia}`} rotulo={`${lembretes.length} ${lembretes.length === 1 ? 'lembrete' : 'lembretes'}`}>{lista('Lembretes', lembretes)}</Recolhido>
      )}
      {feitos.length > 0 && <Recolhido key={`feitos ${dia}`} rotulo={`Feitos (${feitos.length})`}>{lista('Feitos', feitos)}</Recolhido>}
    </>
  )
}

type Props = Readonly<{
  aberta: boolean
  /** O id de quem entrou, e de quem são os itens que se mostram. */
  eu: string; de: De
  /** O botão da conta e o filtro, da casca: ficam no alto de toda tela. */
  conta: ReactNode; filtro: ReactNode
  /** As pessoas da casa, a cada leitura: o filtro as oferece. */
  aoLerPessoas: (pessoas: readonly Pessoa[]) => void
}>

export function Hoje({ aberta, eu, de, conta, filtro, aoLerPessoas }: Props) {
  const relogio = useRelogio(aberta)
  const [escolhido, setEscolhido] = useState<string | null>(null)   // null: hoje, também depois da meia-noite
  const [criando, setCriando] = useState<string | null>(null)       // a hora em que começa o item da folha aberta
  const ler = useCallback(() => lerDados(escolhido, relogio.dia), [escolhido, relogio.dia])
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
  const doDia = dados?.dias.find(d => d.dia === dia)?.itens
  const itens = doDia && [...(dia === hoje ? dados?.atrasados ?? [] : []), ...doDia].filter(i => passa(i, de)).map(comMarca)

  // O relógio do servidor atrás do daqui: à meia-noite a leitura ainda disse o dia velho, e o carimbo não muda quando ele vira.
  const desacertado = hoje !== null && hoje !== relogio.dia
  useEffect(() => {
    if (!aberta || !desacertado) return
    const espera = setInterval(() => { if (document.visibilityState === 'visible') void reler(true) }, ATE_O_DIA_VIRAR)
    return () => clearInterval(espera)
  }, [aberta, desacertado, reler])

  const irPara = (novo: string) => setEscolhido(novo === hoje ? null : novo)
  const andar = (n: number) => { if (dia) irPara(somar(dia, n)) }
  const gesto = useDeslizar(andar)
  const conteudo = useRef<HTMLDivElement>(null)
  const foco = useFocoQueFica(conteudo, dia)
  const anterior = useRef<string | null>(null)
  useEffect(() => {
    const de = anterior.current
    anterior.current = dia
    if (de && dia && de !== dia) entrarDeLado(conteudo.current, dia > de ? 1 : -1)
  }, [dia])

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

  const aoCriar = (item: Item & Mudanca) => {
    setCriando(null)
    if (!item.de || !hoje) return
    avisar(`Criado para ${curto(item.de, hoje)}`, [item.op_id])
    if (item.de === dia) void relerAgora()
    else irPara(item.de)   // o outro dia relê sozinho
  }

  return (
    // O aviso de criado fica acima do "+", que ocupa este tanto a partir da barra.
    <div className="[--altura-do-polegar:76px]">
      <Cabecalho titulo={dia && hoje ? tituloDoDia(dia, hoje) : 'Hoje'} sub={dia && hoje ? diaLongo(dia, hoje) : undefined} filtro={filtro}
        aviso={falhas.size > 0 && <Falhas falhas={falhas} aoFechar={() => setFalhas(new Map())} />}>
        {dia && dia !== hoje && (
          <button type="button" onClick={() => setEscolhido(null)} className="h-11 px-1.5 shrink-0 text-[14px] font-bold text-acento">Hoje</button>
        )}
        {dia && <Seta rotulo="Dia anterior" traco="M15 5l-7 7 7 7" aoTocar={() => andar(-1)} />}
        {dia && <Seta rotulo="Dia seguinte" traco="M9 5l7 7-7 7" aoTocar={() => andar(1)} />}
        {conta}
      </Cabecalho>
      <main {...gesto} className="min-h-[calc(100dvh-206px)] max-w-[480px] mx-auto px-[18px] pt-1 pb-[110px]">
        <div ref={conteudo} {...foco} className="grid gap-3.5 content-start outline-none">
          {falha && (
            <div role="alert" className="rounded-[18px] bg-alerta-fundo px-4 py-3 text-alerta">
              <p className="m-0 break-words">{falha}</p>
              {!itens && <button type="button" onClick={() => void reler()} className="h-11 font-semibold underline">Tentar de novo</button>}
            </div>
          )}
          {carga.fase === 'erro' && (
            <div className="rounded-[18px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0 break-words">Não foi possível carregar o calendário: {carga.mensagem}</p>
              <button type="button" onClick={tentar} className={classeBotao}>Tentar de novo</button>
            </div>
          )}
          {carga.fase !== 'erro' && !itens && !falha && <Esqueleto className="rounded-[18px] bg-cartao" />}
          {itens && dia && hoje && dados && (
            <UmDia itens={itens} dia={dia} hoje={hoje} pessoas={dados.pessoas} minuto={relogio.minuto} criarNaHora={setCriando} outro={outro?.nome} abrir={setEditando}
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
        <Criar dia={dia} inicio={criando} dono={outro?.id ?? eu} eu={eu} pessoas={dados.pessoas} aoCriar={aoCriar} aoFechar={() => setCriando(null)} />
      )}
      {editando && dados && (
        <Editar item={editando} eu={eu} pessoas={dados.pessoas} aoMudar={(novo, ops) => aoEditar(editando, novo, ops)} aoFechar={() => setEditando(null)} />
      )}
      {remarcando && hoje && <Remarcar item={remarcando} hoje={hoje} aoRemarcar={aoRemarcar} aoFechar={() => setRemarcando(null)} />}
      {aviso}
    </div>
  )
}
