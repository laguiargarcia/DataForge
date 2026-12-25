import type { Pessoa } from '../pessoas'
import type { ItemDoDia } from './api'
import { hora, horario, minutos, type Horario } from './dias'
import { Escondido, Iniciais } from './Linha'

// A faixa das horas de um dia (df-8j22x.18): os compromissos na altura da hora, lado a lado quando se sobrepõem, na cor da etiqueta, a linha de
// agora, e cada hora vazia um botão que cria ali. Desenhada à mão, sem biblioteca de calendário.

/** Um compromisso com horas. */
export type ComHoras = ItemDoDia & Horario

/** Um compromisso na faixa, em minutos do dia à vista, na sua coluna entre as que o grupo dele pede. */
export type Bloco = { item: ComHoras; inicio: number; fim: number; coluna: number; colunas: number }

const DIA = 24 * 60
const MINIMO = 30         // um compromisso curto ocupa meia hora, para o título caber
const ALTURA = 54         // px de uma hora
const TOPO = 18           // px antes da primeira hora: o rótulo dela sobe metade
const ESQUERDA = 58       // px das horas escritas
const LINHA_DO_TITULO = 18

/** A parte de um compromisso que é do dia à vista: um jantar até 00:30 ocupa o fim de um dia e o começo do outro. */
function noDia(item: ComHoras, dia: string): Bloco {
  const inicio = Math.min(item.de === dia ? minutos(item.inicio) : 0, DIA - MINIMO)
  const fim = item.ate === dia ? minutos(item.fim) : DIA
  return { item, inicio, fim: Math.max(fim, inicio + MINIMO), coluna: 0, colunas: 1 }
}

/** Onde cada compromisso fica e de que hora a que hora a faixa vai: uma antes do primeiro, uma depois do último. */
export function faixa(itens: readonly ComHoras[], dia: string): { blocos: Bloco[]; primeira: number; ultima: number } {
  const blocos = itens.map(i => noDia(i, dia)).sort((a, b) => a.inicio - b.inicio)
  let grupo: Bloco[] = []    // os que se sobrepõem, em cadeia
  let fins: number[] = []    // quando cada coluna do grupo fica livre
  const fechar = () => {
    for (const bloco of grupo) bloco.colunas = fins.length
    grupo = []
    fins = []
  }
  for (const bloco of blocos) {
    if (bloco.inicio >= Math.max(...fins)) fechar()
    const livre = fins.findIndex(fim => fim <= bloco.inicio)
    bloco.coluna = livre < 0 ? fins.length : livre
    fins[bloco.coluna] = bloco.fim
    grupo.push(bloco)
  }
  fechar()
  const primeira = Math.max(0, Math.floor(Math.min(...blocos.map(b => b.inicio)) / 60) - 1)
  const ultima = Math.min(24, Math.max(Math.ceil(Math.max(...blocos.map(b => b.fim)) / 60) + 1, primeira + 4))
  return { blocos, primeira, ultima }
}

type BlocoProps = Readonly<{ bloco: Bloco; primeira: number; dia: string; hoje: string; pessoas: readonly Pessoa[]; aoAbrir: (item: ItemDoDia) => void }>

function BlocoNaFaixa({ bloco, primeira, dia, hoje, pessoas, aoAbrir }: BlocoProps) {
  const { item, inicio, fim, coluna, colunas } = bloco
  const altura = (fim - inicio) / 60 * ALTURA - 3
  const baixo = altura < 45      // título e horas numa linha só
  const linhas = Math.max(1, Math.floor((altura - 30) / LINHA_DO_TITULO))   // as que cabem acima das horas
  // Com três ou mais lado a lado as horas não cabem: a altura no dia as diz, e quem ouve a tela as ouve.
  const horas = <span className={colunas < 3 ? 'flex-1 min-w-0 truncate text-[13px] leading-[17px]' : 'sr-only'}>{horario(item, dia, hoje)}</span>
  const donos = <span className="flex items-center gap-1">{item.escondido && <Escondido />}<Iniciais dono={item.dono} pessoas={pessoas} /></span>
  return (
    <li className="absolute rounded-[12px] bg-linha overflow-hidden"
      style={{
        backgroundColor: item.cor, top: TOPO + (inicio / 60 - primeira) * ALTURA + 1, height: altura,
        left: `calc(${ESQUERDA}px + (100% - ${ESQUERDA + 10}px) * ${coluna / colunas})`,
        width: `calc((100% - ${ESQUERDA + 10}px) / ${colunas} - 3px)`,
      }}>
      <button type="button" onClick={() => aoAbrir(item)} className="size-full px-2.5 flex flex-col justify-center rounded-[12px] -outline-offset-2">
        {baixo ? (
          <span className="w-full flex items-center gap-1.5">
            <span className="min-w-0 truncate text-[15px] leading-[18px] font-bold">{item.titulo}</span>
            {horas}
            <span className="ml-auto">{donos}</span>
          </span>
        ) : (
          <>
            <span style={{ WebkitLineClamp: linhas }}
              className="mt-1 text-[15px] leading-[18px] font-bold overflow-hidden [display:-webkit-box] [-webkit-box-orient:vertical] [overflow-wrap:anywhere]">
              {item.titulo}
            </span>
            <span className="w-full mb-1 flex-1 flex items-start gap-1">{horas}<span className="ml-auto self-end">{donos}</span></span>
          </>
        )}
      </button>
    </li>
  )
}

type Props = Readonly<{
  itens: readonly ComHoras[]; dia: string; hoje: string; pessoas: readonly Pessoa[]
  /** O minuto de agora, só quando o dia à vista é hoje. */
  agora: number | null
  /** Um toque num compromisso: abre a folha de editar. */
  aoAbrir: (item: ItemDoDia) => void
  /** Um toque numa hora vazia: cria um compromisso que começa nela. */
  aoTocarNaHora: (inicio: string) => void
}>

export function Horas({ itens, dia, hoje, pessoas, agora, aoAbrir, aoTocarNaHora }: Props) {
  const { blocos, primeira, ultima } = faixa(itens, dia)
  const horas = Array.from({ length: ultima - primeira }, (_, k) => hora((primeira + k) * 60))
  return (
    <div className="relative rounded-[18px] bg-cartao overflow-hidden pt-[18px] pb-1.5">
      {horas.map(h => (
        <button key={h} type="button" aria-label={`Criar às ${h}`} onClick={() => aoTocarNaHora(h)}
          style={{ height: ALTURA }} className="group relative block w-full">
          <span aria-hidden="true" className="absolute left-0 w-[46px] -top-[9px] text-right text-[13px] leading-[18px] font-semibold text-secundario">{h}</span>
          <span aria-hidden="true" className="absolute left-[54px] right-0 top-0 border-t border-linha" />
          <span aria-hidden="true" className="absolute left-14 right-0.5 inset-y-0.5 rounded-[10px] group-active:bg-ativa" />
        </button>
      ))}
      <ul aria-label="Compromissos com hora" className="m-0 p-0 list-none">
        {blocos.map(b => <BlocoNaFaixa key={b.item.id} bloco={b} primeira={primeira} dia={dia} hoje={hoje} pessoas={pessoas} aoAbrir={aoAbrir} />)}
      </ul>
      {agora !== null && agora >= primeira * 60 && agora < ultima * 60 && (
        <div style={{ top: TOPO + (agora / 60 - primeira) * ALTURA }}
          className="absolute left-[50px] right-0 border-t-2 border-alerta pointer-events-none before:content-[''] before:absolute before:-left-px before:-top-1.5 before:size-2.5 before:rounded-full before:bg-alerta">
          <span className="sr-only">Agora, {hora(agora)}</span>
        </div>
      )}
    </div>
  )
}
