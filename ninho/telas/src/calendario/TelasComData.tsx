import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useDados } from '../dados'
import { Esqueleto } from '../Esqueleto'
import { entrarDeLado, useDeslizar } from '../partes'
import { lerPessoas, type Pessoa } from '../pessoas'
import { lerCarimbo, lerDias, lerEtiquetas, type Etiqueta, type Item, type ItemDoDia, type Leitura, type Mudanca } from './api'
import { Cabecalho } from './Cabecalho'
import { Criar } from './Criar'
import { classeTitulo, UmDia } from './Dia'
import { curto, diaLongo, gradeDoMes, mesAoLado, primeiroDoMes, semana, somar, tituloDaSemana, tituloDoDia, tituloDoMes } from './dias'
import { passa, type De } from './Filtro'
import { useFocoQueFica } from './foco'
import { INICIO } from './Formulario'
import { Mes } from './Mes'
import { ondeFicou, useMudancas } from './mudancas'
import { BotaoCriar, classeDoMais, NaoLeu } from './pecas'
import { useDiaQueVira, useRelogio } from './relogio'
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

const Seta = ({ rotulo, traco, aoTocar }: Readonly<{ rotulo: string; traco: string; aoTocar: () => void }>) => (
  <button type="button" aria-label={rotulo} onClick={aoTocar} className="size-11 shrink-0 rounded-full grid place-items-center text-acento active:bg-ativa">
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={traco} /></svg>
  </button>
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
  /** O dia à vista; null: hoje, também depois da meia-noite. */
  escolhido: string | null
  setEscolhido: (dia: string | null) => void
}>

export function TelasComData({ aberta, vista, eu, de, conta, filtro, aoLerPessoas, escolhido, setEscolhido }: Props) {
  const relogio = useRelogio(aberta)
  const [criando, setCriando] = useState<string | null>(null)       // a hora em que começa o item da folha aberta
  const { pagina, andar: aoLado, passo, titulo, sub } = VISTAS[vista]
  const lida = escolhido && pagina(escolhido)   // de um dia a outro da mesma semana ou do mesmo mês não relê; de hoje (null) ou para ele, sim
  const ler = useCallback(() => lerDados(vista, lida, relogio.dia), [vista, lida, relogio.dia])
  const { carga, falha, reler, tentar } = useDados(aberta, ler, 'o calendário', lerCarimbo)
  const [remarcando, setRemarcando] = useState<ItemDoDia | null>(null)
  const dados = carga.fase === 'ok' ? carga.valor : null
  const { relerAgora, relerEtiquetas, avisar, alternar, naTela: mostrar, estaSaindo, editar, falhas, porCima } = useMudancas({ dados, reler, eu })
  const hoje = dados?.hoje ?? null
  const dia = escolhido ?? hoje
  useEffect(() => { if (dados) aoLerPessoas(dados.pessoas) }, [dados, aoLerPessoas])
  const outro = dados?.pessoas.find(p => p.id === de && p.id !== eu)

  const naTela = (lista: readonly ItemDoDia[]) => lista.filter(i => passa(i, de)).map(mostrar)
  const doDia = (qual: string | null) => dados?.dias.find(d => d.dia === qual)?.itens
  const lidos = doDia(dia)
  const itens = lidos && naTela([...(dia === hoje ? dados?.atrasados ?? [] : []), ...lidos])

  useDiaQueVira(aberta, hoje, relogio.dia, reler)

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

  const aoRemarcar = (novo: string | null, ops: readonly string[]) => {
    setRemarcando(null)
    if (hoje) avisar(ondeFicou(novo, hoje), ops)
    void relerAgora()
  }

  const aoCriar = (item: Item & Mudanca) => {
    setCriando(null)
    if (!hoje) return
    if (item.de === null) return avisar('Criado sem data', [item.op_id])
    avisar(`Criado para ${curto(item.de, hoje)}`, [item.op_id])
    irPara(item.de)
    // Noutra página, a troca já relê; na mesma, só pedindo.
    if ((item.de === hoje ? null : pagina(item.de)) === lida) void relerAgora()
  }

  const itensDe = (qual: string) => { const deles = doDia(qual); return deles && naTela(deles) }
  const dias = dia && hoje ? { dia, hoje, itensDe, escolher: irPara } : null
  const falta = !itens || VISTAS[vista].dias(dia ?? '').some(d => !doDia(d))
  return (
    <div className={classeDoMais}>
      <Cabecalho titulo={dia && hoje ? titulo(dia, hoje) : NOMES[vista]} sub={dia && hoje ? sub(dia, hoje) : undefined} filtro={filtro}
        dias={dias && vista === 'semana' && <div {...gesto}><Semana {...dias} /></div>}
        aviso={falhas}>
        {dia && dia !== hoje && (
          <button type="button" onClick={() => setEscolhido(null)} className="h-11 px-1.5 shrink-0 text-[14px] font-bold text-acento">Hoje</button>
        )}
        {dia && <Seta rotulo={`${passo} anterior`} traco="M15 5l-7 7 7 7" aoTocar={() => andar(-1)} />}
        {dia && <Seta rotulo={`${passo} seguinte`} traco="M9 5l7 7-7 7" aoTocar={() => andar(1)} />}
        {conta}
      </Cabecalho>
      <main {...gesto} className={`${vista === 'semana' ? 'min-h-[calc(100dvh-303px)]' : 'min-h-[calc(100dvh-206px)]'} max-w-[480px] mx-auto px-[18px] pt-1 pb-[110px]`}>
        <div ref={conteudo} {...foco} className="grid gap-3.5 content-start outline-none">
          <NaoLeu carga={carga} falha={falha} falta={falta} reler={() => void reler()} tentar={tentar} />
          {dias && vista === 'mes' && (
            <>
              <Mes {...dias} />
              <h2 className={`${classeTitulo} text-secundario`}>{diaLongo(dias.dia, dias.hoje)}</h2>
            </>
          )}
          {carga.fase !== 'erro' && !itens && !falha && <Esqueleto className="rounded-[18px] bg-cartao" />}
          {itens && dia && hoje && dados && (
            <UmDia itens={itens} dia={dia} hoje={hoje} pessoas={dados.pessoas} outro={outro?.nome} abrir={editar}
              faixa={vista === 'hoje' ? { minuto: relogio.minuto, criarNaHora: setCriando } : undefined}
              alternar={alternar} estaSaindo={estaSaindo} remarcar={setRemarcando} />
          )}
        </div>
      </main>
      {dia && <BotaoCriar aoTocar={() => setCriando(INICIO)} />}
      {criando !== null && dia && dados && (
        <Criar dia={dia} inicio={criando} dono={outro?.id ?? eu} eu={eu} pessoas={dados.pessoas}
          etiquetas={dados.etiquetas} relerEtiquetas={relerEtiquetas} aoCriar={aoCriar} aoFechar={() => setCriando(null)} />
      )}
      {remarcando && hoje && <Remarcar item={remarcando} hoje={hoje} aoRemarcar={aoRemarcar} aoFechar={() => setRemarcando(null)} />}
      {porCima}
    </div>
  )
}
