import type { ReactNode } from 'react'
import type { Pessoa } from '../pessoas'
import type { ItemDoDia } from './api'
import { Horas, type ComHoras } from './Horas'
import { Linha } from './Linha'

// Os itens de um dia, em grupos: os atrasados, os lembretes, o que há a fazer, os horários e os feitos, recolhidos no fim
// (df-8j22x.18, df-8j22x.20). É o conteúdo da tela Hoje e, embaixo dos dias, o das telas Semana e Mês (df-8j22x.22); a Sem data
// mostra os seus como os de hoje (df-8j22x.23).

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

export const classeTitulo = 'm-0 px-1 text-[14px] font-bold'

type DiaProps = Readonly<{
  itens: readonly ItemDoDia[]; dia: string; hoje: string; pessoas: readonly Pessoa[]
  /** Com ele, a tela Hoje: a faixa das horas, com a linha de agora e cada hora vazia um botão. Sem ele, os horários são uma lista. */
  faixa?: Readonly<{ minuto: number; criarNaHora: (inicio: string) => void }>
  /** O nome de quem se escolheu no filtro, sem ser quem entrou: primeiro vem quando está ocupado. */
  outro?: string
  /** O que se diz quando não há nada. */
  vazio?: string
  abrir: (item: ItemDoDia) => void
  alternar: (item: ItemDoDia) => void; estaSaindo: (item: ItemDoDia) => boolean; remarcar?: (item: ItemDoDia) => void
  /** O que há no fim de cada linha de A fazer. */
  puxador?: (item: ItemDoDia) => ReactNode
}>

export function UmDia({ itens, dia, hoje, pessoas, faixa, outro, vazio = 'Dia livre', abrir, alternar, estaSaindo, remarcar, puxador }: DiaProps) {
  if (itens.length === 0) return <p className="m-0 p-5 rounded-[18px] bg-cartao text-secundario text-center">{vazio}</p>
  const { atrasados, lembretes, aFazer, inteiros, comHoras, feitos } = partesDoDia(itens, dia, hoje, estaSaindo)
  const lista = (rotulo: string, linhas: readonly ItemDoDia[], { aoRemarcar, noFim }: Readonly<{ aoRemarcar?: NonNullable<typeof remarcar>; noFim?: NonNullable<typeof puxador> }> = {}) => linhas.length > 0 && (
    <ul aria-label={rotulo} className="m-0 p-0 list-none rounded-[18px] bg-cartao overflow-hidden">
      {linhas.map(i => (
        <Linha key={i.id} item={i} dia={dia} hoje={hoje} pessoas={pessoas} aoAbrir={abrir} aoAlternar={alternar} aoRemarcar={aoRemarcar} puxador={noFim?.(i)} saindo={estaSaindo(i)} />
      ))}
    </ul>
  )
  const horarios = inteiros.length + comHoras.length > 0 && (
    <section className="grid gap-[7px]">
      <h2 className={`${classeTitulo} text-secundario`}>{outro ? `Horários de ${outro}` : 'Horários'}</h2>
      {faixa ? lista('Dia inteiro', inteiros) : lista('Horários', [...inteiros, ...comHoras])}
      {faixa && comHoras.length > 0 && (
        <Horas itens={comHoras} dia={dia} hoje={hoje} pessoas={pessoas} agora={dia === hoje ? faixa.minuto : null} aoAbrir={abrir} aoTocarNaHora={faixa.criarNaHora} />
      )}
    </section>
  )
  return (
    <>
      {outro && horarios}
      {atrasados.length > 0 && (
        <section className="grid gap-[7px]">
          <h2 className={`${classeTitulo} text-alerta`}>Atrasados</h2>
          {lista('Atrasados', atrasados, { aoRemarcar: remarcar })}
        </section>
      )}
      {!outro && lista('Lembretes', lembretes)}
      {aFazer.length > 0 && (
        <section className="grid gap-[7px]">
          <h2 className={`${classeTitulo} text-secundario`}>A fazer</h2>
          {lista('A fazer', aFazer, { noFim: puxador })}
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
