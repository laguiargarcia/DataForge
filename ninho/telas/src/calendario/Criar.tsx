import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { mensagem } from '../dados'
import { criar, LIMITE, type Item, type NovoItem, type Tipo } from './api'
import { diaCurto, entre, hora, minutos, somar } from './dias'
import { Folha } from './Folha'

// Criar um item pelo "+" (df-8j22x.18): o título, o tipo e quando. O compromisso tem horas ou, com "Dia inteiro", os dias De e
// Até. O resto (de quem é, esconder, etiqueta, repetir) e o afazer sem data entram com as telas que os mostram.

/** O que a pessoa preenche. */
export type Rascunho = {
  titulo: string; tipo: Tipo; de: string; ate: string; diaInteiro: boolean; inicio: string; fim: string
}

/** Um UUID sem os traços. Não por randomUUID, que o navegador só dá a uma página https: por http o "+" não abriria. */
const novoId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('')
const maior = (a: string, b: string) => (a > b ? a : b)

/** Um compromisso de uma hora no dia, a começar em `inicio`. */
const comecar = (dia: string, inicio: string): Rascunho => ({
  titulo: '', tipo: 'compromisso', de: dia, ate: dia, diaInteiro: false, inicio, fim: hora(minutos(inicio) + 60),
})

const comHoras = (r: Rascunho) => r.tipo === 'compromisso' && !r.diaInteiro

/** O início noutra hora leva o fim junto: o compromisso guarda a duração, e com o fim igual ao início ela é de 24 horas. */
const comInicio = (r: Rascunho, inicio: string) => ({ inicio, fim: hora(minutos(r.fim) - minutos(r.inicio) + minutos(inicio) + 24 * 60) })

/** O fim não vem depois do início: é no dia seguinte (das 20:00 às 00:30). O servidor não adivinha, e quem diz é o `ate`. */
const viraODia = (r: Rascunho) => comHoras(r) && r.fim <= r.inicio

/** O item como o servidor o recebe, fora o id. Sem `dono`: é de quem cria. */
export function itemDe(r: Rascunho): NovoItem {
  const item = { tipo: r.tipo, titulo: r.titulo.trim(), de: r.de }
  if (!comHoras(r)) return { ...item, ate: r.ate }
  return { ...item, ate: viraODia(r) ? somar(r.de, 1) : r.de, inicio: r.inicio, fim: r.fim }
}

const TIPOS: { tipo: Tipo; rotulo: string }[] = [
  { tipo: 'compromisso', rotulo: 'Compromisso' }, { tipo: 'afazer', rotulo: 'Afazer' }, { tipo: 'lembrete', rotulo: 'Lembrete' },
]
const ATALHOS = [{ rotulo: 'Hoje', dias: 0 }, { rotulo: 'Amanhã', dias: 1 }, { rotulo: 'Em 7 dias', dias: 7 }]

// Sem o ícone do relógio, que num celular não abre nada a mais que o próprio campo e, numa tela estreita, comia o fim da hora.
const classeCampo = 'h-10 px-2 rounded-[11px] bg-faixa text-texto [&[type=time]::-webkit-calendar-picker-indicator]:hidden'

const Fileira = ({ children }: Readonly<{ children: ReactNode }>) => (
  <div className="flex flex-wrap items-center gap-2.5 rounded-[16px] bg-cartao px-3.5 py-[5px] min-h-[50px]">{children}</div>
)

type CampoProps = Readonly<{ rotulo: string; tipo: 'date' | 'time'; valor: string; min?: string; mudar: (valor: string) => void }>

/** Um campo de dia ou de hora. Apagá-lo não vale: sem dia ou sem hora não há o que criar. */
const Campo = ({ rotulo, tipo, valor, min, mudar }: CampoProps) => (
  <input type={tipo} aria-label={rotulo} value={valor} min={min} required className={classeCampo}
    onChange={e => { if (e.target.value) mudar(e.target.value) }} />
)

type QuandoProps = Readonly<{ rascunho: Rascunho; mudar: (parte: Partial<Rascunho>) => void }>

/** Os dias De e Até ou, num compromisso com horas, o dia e o horário. */
function Quando({ rascunho, mudar }: QuandoProps) {
  const { tipo, de, ate, diaInteiro, inicio, fim } = rascunho
  const mudarDia = (dia: string) => mudar({ de: dia, ate: somar(dia, entre(de, ate)) })
  return (
    <>
      {tipo === 'compromisso' && (
        <Fileira>
          <span id="dia-inteiro" className="flex-1 font-semibold">Dia inteiro</span>
          <button type="button" role="switch" aria-checked={diaInteiro} aria-labelledby="dia-inteiro" onClick={() => mudar({ diaInteiro: !diaInteiro })}
            className="h-11 grid place-items-center">
            <span className={`w-[52px] h-8 p-[3px] rounded-full motion-safe:transition-colors ${diaInteiro ? 'bg-acento' : 'bg-secundario/40'}`}>
              <span className={`block size-[26px] rounded-full bg-cartao motion-safe:transition-transform ${diaInteiro ? 'translate-x-5' : ''}`} />
            </span>
          </button>
        </Fileira>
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
            {viraODia(rascunho) && `Termina no dia seguinte, ${diaCurto(somar(de, 1))}.`}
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

type Props = Readonly<{
  /** O dia e a hora em que o item começa, até a pessoa mudar. */
  dia: string; inicio: string
  hoje: string
  aoCriar: (item: Item) => void
  aoFechar: () => void
}>

export function Criar({ dia, inicio, hoje, aoCriar, aoFechar }: Props) {
  const [rascunho, setRascunho] = useState(() => comecar(dia, inicio))
  const [enviando, setEnviando] = useState(false)
  const [falha, setFalha] = useState<string | null>(null)
  const titulo = useRef<HTMLInputElement>(null)
  // O id de cada conteúdo já enviado: mandado de novo, o mesmo item vale uma vez, e outro conteúdo é outro item.
  const ids = useRef(new Map<string, string>())
  const mudar = (parte: Partial<Rascunho>) => {
    if (enviando) return   // o que se mudasse agora não iria no pedido, e a folha fecha quando ele volta
    setRascunho(r => ({ ...r, ...parte }))
    setFalha(null)
  }
  const enviar = (evento: FormEvent) => {
    evento.preventDefault()
    if (!rascunho.titulo.trim() || enviando) return
    setEnviando(true)
    setFalha(null)
    const item = itemDe(rascunho)
    const conteudo = JSON.stringify(item)
    const id = ids.current.get(conteudo) ?? novoId()
    ids.current.set(conteudo, id)
    criar({ ...item, id }).then(aoCriar, (e: unknown) => { setFalha(mensagem(e)); setEnviando(false) })
  }
  return (
    <Folha rotulo="Criar" aoFechar={aoFechar} presa={enviando} foco={titulo}>
      <form onSubmit={enviar} className="flex flex-col gap-3">
        <input ref={titulo} type="text" aria-label="Título" placeholder="O que é?" value={rascunho.titulo} maxLength={LIMITE}
          autoComplete="off" enterKeyHint="done" onChange={e => mudar({ titulo: e.target.value })}
          className="w-full min-w-0 px-0.5 py-1.5 border-b-2 border-marca bg-transparent text-[22px] font-bold outline-none placeholder:text-secundario" />
        <fieldset aria-label="Tipo" className="m-0 p-[3px] min-w-0 flex rounded-full bg-faixa">
          {TIPOS.map(({ tipo, rotulo }) => (
            <button key={tipo} type="button" aria-pressed={rascunho.tipo === tipo} onClick={() => mudar({ tipo })}
              className={`flex-auto h-11 rounded-full text-center font-semibold motion-safe:transition-colors ${rascunho.tipo === tipo ? 'bg-marca text-texto' : 'text-secundario'}`}>
              {rotulo}
            </button>
          ))}
        </fieldset>
        <fieldset aria-label="Quando" className="m-0 p-0 min-w-0 flex flex-wrap gap-[7px]">
          {ATALHOS.map(({ rotulo, dias }) => {
            const deste = somar(hoje, dias)
            return (
              <button key={rotulo} type="button" aria-pressed={rascunho.de === deste}
                onClick={() => mudar({ de: deste, ate: somar(deste, entre(rascunho.de, rascunho.ate)) })}
                className={`h-11 px-[15px] rounded-full font-semibold ${rascunho.de === deste ? 'bg-marca shadow-[inset_0_0_0_2px_var(--color-texto)]' : 'bg-cartao'}`}>
                {rotulo}
              </button>
            )
          })}
        </fieldset>
        <Quando rascunho={rascunho} mudar={mudar} />
        {falha && <p role="alert" className="m-0 rounded-[16px] bg-alerta-fundo px-4 py-3 text-alerta break-words">Não foi possível criar: {falha}</p>}
        <button type="submit" disabled={enviando || !rascunho.titulo.trim()}
          className="sticky bottom-0 h-[50px] rounded-full bg-marca font-bold text-center disabled:text-texto/50">
          {enviando ? 'Criando…' : 'Criar'}
        </button>
      </form>
    </Folha>
  )
}
