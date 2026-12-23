import { gradeDoMes, nomeDoDia, primeiroDoMes } from './dias'
import { DiaComMarcas, type DiasProps } from './Marcas'

/** A grade do mês do dia escolhido (df-8j22x.22), em semanas inteiras: os dias que sobram nas pontas são dos meses vizinhos. */
export function Mes(props: DiasProps) {
  const dias = gradeDoMes(props.dia)
  return (
    <fieldset aria-label="Dias do mês" className="m-0 min-w-0 grid grid-cols-7 rounded-[20px] bg-cartao px-[5px] py-2">
      {dias.slice(0, 7).map(d => (
        <span key={d} aria-hidden="true" className="p-1 text-center text-[13px] leading-[18px] font-semibold text-secundario">{nomeDoDia(d)[0].toUpperCase()}</span>
      ))}
      {dias.map(deste => <DiaComMarcas key={deste} {...props} deste={deste} fora={primeiroDoMes(deste) !== primeiroDoMes(props.dia)} />)}
    </fieldset>
  )
}
