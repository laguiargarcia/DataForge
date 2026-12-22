import type { ReactNode } from 'react'

// As fileiras e os campos de dia e de hora das folhas (Criar, Remarcar).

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
