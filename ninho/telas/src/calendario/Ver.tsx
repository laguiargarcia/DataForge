import type { Pessoa } from '../pessoas'
import type { Etiqueta, ItemDoDia } from './api'
import { Fileira } from './campos'
import { diaLongo, horario } from './dias'
import { TIPOS } from './Formulario'

// O que a folha de um item mostra ao abrir (df-8j22x.46): só para ler, e Editar troca para os campos na mesma folha.

/** Os dias do item e, num compromisso, as horas ou que é de dia inteiro. */
export function quando({ tipo, de, ate, inicio, fim }: ItemDoDia, hoje: string): string[] {
  if (de === null || ate === null) return ['Sem data']
  if (inicio !== null && fim !== null) return [diaLongo(de, hoje), horario({ de, ate, inicio, fim }, de, hoje)]
  const dias = de === ate ? diaLongo(de, hoje) : `${diaLongo(de, hoje)} até ${diaLongo(ate, hoje)}`
  return tipo === 'compromisso' ? [dias, 'Dia inteiro'] : [dias]
}

const Dado = ({ nome, linhas }: Readonly<{ nome: string; linhas: readonly string[] }>) => (
  <Fileira>
    <dt className="font-semibold">{nome}</dt>
    <dd className="m-0 flex-1 min-w-0 text-right [overflow-wrap:anywhere]">
      {linhas.map(linha => <span key={linha} className="block">{linha}</span>)}
    </dd>
  </Fileira>
)

type Props = Readonly<{ item: ItemDoDia; hoje: string; eu: string; pessoas: readonly Pessoa[]; etiquetas: readonly Etiqueta[]; aoEditar: () => void }>

export function Ver({ item, hoje, eu, pessoas, etiquetas, aoEditar }: Props) {
  const { tipo, titulo, feito, dono, escondido } = item
  const outros = pessoas.filter(p => p.id !== eu)
  const nomeDoDono = dono === eu ? 'Meu' : outros.find(p => p.id === dono)?.nome
  const deQuem = dono === null ? 'Nós dois' : nomeDoDono   // sem nome: de quem não está mais na casa
  const etiqueta = etiquetas.find(e => e.id === item.etiqueta_id)
  const rotulo = TIPOS.find(t => t.valor === tipo)?.rotulo ?? tipo
  return (
    <div className="flex flex-col gap-3">
      <h2 className="m-0 font-titulo text-[23px] leading-[1.15] font-bold text-acento [overflow-wrap:anywhere]">{titulo}</h2>
      <dl className="m-0 flex flex-col gap-3">
        <Dado nome="Tipo" linhas={[feito ? `${rotulo} feito` : rotulo]} />
        <Dado nome="Quando" linhas={quando(item, hoje)} />
        {outros.length > 0 && deQuem && (
          <Dado nome="De quem é" linhas={escondido ? [deQuem, `Escondido de ${outros.map(p => p.nome).join(' e ')}`] : [deQuem]} />
        )}
        {etiqueta && <Dado nome="Etiqueta" linhas={[etiqueta.nome]} />}
      </dl>
      <button type="button" onClick={aoEditar} className="h-[50px] shrink-0 rounded-full bg-marca font-bold text-center">Editar</button>
    </div>
  )
}
