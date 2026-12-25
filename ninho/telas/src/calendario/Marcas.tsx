import type { ItemDoDia, Tipo } from './api'
import { diaLongo, numero } from './dias'

// Um dia das telas Semana, Mês (df-8j22x.22) e Sem data (df-8j22x.23): o número dele e uma marca para cada item, cheia para um compromisso, só o
// contorno para um afazer e um ponto para um lembrete. A cor virá da etiqueta (df-8j22x.24).

const MAXIMO = 4

const FORMAS: Record<Tipo, string> = {
  compromisso: 'w-[13px] bg-current',
  afazer: 'w-[13px] border-[1.5px] border-current',
  lembrete: 'w-1.5 bg-current',
}

/** O que as duas telas recebem: o dia escolhido, o que há em cada dia (undefined: ainda não lido) e o que um toque num deles faz. */
export type DiasProps = Readonly<{ dia: string; hoje: string; itensDe: (dia: string) => readonly ItemDoDia[] | undefined; escolher: (dia: string) => void }>

type Props = DiasProps & Readonly<{
  /** O dia desta casa; `dia` é o escolhido. */
  deste: string
  /** O nome do dia da semana, acima do número. */
  nome?: string
  /** De outro mês: apagado. */
  fora?: boolean
}>

const abertos = (lidos: readonly ItemDoDia[] | undefined) => (lidos ?? []).filter(i => !i.feito)

/** "seg, 21 de dezembro, 2 itens". */
export function dizerDia(deste: string, hoje: string, lidos: readonly ItemDoDia[] | undefined) {
  const { length } = abertos(lidos)
  const quantos = length === 1 ? ', 1 item' : `, ${length} itens`
  const resumo = length > 0 ? quantos : ''
  return diaLongo(deste, hoje) + (lidos ? resumo : ', ainda não lido')
}

export const classeDia = 'min-w-0 py-1 grid justify-items-center content-start gap-[3px] rounded-[15px] motion-safe:transition-colors'

type RostoProps = Pick<Props, 'deste' | 'hoje' | 'nome' | 'fora'> & Readonly<{ lidos: readonly ItemDoDia[] | undefined; escolhido: boolean }>

/** O que se vê de um dia; quem o põe na tela dá o fundo (`classeDia`) e o que ele diz (`dizerDia`). */
export function RostoDoDia({ deste, hoje, lidos, escolhido, nome, fora = false }: RostoProps) {
  const corDeFora = fora ? 'text-secundario' : ''
  const cor = deste === hoje ? 'text-alerta' : corDeFora
  return (
    <>
      {nome && <span className={`text-[13px] leading-[18px] font-semibold ${escolhido ? '' : 'text-secundario'}`}>{nome}</span>}
      <span className={`size-[30px] rounded-full grid place-items-center text-[16px] leading-none ${fora ? 'font-medium' : 'font-bold'} ${lidos ? '' : 'opacity-50'} ${cor} ${escolhido && deste === hoje ? 'bg-cartao' : ''}`}>
        {numero(deste)}
      </span>
      <span data-testid="marcas" className={`min-h-[15px] max-w-9 flex flex-wrap justify-center content-start gap-[3px] ${escolhido ? '' : 'text-secundario'} ${fora ? 'opacity-50' : ''}`}>
        {abertos(lidos).slice(0, MAXIMO).map(i => <span key={i.id} data-tipo={i.tipo} className={`h-1.5 rounded-full ${FORMAS[i.tipo]}`} />)}
      </span>
    </>
  )
}

export function DiaComMarcas({ deste, dia, hoje, itensDe, escolher, nome, fora }: Props) {
  const lidos = itensDe(deste)
  const escolhido = deste === dia
  return (
    <button type="button" aria-label={dizerDia(deste, hoje, lidos)} aria-pressed={escolhido} aria-current={deste === hoje ? 'date' : undefined}
      onClick={() => escolher(deste)} className={`${classeDia} -outline-offset-2 ${escolhido ? 'bg-marca' : 'active:bg-ativa'}`}>
      <RostoDoDia deste={deste} hoje={hoje} lidos={lidos} escolhido={escolhido} nome={nome} fora={fora} />
    </button>
  )
}
