import { useState, type FormEvent, type ReactNode, type RefObject } from 'react'
import { mensagem } from '../dados'
import type { Pessoa } from '../pessoas'
import { LIMITE, type Etiqueta, type Item, type Tipo } from './api'
import { Campo, Chave, Escolha, Fileira } from './campos'
import { diaCurto, entre, hora, minutos, somar } from './dias'
import { Etiquetas } from './Etiquetas'
import { Folha } from './Folha'

// O que as folhas Criar e Editar têm em comum (df-8j22x.18, df-8j22x.21): o título, o tipo e quando; em "Mais opções", de quem é,
// se fica escondido e a etiqueta (df-8j22x.24). O compromisso tem horas ou, com "Dia inteiro", os dias De e Até; o afazer pode
// ficar sem data (df-8j22x.23). A repetição entra com as telas que a mostram.

/** O que a pessoa preenche. */
export type Rascunho = {
  titulo: string; tipo: Tipo; de: string; ate: string; diaInteiro: boolean; inicio: string; fim: string
  /** Quantos dias um compromisso com horas dura além do que elas dizem. A folha não os pede, mas não os perde ao editar. */
  aMais: number
  /** O afazer não tem dia. Os dias ficam guardados, para quando se escolher um. */
  semData: boolean
  dono: string | null; etiqueta_id: string | null; escondido: boolean
}

/** A que horas começa um compromisso de que ninguém disse a hora. */
export const INICIO = '09:00'

const maior = (a: string, b: string) => (a > b ? a : b)

/** Um compromisso de uma hora no dia, a começar em `inicio`. */
export const comecar = (dia: string, inicio: string, dono: string): Rascunho => ({
  titulo: '', tipo: 'compromisso', de: dia, ate: dia, diaInteiro: false, inicio, fim: hora(minutos(inicio) + 60), aMais: 0, semData: false, dono, etiqueta_id: null, escondido: false,
})

const semDia = (r: Rascunho) => r.tipo === 'afazer' && r.semData

const comHoras = (r: Rascunho) => r.tipo === 'compromisso' && !r.diaInteiro

/** O início noutra hora leva o fim junto: o compromisso guarda a duração, e com o fim igual ao início ela é de 24 horas. */
const comInicio = (r: Rascunho, inicio: string) => ({ inicio, fim: hora(minutos(r.fim) - minutos(r.inicio) + minutos(inicio) + 24 * 60) })

/** O fim não vem depois do início: é no dia seguinte (das 20:00 às 00:30). O servidor não adivinha, e quem diz é o `ate`. */
const viraODia = (r: Rascunho) => comHoras(r) && r.fim <= r.inicio

const ultimoDia = (r: Rascunho) => (comHoras(r) ? somar(r.de, r.aMais + Number(viraODia(r))) : r.ate)

/** O item como o servidor o recebe. Só se esconde o que é só de quem entrou (`eu`). */
export const itemDe = (r: Rascunho, eu: string): Omit<Item, 'id'> => ({
  tipo: r.tipo, titulo: r.titulo.trim(), de: semDia(r) ? null : r.de, ate: semDia(r) ? null : ultimoDia(r),
  inicio: comHoras(r) ? r.inicio : null, fim: comHoras(r) ? r.fim : null,
  dono: r.dono, etiqueta_id: r.etiqueta_id, escondido: r.escondido && r.dono === eu,
})

/** O item salvo como a folha o mostra; sem data, `dia` é o que ela propõe quando se quer uma. */
export function rascunhoDe({ tipo, titulo, de, ate, inicio, fim, dono, etiqueta_id, escondido }: Item, dia: string): Rascunho {
  const primeiro = de ?? dia
  const salvo = {
    titulo, tipo, de: primeiro, ate: ate ?? primeiro, diaInteiro: inicio === null, inicio: inicio ?? INICIO, fim: fim ?? hora(minutos(INICIO) + 60),
    aMais: 0, semData: de === null, dono, etiqueta_id, escondido,
  }
  const aMais = comHoras(salvo) ? entre(salvo.de, salvo.ate) - Number(viraODia(salvo)) : 0
  return { ...salvo, aMais, ate: comHoras(salvo) ? somar(primeiro, aMais) : salvo.ate }
}

export const TIPOS: { valor: Tipo; rotulo: string }[] = [
  { valor: 'compromisso', rotulo: 'Compromisso' }, { valor: 'afazer', rotulo: 'Afazer' }, { valor: 'lembrete', rotulo: 'Lembrete' },
]

function terminaDepois(de: string, ultimo: string) {
  if (ultimo === de) return null
  return `Termina ${ultimo === somar(de, 1) ? 'no dia seguinte, ' : ''}${diaCurto(ultimo)}.`
}

type QuandoProps = Readonly<{ rascunho: Rascunho; mudar: (parte: Partial<Rascunho>) => void }>

/** Os dias De e Até ou, num compromisso com horas, o dia e o horário; um afazer pode não ter nenhum. */
function Quando({ rascunho, mudar }: QuandoProps) {
  const { tipo, de, ate, diaInteiro, inicio, fim } = rascunho
  const mudarDia = (dia: string) => mudar({ de: dia, ate: somar(dia, entre(de, ate)) })
  const chaveSemData = tipo === 'afazer' && (
    <Chave id="sem-data" rotulo="Sem data" ligada={rascunho.semData} mudar={ligada => mudar({ semData: ligada })} />
  )
  if (semDia(rascunho)) return chaveSemData
  return (
    <>
      {chaveSemData}
      {tipo === 'compromisso' && (
        <Chave id="dia-inteiro" rotulo="Dia inteiro" ligada={diaInteiro} mudar={ligada => mudar({ diaInteiro: ligada, aMais: 0 })} />
      )}
      <Fileira>
        <span className="flex-1 font-semibold">{comHoras(rascunho) ? 'Dia' : 'De'}</span>
        <Campo rotulo={comHoras(rascunho) ? 'Dia' : 'De'} tipo="date" valor={de} mudar={mudarDia} />
      </Fileira>
      {comHoras(rascunho) ? (
        <>
          <Fileira>
            <span className="flex-1 font-semibold">Horário</span>
            <span className="flex gap-2.5">
              <Campo rotulo="Começa" tipo="time" valor={inicio} mudar={valor => mudar(comInicio(rascunho, valor))} />
              <Campo rotulo="Termina" tipo="time" valor={fim} mudar={valor => mudar({ fim: valor })} />
            </span>
          </Fileira>
          <output className="block px-1 text-[14px] text-secundario empty:hidden">
            {terminaDepois(de, ultimoDia(rascunho))}
          </output>
        </>
      ) : (
        <Fileira>
          <span className="flex-1 font-semibold">Até</span>
          <Campo rotulo="Até" tipo="date" valor={ate} min={de} mudar={valor => mudar({ ate: maior(valor, de) })} />
        </Fileira>
      )}
    </>
  )
}

type DeQuemProps = QuandoProps & Readonly<{ eu: string; outros: readonly Pessoa[] }>

function DeQuem({ rascunho: { dono, escondido }, mudar, eu, outros }: DeQuemProps) {
  return (
    <>
      <Escolha rotulo="De quem é" atual={dono} escolher={novo => mudar({ dono: novo })}
        opcoes={[{ valor: eu, rotulo: 'Meu' }, ...outros.map(p => ({ valor: p.id, rotulo: p.nome })), { valor: null, rotulo: 'Nós dois' }]} />
      {dono === eu && (
        <Chave id="esconder" rotulo={`Esconder de ${outros.map(p => p.nome).join(' e ')}`} ligada={escondido} mudar={ligada => mudar({ escondido: ligada })} />
      )}
    </>
  )
}

type Props = Readonly<{
  /** O nome da folha, o do botão que envia, e o que ele diz enquanto espera. */
  rotulo: string; botao: string; enviando: string
  inicial: Rascunho
  eu: string
  pessoas: readonly Pessoa[]
  /** As da casa, e como relê-las depois de mudar uma. */
  etiquetas: readonly Etiqueta[]; relerEtiquetas: () => Promise<void>
  /** Sem ele, as Mais opções já vêm abertas. */
  recolhe?: boolean
  foco?: RefObject<HTMLInputElement | null>
  /** Manda o item, e quem chama fecha a folha; se falhar, ela fica e diz por quê. */
  enviar: (item: Omit<Item, 'id'>) => Promise<void>
  apagar?: () => Promise<void>
  /** O que a folha mostra no lugar dos campos, enquanto não se edita. */
  ver?: ReactNode
  aoFechar: () => void
}>

export function Formulario({ rotulo, botao, enviando, inicial, eu, pessoas, etiquetas, relerEtiquetas, recolhe = false, foco, enviar, apagar, ver, aoFechar }: Props) {
  const [rascunho, setRascunho] = useState(inicial)
  const [mais, setMais] = useState(!recolhe || inicial.dono !== eu)   // de outro, já se vê de quem é
  const [indo, setIndo] = useState<'enviar' | 'apagar' | 'etiqueta' | null>(null)
  const [falha, setFalha] = useState<string | null>(null)
  const outros = pessoas.filter(p => p.id !== eu)
  const mudar = (parte: Partial<Rascunho>) => {
    if (indo) return   // o que se mudasse agora não iria no pedido, e a folha fecha quando ele volta
    setRascunho(r => ({ ...r, ...parte }))
    setFalha(null)
  }
  // A que alguém apagou com a folha aberta já não vale: o item vai sem ela. A que ele já tinha fica como está, e o servidor a dá
  // por nenhuma: se a apagada voltar, volta com ela.
  const vale = rascunho.etiqueta_id === inicial.etiqueta_id || etiquetas.some(e => e.id === rascunho.etiqueta_id)
  const etiqueta_id = vale ? rascunho.etiqueta_id : null
  const mandar = (qual: 'enviar' | 'apagar' | 'etiqueta', oQue: string, pedido: () => Promise<void>) => {
    if (indo) return
    setIndo(qual)
    setFalha(null)
    pedido().catch((e: unknown) => setFalha(`Não foi possível ${oQue}: ${mensagem(e)}`)).finally(() => setIndo(null))
  }
  const aoEnviar = (evento: FormEvent) => {
    evento.preventDefault()
    if (rascunho.titulo.trim()) mandar('enviar', botao.toLowerCase(), () => enviar(itemDe({ ...rascunho, etiqueta_id }, eu)))
  }
  return (
    <Folha rotulo={rotulo} aoFechar={aoFechar} presa={indo !== null} foco={foco}>
      {ver || <form onSubmit={aoEnviar} className="flex flex-col gap-3">
        <input ref={foco} type="text" aria-label="Título" placeholder="O que é?" value={rascunho.titulo} maxLength={LIMITE}
          autoComplete="off" enterKeyHint="done" onChange={e => mudar({ titulo: e.target.value })}
          className="w-full min-w-0 px-0.5 py-1.5 border-b-2 border-marca bg-transparent text-[22px] font-bold outline-none placeholder:text-secundario" />
        <Escolha rotulo="Tipo" opcoes={TIPOS} atual={rascunho.tipo} escolher={tipo => mudar({ tipo })} />
        <Quando rascunho={rascunho} mudar={mudar} />
        {mais ? (
          <>
            {outros.length > 0 && <DeQuem rascunho={rascunho} mudar={mudar} eu={eu} outros={outros} />}
            <Etiquetas etiquetas={etiquetas} atual={etiqueta_id} escolher={id => setRascunho(r => ({ ...r, etiqueta_id: id }))}
              ocupada={indo !== null} mandar={(oQue, pedido) => mandar('etiqueta', oQue, pedido)} reler={relerEtiquetas} />
          </>
        ) : (
          <button type="button" onClick={() => setMais(true)} className="self-start h-11 px-4 rounded-full bg-cartao font-semibold">Mais opções</button>
        )}
        {falha && <p role="alert" className="m-0 rounded-[16px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{falha}</p>}
        <div className="sticky bottom-0 flex gap-2.5">
          {apagar && (
            <button type="button" disabled={indo !== null} onClick={() => mandar('apagar', 'apagar', apagar)}
              className="h-[50px] px-5 rounded-full bg-cartao font-bold text-center text-alerta disabled:text-texto/50">
              {indo === 'apagar' ? 'Apagando…' : 'Apagar'}
            </button>
          )}
          <button type="submit" disabled={indo !== null || !rascunho.titulo.trim()}
            className="flex-1 h-[50px] rounded-full bg-marca font-bold text-center disabled:text-texto/50">
            {indo === 'enviar' ? enviando : botao}
          </button>
        </div>
      </form>}
    </Folha>
  )
}
