import type { ItemDoDia, Tipo } from './api'
import { diaLongo, numero } from './dias'

// Um dia das telas Semana e Mês (df-8j22x.22): o número dele e uma marca para cada item, cheia para um compromisso, só o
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

export function DiaComMarcas({ deste, dia, hoje, itensDe, escolher, nome, fora = false }: Props) {
  const lidos = itensDe(deste)
  const itens = (lidos ?? []).filter(i => !i.feito)
  const quantos = itens.length === 1 ? ', 1 item' : `, ${itens.length} itens`
  const resumo = itens.length > 0 ? quantos : ''
  const escolhido = deste === dia
  const corDeFora = fora ? 'text-secundario' : ''
  const cor = deste === hoje ? 'text-alerta' : corDeFora
  return (
    <button type="button" aria-label={diaLongo(deste, hoje) + (lidos ? resumo : ', ainda não lido')} aria-pressed={escolhido} aria-current={deste === hoje ? 'date' : undefined}
      onClick={() => escolher(deste)}
      className={`min-w-0 py-1 grid justify-items-center content-start gap-[3px] rounded-[15px] -outline-offset-2 motion-safe:transition-colors ${escolhido ? 'bg-marca' : 'active:bg-ativa'}`}>
      {nome && <span className={`text-[13px] leading-[18px] font-semibold ${escolhido ? '' : 'text-secundario'}`}>{nome}</span>}
      <span className={`size-[30px] rounded-full grid place-items-center text-[16px] leading-none ${fora ? 'font-medium' : 'font-bold'} ${lidos ? '' : 'opacity-50'} ${cor} ${escolhido && deste === hoje ? 'bg-cartao' : ''}`}>
        {numero(deste)}
      </span>
      <span data-testid="marcas" className={`min-h-[15px] max-w-9 flex flex-wrap justify-center content-start gap-[3px] ${escolhido ? '' : 'text-secundario'} ${fora ? 'opacity-50' : ''}`}>
        {itens.slice(0, MAXIMO).map(i => <span key={i.id} data-tipo={i.tipo} className={`h-1.5 rounded-full ${FORMAS[i.tipo]}`} />)}
      </span>
    </button>
  )
}
