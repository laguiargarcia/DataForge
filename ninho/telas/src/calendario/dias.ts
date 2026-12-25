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

/** "sáb". */
export const nomeDoDia = (dia: string) => SEMANA[data(dia).getUTCDay()]

/** O dia do mês: 26. */
export const numero = (dia: string) => data(dia).getUTCDate()

/** "sáb 26". */
export const diaCurto = (dia: string) => `${nomeDoDia(dia)} ${numero(dia)}`

/** O ano do dia depois de `junta` (" de 2027"), só quando não é o de hoje. */
const doAno = (dia: string, hoje: string, junta = ' de ') => (dia.slice(0, 4) === hoje.slice(0, 4) ? '' : junta + dia.slice(0, 4))

/** "seg, 21 de dezembro" ou, noutro ano, "sáb, 2 de janeiro de 2027". */
export const diaLongo = (dia: string, hoje: string) => `${diaCurto(dia).replace(' ', ', ')} de ${mes(dia)}${doAno(dia, hoje)}`

/** A primeira segunda-feira depois do dia. */
export const proximaSegunda = (dia: string) => somar(dia, (8 - data(dia).getUTCDay()) % 7 || 7)

const PERTO = new Map([[-1, 'ontem'], [0, 'hoje'], [1, 'amanhã']])

/** Um dia dito a partir de hoje: "amanhã", "sáb 26", noutro mês "sáb 28 de nov" ou, noutro ano, "sáb 2 de jan de 2027". */
export function curto(dia: string, hoje: string) {
  const perto = PERTO.get(entre(hoje, dia))
  if (perto) return perto
  return dia.slice(0, 7) === hoje.slice(0, 7) ? diaCurto(dia) : `${diaCurto(dia)} de ${mes(dia).slice(0, 3)}${doAno(dia, hoje)}`
}

/** O título da tela de um dia: "Hoje", "Amanhã", "Ontem", "Sáb 26" ou, noutro ano, "Sáb 2, 2027". O mês está na linha de baixo. */
export function tituloDoDia(dia: string, hoje: string) {
  const nome = PERTO.get(entre(hoje, dia)) ?? diaCurto(dia) + doAno(dia, hoje, ', ')
  return nome[0].toUpperCase() + nome.slice(1)
}

/** Os `quantos` dias a partir de `de`. */
const seguidos = (de: string, quantos: number) => Array.from({ length: quantos }, (_, n) => somar(de, n))

/** Os sete dias a partir de hoje. */
export const proximosSete = (hoje: string) => seguidos(hoje, 7)

const domingo = (dia: string) => somar(dia, -data(dia).getUTCDay())

/** Os sete dias da semana do dia, de domingo a sábado. */
export const semana = (dia: string) => seguidos(domingo(dia), 7)

export const primeiroDoMes = (dia: string) => `${dia.slice(0, 7)}-01`

/** O primeiro dia do mês que vem `n` meses depois do mês do dia (ou antes, com n negativo). */
export function mesAoLado(dia: string, n: number) {
  const outro = data(primeiroDoMes(dia))
  outro.setUTCMonth(outro.getUTCMonth() + n)
  return outro.toISOString().slice(0, 10)
}

/** Os dias do mês do dia em semanas inteiras, com os dos meses vizinhos que as completam: de 28 a 42. */
export function gradeDoMes(dia: string) {
  const de = domingo(primeiroDoMes(dia))
  const ultimo = somar(mesAoLado(dia, 1), -1)
  return seguidos(de, entre(de, domingo(ultimo)) + 7)
}

/** "20 a 26 de dezembro"; de um mês a outro, "27 de dezembro a 2 de janeiro de 2027". */
export function tituloDaSemana(dia: string, hoje: string) {
  const dias = semana(dia)
  const [de, ate] = [dias[0], dias[6]]
  const anoDe = de.slice(0, 4) === ate.slice(0, 4) ? '' : doAno(de, hoje)
  const mesDe = mes(de) === mes(ate) ? '' : ` de ${mes(de)}${anoDe}`
  return `${numero(de)}${mesDe} a ${numero(ate)} de ${mes(ate)}${doAno(ate, hoje)}`
}

/** "Dezembro". */
export const tituloDoMes = (dia: string) => mes(dia)[0].toUpperCase() + mes(dia).slice(1)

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
