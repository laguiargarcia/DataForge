import { nomeDoDia, semana } from './dias'
import { DiaComMarcas, type DiasProps } from './Marcas'

/** Os sete dias da semana do dia escolhido (df-8j22x.22), no cabeçalho: ficam à vista com a lista rolada. */
export const Semana = (props: DiasProps) => (
  <fieldset aria-label="Dias da semana" className="max-w-[444px] min-w-0 mx-auto mt-2 mb-0 grid grid-cols-7 gap-[3px] rounded-[20px] bg-cartao px-[5px] py-1.5">
    {semana(props.dia).map(deste => <DiaComMarcas key={deste} {...props} deste={deste} nome={nomeDoDia(deste)} />)}
  </fieldset>
)
