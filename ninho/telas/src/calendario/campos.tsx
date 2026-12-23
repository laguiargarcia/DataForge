import type { ReactNode } from 'react'

// As partes das folhas (Criar, Editar, Remarcar): fileiras, campos de dia e de hora, a chave de ligar e a escolha entre poucos,
// que é também a do filtro (Filtro.tsx).

// Sem o ícone do relógio, que num celular não abre nada a mais que o próprio campo e, numa tela estreita, comia o fim da hora.
const classeCampo = 'h-10 px-2 rounded-[11px] bg-faixa text-texto [&[type=time]::-webkit-calendar-picker-indicator]:hidden'

export const Fileira = ({ children }: Readonly<{ children: ReactNode }>) => (
  <div className="flex flex-wrap items-center gap-2.5 rounded-[16px] bg-cartao px-3.5 py-[5px] min-h-[50px]">{children}</div>
)

type CampoProps = Readonly<{ rotulo: string; tipo: 'date' | 'time'; valor: string; min?: string; mudar: (valor: string) => void }>

/** Um campo de dia ou de hora. Apagá-lo não vale: sem dia ou sem hora não há o que criar. Vazio, diz "Escolher": o Safari não
 * escreve nada nele, e os outros escrevem o formato na língua do navegador. */
export const Campo = ({ rotulo, tipo, valor, min, mudar }: CampoProps) => (
  <span className="relative inline-flex">
    <input type={tipo} aria-label={rotulo} value={valor} min={min} required
      className={`peer ${classeCampo} ${valor ? '' : 'min-w-36 not-focus:text-transparent'}`}
      onChange={e => { if (e.target.value) mudar(e.target.value) }} />
    {!valor && <span aria-hidden="true" className="absolute inset-y-0 left-2.5 grid items-center text-secundario pointer-events-none peer-focus:hidden">Escolher</span>}
  </span>
)

type ChaveProps = Readonly<{ id: string; rotulo: string; ligada: boolean; mudar: (ligada: boolean) => void }>

/** Uma fileira que liga e desliga. */
export const Chave = ({ id, rotulo, ligada, mudar }: ChaveProps) => (
  <Fileira>
    <span id={id} className="flex-1 min-w-0 font-semibold [overflow-wrap:anywhere]">{rotulo}</span>
    <button type="button" role="switch" aria-checked={ligada} aria-labelledby={id} onClick={() => mudar(!ligada)}
      className="h-11 grid place-items-center">
      <span className={`w-[52px] h-8 p-[3px] rounded-full motion-safe:transition-colors ${ligada ? 'bg-acento' : 'bg-secundario/40'}`}>
        <span className={`block size-[26px] rounded-full bg-cartao motion-safe:transition-transform ${ligada ? 'translate-x-5' : ''}`} />
      </span>
    </button>
  </Fileira>
)

type EscolhaProps<T> = Readonly<{ rotulo: string; opcoes: readonly { valor: T; rotulo: string }[]; atual: T; escolher: (valor: T) => void }>

/** Uma escolha entre poucos, lado a lado; um nome comprido é cortado. */
export const Escolha = <T extends string | null>({ rotulo, opcoes, atual, escolher }: EscolhaProps<T>) => (
  <fieldset aria-label={rotulo} className="m-0 p-[3px] min-w-0 flex rounded-full bg-faixa">
    {opcoes.map(o => (
      <button key={o.valor} type="button" aria-pressed={o.valor === atual} onClick={() => escolher(o.valor)}
        className={`flex-auto min-w-0 px-1.5 h-11 rounded-full text-center font-semibold truncate motion-safe:transition-colors ${o.valor === atual ? 'bg-marca text-texto' : 'text-secundario'}`}>
        {o.rotulo}
      </button>
    ))}
  </fieldset>
)
