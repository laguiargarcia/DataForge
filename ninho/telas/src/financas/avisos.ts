import type { Aviso } from './api'
import { diaMes } from './formato'

// Os textos do aviso do pipeline no topo das telas de finanças (df-8x0m.23.68). O arquivo de avisos traz a
// checagem, a regra, a contagem e o dia da rodada, nunca um valor do dado; a tela só os põe em frase.

const DATA = /^\d{4}-\d{2}-\d{2}/

const dia = (data?: string) => (data && DATA.test(data) ? diaMes(data) : null)

/** ", rodada de 15/01" quando o aviso traz o dia; nada quando não traz ou o texto não é uma data. */
const daRodada = (data?: string) => (dia(data) ? `, rodada de ${dia(data)}` : '')

/** "A rodada de 16/01 falhou: fetch, transform"; sem o dia ou sem as tasks, a frase fica sem eles. */
function textoFalha(aviso: Aviso): string {
  const rodada = dia(aviso.date) ? `A rodada de ${dia(aviso.date)} falhou` : 'A rodada falhou'
  return aviso.tasks ? `${rodada}: ${aviso.tasks}` : rodada
}

/** A frase de um aviso. O de dado diz a checagem e a regra; o da rodada que falhou, as tasks; o de outro
 * tipo, a chave como veio. */
export function textoAviso(aviso: Aviso): string {
  if (aviso.kind === 'run') return textoFalha(aviso)
  if (aviso.kind !== 'data') return `${aviso.key}${daRodada(aviso.date)}`
  const onde = aviso.check && aviso.rule ? `${aviso.check}: ${aviso.rule}` : aviso.key
  const quantos = aviso.count === undefined ? '' : ` (${aviso.count})`
  return `Dado suspeito em ${onde}${quantos}${daRodada(aviso.date)}`
}

/** O título do bloco: quantos avisos há. */
export const tituloAvisos = (n: number) => (n === 1 ? '1 aviso do pipeline' : `${n} avisos do pipeline`)

/** Depois de quantas horas sem rodada boa a tela avisa que o dado está velho: um dia, que é o intervalo da rodada
 * diária, mais 6 h de folga para a rodada que atrasa. Assim o dia em que a rodada não aconteceu já alerta, perto do
 * meio-dia (df-8x0m.23.69; o limite: df-8x0m.23.72, que Lucas deixou com a sessão em 2026-12-02). */
export const HORAS_PARA_VELHO = 30
const HORA_EM_MS = 60 * 60 * 1000
const doisDigitos = (n: number) => String(n).padStart(2, '0')

/** De quando é o dado: a frase e se já passou do limite. `ultima` é o instante em que a última rodada boa
 * terminou (null: nenhuma registrada; um texto que não é um instante vale o mesmo). A idade é o tempo entre esse
 * instante e `agora`, dita em dias inteiros de 24 h; o dia mostrado é o do fuso de quem olha. */
export function idadeDoDado(ultima: string | null, agora: Date): { texto: string; velho: boolean } {
  const fim = ultima === null ? Number.NaN : Date.parse(ultima)
  if (Number.isNaN(fim)) return { texto: 'Ainda sem registro de uma rodada boa do pipeline.', velho: false }
  const horas = Math.max(0, (agora.getTime() - fim) / HORA_EM_MS)
  const dias = Math.floor(horas / 24)
  const quando = new Date(fim)
  const dia = `${doisDigitos(quando.getDate())}/${doisDigitos(quando.getMonth() + 1)}`
  if (horas < HORAS_PARA_VELHO) {
    return { texto: `Última rodada boa ${dias === 0 ? 'há menos de um dia' : 'há 1 dia'} (${dia}).`, velho: false }
  }
  const ha = dias < 2 ? 'há mais de um dia' : `há ${dias} dias`
  return { texto: `A última rodada boa foi ${ha} (${dia}): os dados podem estar velhos.`, velho: true }
}
