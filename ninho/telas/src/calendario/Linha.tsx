import type { Pessoa } from '../pessoas'
import type { ItemDoDia, Tipo } from './api'
import { curto, horario } from './dias'

// Uma linha da lista de um dia (df-8j22x.18): a marca do tipo, o título, até quando vai e a inicial de quem é. A pessoa
// aparece por letra, nunca por cor: a cor é a da etiqueta (df-8j22x.24).

export const inicial = (nome: string) => [...nome][0]?.toUpperCase()

/** A inicial de quem é o item; um item sem dono é dos dois, com a inicial de cada um. */
export function Iniciais({ dono, pessoas }: Readonly<{ dono: string | null; pessoas: readonly Pessoa[] }>) {
  const donos = dono === null ? pessoas : pessoas.filter(p => p.id === dono)
  if (donos.length === 0) return null   // de quem não está mais na casa
  return (
    <span role="img" aria-label={dono === null ? 'Nós dois' : donos[0].nome} className="flex shrink-0">
      {donos.map(p => (
        <span key={p.id} className="size-[22px] rounded-full bg-cartao border-[1.5px] border-texto grid place-items-center text-[11px] leading-none font-bold not-first:-ml-[7px]">
          {inicial(p.nome)}
        </span>
      ))}
    </span>
  )
}

// Uma barra para o compromisso, um ponto para o lembrete e, em contorno, para o afazer: pequeno, para não parecer a caixa
// de marcar, que chega com o feito (df-8j22x.20).
const MARCAS: Record<Tipo, string> = {
  compromisso: 'w-1.5 h-[34px] rounded-full bg-marca',
  afazer: 'size-2.5 rounded-full border-2 border-secundario',
  lembrete: 'size-2.5 rounded-full bg-secundario',
}

/** O que a linha diz além do título: até quando o item vai, visto de `dia`. */
export function detalhe(item: ItemDoDia, dia: string, hoje: string): string {
  const { tipo, de, ate, inicio, fim } = item
  if (de === null || ate === null) return ''
  if (inicio !== null && fim !== null) return horario({ de, ate, inicio, fim }, dia, hoje)
  const partes: string[] = []
  if (tipo === 'lembrete') partes.push('lembrete')
  if (tipo === 'compromisso') partes.push('dia inteiro')
  if (ate !== de) {
    const ultimo = dia === hoje ? 'último dia, até hoje' : 'último dia'
    partes.push(ate === dia ? ultimo : `até ${curto(ate, hoje)}`)
  }
  return partes.join(' · ')
}

type Props = Readonly<{ item: ItemDoDia; dia: string; hoje: string; pessoas: readonly Pessoa[] }>

export function Linha({ item, dia, hoje, pessoas }: Props) {
  const texto = detalhe(item, dia, hoje)
  // Um afazer de vários dias fica discreto até o último, que se destaca.
  const acaba = item.tipo === 'afazer' && item.de !== item.ate && item.ate === dia
  return (
    <li className="flex items-center gap-1 pr-3.5 border-t border-linha first:border-t-0">
      <span aria-hidden="true" className="w-12 shrink-0 grid place-items-center"><span className={MARCAS[item.tipo]} /></span>
      <span className="flex-1 min-w-0 min-h-12 py-[11px] grid content-center">
        <span className="font-semibold [overflow-wrap:anywhere]">{item.titulo}</span>
        {texto && <span className={`text-[13.5px] ${acaba ? 'text-alerta font-semibold' : 'text-secundario'}`}>{texto}</span>}
      </span>
      <Iniciais dono={item.dono} pessoas={pessoas} />
    </li>
  )
}
