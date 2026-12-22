// As contas de dia e de hora do calendário, sem fuso: um dia é "AAAA-MM-DD" e uma hora é "HH:MM", os da casa
// (docs/architecture-v2/calendar.md, "Time"). A data passa pelo UTC só para somar dias: nenhuma vira a hora do aparelho.

const SEMANA = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb']
const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro']
const MS_DO_DIA = 86_400_000

const data = (dia: string) => new Date(`${dia}T00:00:00Z`)
const mes = (dia: string) => MESES[data(dia).getUTCMonth()]
const dois = (n: number) => String(n).padStart(2, '0')

/** O dia `n` dias depois (ou antes, com n negativo). */
export const somar = (dia: string, n: number) => new Date(data(dia).getTime() + n * MS_DO_DIA).toISOString().slice(0, 10)

/** Quantos dias vão de um dia a outro. */
export const entre = (de: string, ate: string) => (data(ate).getTime() - data(de).getTime()) / MS_DO_DIA

/** "sáb 26". */
export const diaCurto = (dia: string) => `${SEMANA[data(dia).getUTCDay()]} ${data(dia).getUTCDate()}`

/** "seg, 21 de dezembro". */
export const diaLongo = (dia: string) => `${diaCurto(dia).replace(' ', ', ')} de ${mes(dia)}`

const PERTO = new Map([[-1, 'ontem'], [0, 'hoje'], [1, 'amanhã']])

/** Um dia dito a partir de hoje: "amanhã", "sáb 26" ou, noutro mês, "sáb 2 de jan". */
export const curto = (dia: string, hoje: string) =>
  PERTO.get(entre(hoje, dia)) ?? (mes(dia) === mes(hoje) ? diaCurto(dia) : `${diaCurto(dia)} de ${mes(dia).slice(0, 3)}`)

/** O título da tela de um dia: "Hoje", "Amanhã", "Ontem" ou "Sáb 26". */
export function tituloDoDia(dia: string, hoje: string) {
  const nome = PERTO.get(entre(hoje, dia)) ?? diaCurto(dia)
  return nome[0].toUpperCase() + nome.slice(1)
}

/** "09:30" em minutos desde o começo do dia. */
export const minutos = (hora: string) => Number(hora.slice(0, 2)) * 60 + Number(hora.slice(3))

/** Minutos desde o começo do dia em "09:30"; o fim do dia é "00:00". */
export const hora = (minuto: number) => `${dois(Math.floor(minuto / 60) % 24)}:${dois(minuto % 60)}`

/** Um compromisso com horas: começa em `de` às `inicio` e termina em `ate` às `fim`. */
export type Horario = { de: string; ate: string; inicio: string; fim: string }

/** As horas de um compromisso vistas de `dia`: "09:30 – 10:30", com o dia na ponta que cai noutro ("20:00 – amanhã 00:30").
 * Terminar às 00:00 é terminar no fim do dia anterior. */
export function horario({ de, ate, inicio, fim }: Horario, dia: string, hoje: string) {
  const ponta = (outro: string, h: string) => (outro === dia ? h : `${curto(outro, hoje)} ${h}`)
  return `${ponta(de, inicio)} – ${ponta(fim === '00:00' && ate === somar(dia, 1) ? dia : ate, fim)}`
}

/** O dia e o minuto do relógio do aparelho. Só para pedir os primeiros dias e pôr a linha de agora: que dia é hoje quem diz
 * é o servidor. */
export const doAparelho = (agora: Date) => ({
  dia: `${agora.getFullYear()}-${dois(agora.getMonth() + 1)}-${dois(agora.getDate())}`,
  minuto: agora.getHours() * 60 + agora.getMinutes(),
})
