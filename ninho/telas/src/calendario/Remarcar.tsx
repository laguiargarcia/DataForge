import { useRef, useState } from 'react'
import { mensagem } from '../dados'
import { novoId, remarcar, type ItemDoDia } from './api'
import { Campo, Fileira } from './campos'
import { curto, diaCurto, proximaSegunda, somar } from './dias'
import { Folha } from './Folha'

// Remarcar um afazer atrasado (df-8j22x.20): para hoje, amanhã, a próxima segunda ou outro dia. "Sem data" entra com a tela que
// mostra os sem data (df-8j22x.23): antes dela o afazer sumiria.

/** Os dias a um toque; num domingo, a segunda já é amanhã. */
function atalhos(hoje: string) {
  const amanha = somar(hoje, 1)
  const segunda = proximaSegunda(hoje)
  const dias = [{ rotulo: 'Hoje', dia: hoje }, { rotulo: 'Amanhã', dia: amanha }]
  return segunda === amanha ? dias : [...dias, { rotulo: `Segunda, ${diaCurto(segunda).split(' ')[1]}`, dia: segunda }]
}

type Props = Readonly<{
  item: ItemDoDia
  hoje: string
  /** O dia em que o item ficou e todas as mudanças que esta folha mandou, também as que ficaram sem resposta. */
  aoRemarcar: (dia: string, ops: readonly string[]) => void
  aoFechar: () => void
}>

export function Remarcar({ item, hoje, aoRemarcar, aoFechar }: Props) {
  const [outro, setOutro] = useState('')
  const [indo, setIndo] = useState<string | null>(null)   // o dia que se mandou, à espera da resposta
  const [falha, setFalha] = useState<string | null>(null)
  // O que já se mandou. O mesmo dia de novo é a mesma mudança; depois de outro dia, já é outra.
  const mandados = useRef<{ dia: string; op: string }[]>([])
  const mandar = (dia: string) => {
    if (indo !== null) return
    setIndo(dia)
    setFalha(null)
    if (mandados.current.at(-1)?.dia !== dia) mandados.current.push({ dia, op: novoId() })
    const ops = mandados.current.map(m => m.op)
    remarcar(item.id, dia, ops[ops.length - 1]).then(({ de }) => aoRemarcar(de ?? dia, ops), (e: unknown) => { setFalha(mensagem(e)); setIndo(null) })
  }
  const botao = (rotulo: string, dia: string, classe: string) => (
    <button key={rotulo} type="button" disabled={indo !== null} onClick={() => mandar(dia)}
      className={`w-full h-[50px] shrink-0 rounded-full font-bold text-center disabled:text-texto/50 ${classe}`}>
      {indo === dia ? 'Remarcando…' : rotulo}
    </button>
  )
  const valeOutro = outro >= hoje   // num celular o campo deixa escolher um dia que já passou
  return (
    <Folha rotulo="Remarcar" aoFechar={aoFechar} presa={indo !== null}>
      <div className="flex flex-col gap-3">
        <h2 className="m-0 font-titulo text-[23px] leading-[1.15] font-bold text-acento [overflow-wrap:anywhere]">{item.titulo}</h2>
        {atalhos(hoje).map(({ rotulo, dia }) => botao(rotulo, dia, 'bg-cartao'))}
        <Fileira>
          <span className="flex-1 font-semibold">Outro dia</span>
          <Campo rotulo="Outro dia" tipo="date" valor={outro} min={hoje} mudar={dia => { if (indo === null) setOutro(dia) }} />
        </Fileira>
        {outro && valeOutro && botao(`Remarcar para ${curto(outro, hoje)}`, outro, 'bg-marca')}
        {falha && <p role="alert" className="m-0 rounded-[16px] bg-alerta-fundo px-4 py-3 text-alerta break-words">Não foi possível remarcar: {falha}</p>}
      </div>
    </Folha>
  )
}
