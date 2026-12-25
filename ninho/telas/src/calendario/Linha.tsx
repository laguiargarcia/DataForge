import type { ReactNode } from 'react'
import type { Pessoa } from '../pessoas'
import type { ItemDoDia, Tipo } from './api'
import { curto, horario } from './dias'
import { escura } from './Etiquetas'

// Uma linha da lista de um dia (df-8j22x.18): a marca do tipo ou, num afazer, o círculo de marcar (df-8j22x.20), o título, até
// quando vai e a inicial de quem é. A pessoa aparece por letra, nunca por cor: a cor é a da etiqueta (df-8j22x.24).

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

/** O olho riscado do item que só quem entrou vê. */
export const Escondido = () => (
  <svg role="img" aria-label="Escondido" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="shrink-0">
    <path d="M4 4l16 16M9.5 5.4A10 10 0 0 1 21 12a13 13 0 0 1-2.4 3.3M6.3 7.6A13 13 0 0 0 3 12c2 4 5.3 6.5 9 6.5a9 9 0 0 0 3.5-.7" />
  </svg>
)

// Uma barra para o compromisso e um ponto para o lembrete; o afazer tem o círculo. A cor é a da etiqueta; sem uma, neutra.
const MARCAS: Record<Exclude<Tipo, 'afazer'>, string> = {
  compromisso: 'w-1.5 h-[34px] rounded-full bg-secundario',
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

/** O círculo que se completa quando o afazer é feito. O `isolate` prende nele o z-10 do campo invisível, que senão ficaria por
 * cima do cabeçalho com a tela rolada e receberia os toques dele (df-8j22x.22). */
const Circulo = ({ titulo, feito, cor, aoTocar }: Readonly<{ titulo: string; feito: boolean; cor?: string; aoTocar: () => void }>) => (
  <span className="relative isolate size-12 shrink-0 grid place-items-center">
    <input type="checkbox" aria-label={titulo} checked={feito} onChange={aoTocar}
      className="absolute inset-0 z-10 m-0 appearance-none rounded-full cursor-pointer focus-visible:outline-2 focus-visible:outline-acento -outline-offset-2" />
    <span style={{ borderColor: escura(cor), backgroundColor: feito ? cor : undefined }}
      className={`size-6 rounded-full border-[2.5px] border-secundario grid place-items-center motion-safe:transition-[background-color,scale] motion-safe:duration-200 ${feito ? 'bg-verde scale-[1.08]' : ''}`}>
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M5 12.5l4.5 4.5L19 7.5" pathLength="24" strokeDasharray="24" strokeDashoffset={feito ? 0 : 24}
          className={`motion-safe:transition-[stroke-dashoffset] motion-safe:duration-[250ms] ${feito ? '' : 'opacity-0'}`} />
      </svg>
    </span>
  </span>
)

type Props = Readonly<{
  item: ItemDoDia; dia: string; hoje: string; pessoas: readonly Pessoa[]
  /** Um toque no título: abre a folha de editar. */
  aoAbrir: (item: ItemDoDia) => void
  /** Marca o afazer como feito, ou o desmarca. */
  aoAlternar: (item: ItemDoDia) => void
  /** Está em Atrasados: diz para quando era e oferece Remarcar. */
  aoRemarcar?: (item: ItemDoDia) => void
  /** No fim da linha: por onde se arrasta o item (puxar.tsx). */
  puxador?: ReactNode
  /** Acabou de ser marcado: enche o círculo e sai para o lado. */
  saindo?: boolean
}>

export function Linha({ item, dia, hoje, pessoas, aoAbrir, aoAlternar, aoRemarcar, puxador, saindo = false }: Props) {
  const { tipo, titulo, feito, de, ate } = item
  const texto = aoRemarcar && ate ? `era para ${curto(ate, hoje)}` : detalhe(item, dia, hoje)
  // Um afazer de vários dias fica discreto até o último, que se destaca.
  const acaba = tipo === 'afazer' && !feito && de !== ate && ate === dia
  return (
    <li className={`flex items-center gap-1 pr-3.5 border-t border-linha first:border-t-0 ${saindo ? 'motion-safe:transition-[opacity,translate] motion-safe:duration-300 motion-safe:delay-[420ms] motion-safe:opacity-0 motion-safe:translate-x-[26px]' : ''}`}>
      {tipo === 'afazer' ? <Circulo titulo={titulo} feito={feito} cor={item.cor} aoTocar={() => aoAlternar(item)} /> : (
        <span aria-hidden="true" className="w-12 shrink-0 grid place-items-center"><span style={{ backgroundColor: escura(item.cor) }} className={MARCAS[tipo]} /></span>
      )}
      <button type="button" onClick={() => aoAbrir(item)} className="flex-1 min-w-0 min-h-12 py-[11px] grid content-center rounded-[10px] -outline-offset-2">
        <span className={`font-semibold [overflow-wrap:anywhere] ${feito ? 'line-through text-secundario' : ''}`}>{titulo}</span>
        {texto && <span className={`text-[13.5px] ${acaba || aoRemarcar ? 'text-alerta font-semibold' : 'text-secundario'}`}>{texto}</span>}
      </button>
      {item.escondido && <Escondido />}
      <Iniciais dono={item.dono} pessoas={pessoas} />
      {aoRemarcar && (
        <button type="button" aria-label={`Remarcar ${titulo}`} onClick={() => aoRemarcar(item)}
          className="h-11 px-1.5 -mr-1.5 shrink-0 text-[13px] font-bold text-acento">
          Remarcar
        </button>
      )}
      {puxador}
    </li>
  )
}
