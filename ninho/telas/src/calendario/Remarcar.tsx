import { useState } from 'react'
import { mensagem } from '../dados'
import { mudar, type Item, type ItemDoDia } from './api'
import { Campo, Fileira } from './campos'
import { curto, diaCurto, proximaSegunda, somar } from './dias'
import { Folha } from './Folha'
import { useMandados } from './mandados'

// Remarcar um afazer atrasado (df-8j22x.20): para hoje, amanhã, a próxima segunda, outro dia ou nenhum: sem data, ele
// fica na tela dos sem data (df-8j22x.23).

/** Os dias a um toque; num domingo, a segunda já é amanhã. */
function atalhos(hoje: string) {
  const amanha = somar(hoje, 1)
  const segunda = proximaSegunda(hoje)
  const dias = [{ rotulo: 'Hoje', dia: hoje }, { rotulo: 'Amanhã', dia: amanha }]
  return segunda === amanha ? dias : [...dias, { rotulo: `Segunda, ${diaCurto(segunda).split(' ')[1]}`, dia: segunda }]
}

/** Um dia, ou null: sem data. */
type Destino = Item['de']

type Props = Readonly<{
  item: ItemDoDia
  hoje: string
  /** O dia em que o item ficou (null: sem data) e todas as mudanças que esta folha mandou, também as que ficaram sem resposta. */
  aoRemarcar: (dia: string | null, ops: readonly string[]) => void
  aoFechar: () => void
}>

export function Remarcar({ item, hoje, aoRemarcar, aoFechar }: Props) {
  const [outro, setOutro] = useState('')
  const [indo, setIndo] = useState<Destino | undefined>()   // o que se mandou, à espera da resposta
  const [falha, setFalha] = useState<string | null>(null)
  const mandados = useMandados()
  const espera = indo !== undefined
  const mandar = (dia: Destino) => {
    if (espera) return
    setIndo(dia)
    setFalha(null)
    const { op, ops } = mandados(dia ?? 'sem data')
    mudar(item.id, { de: dia }, op).then(({ de }) => aoRemarcar(de, ops), (e: unknown) => { setFalha(mensagem(e)); setIndo(undefined) })
  }
  const botao = (rotulo: string, dia: Destino, classe: string) => (
    <button key={rotulo} type="button" disabled={espera} onClick={() => mandar(dia)}
      className={`w-full h-[50px] shrink-0 rounded-full font-bold text-center disabled:text-texto/50 ${classe}`}>
      {indo === dia ? 'Remarcando…' : rotulo}
    </button>
  )
  const valeOutro = outro >= hoje   // num celular o campo deixa escolher um dia que já passou
  return (
    <Folha rotulo="Remarcar" aoFechar={aoFechar} presa={espera}>
      <div className="flex flex-col gap-3">
        <h2 className="m-0 font-titulo text-[23px] leading-[1.15] font-bold text-acento [overflow-wrap:anywhere]">{item.titulo}</h2>
        {atalhos(hoje).map(({ rotulo, dia }) => botao(rotulo, dia, 'bg-cartao'))}
        {botao('Sem data', null, 'bg-cartao')}
        <Fileira>
          <span className="flex-1 font-semibold">Outro dia</span>
          <Campo rotulo="Outro dia" tipo="date" valor={outro} min={hoje} mudar={dia => { if (!espera) setOutro(dia) }} />
        </Fileira>
        {outro && valeOutro && botao(`Remarcar para ${curto(outro, hoje)}`, outro, 'bg-marca')}
        {falha && <p role="alert" className="m-0 rounded-[16px] bg-alerta-fundo px-4 py-3 text-alerta break-words">Não foi possível remarcar: {falha}</p>}
      </div>
    </Folha>
  )
}
