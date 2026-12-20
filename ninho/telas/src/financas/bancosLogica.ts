import type { Banco, ContaDaCasa, EstadoDoBanco } from './api'

// O que a parte Bancos diz de cada conexão (df-qrc49.9): o estado em palavras e o que pede atenção.

const DIA = 86_400_000

/** Os estados em que o banco não traz dado novo: é neles que o "Sei que está parado" faz sentido. */
const SEM_DADO_NOVO: ReadonlySet<EstadoDoBanco> = new Set(['parado', 'sem_atualizar'])
/** Os que pedem a pessoa: os mesmos do `atencao` do servidor (ninho/financas/bancos.py::_PEDE_ATENCAO). */
const PEDE_ATENCAO: ReadonlySet<EstadoDoBanco> = new Set(['sem_atualizar', 'reconectar'])

/** As contas publicadas que nenhuma conexão de hoje trouxe (um extrato enviado, um banco já desconectado). */
export function semBanco(contas: readonly ContaDaCasa[], bancos: readonly Banco[]): ContaDaCasa[] {
  const dosBancos = new Set(bancos.flatMap(b => b.contas.map(c => c.account_uuid)))
  return contas.filter(c => !dosBancos.has(c.account_uuid))
}

export const pedeAtencao = (b: Banco) => PEDE_ATENCAO.has(b.estado)

/** O interruptor aparece quando o banco parou, ou quando a marca já existe e pode ser tirada. */
export const ofereceParado = (b: Banco) => SEM_DADO_NOVO.has(b.estado) || b.parado_aceito

/** O estado em palavras; `agora` conta os dias desde a última atualização. */
export function rotuloDoEstado(b: Banco, agora: Date): string {
  if (b.estado === 'atualizado') return 'Atualizado'
  if (b.estado === 'reconectar') return 'Precisa reconectar'
  if (b.estado === 'esperando') return 'Esperando a primeira coleta'
  if (b.atualizado_em === null) return 'Parado'
  const dias = Math.floor((agora.getTime() - new Date(b.atualizado_em).getTime()) / DIA)
  return `Parado há ${dias} ${dias === 1 ? 'dia' : 'dias'}`
}
