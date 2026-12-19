// Textos da tela: dinheiro, datas e meses (AAAA-MM, como a rota de transações pede).

// O sinal vem do valor já arredondado: -0 e -0,004 são "R$ 0,00", não "-R$ 0,00" (df-8x0m.23.71).
// 'exceptZero' tira o sinal do que arredonda para zero; um negativo passa por ele, que não põe "+".
const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const reaisComSinal = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL', signDisplay: 'exceptZero' })
const nomeMes = new Intl.DateTimeFormat('pt-BR', { month: 'long', year: 'numeric', timeZone: 'UTC' })
const diaDaSemana = new Intl.DateTimeFormat('pt-BR', { weekday: 'short', timeZone: 'UTC' })

/** R$ com 2 casas; o número vem em reais (amount_signed) e só é arredondado aqui. */
export const brl = (valor: number) => (valor < 0 ? reaisComSinal : reais).format(valor === 0 ? 0 : valor)

/** Como `brl`, com "—" quando a tabela não tem o valor. */
export const brlOuTraco = (valor: number | null) => (valor === null ? '—' : brl(valor))

/** Como `brlOuTraco`, com "+" na frente do que é positivo: é uma diferença. Zero depois de arredondar, sem sinal. */
export const brlComSinal = (valor: number | null) => (valor === null ? '—' : reaisComSinal.format(valor))

/** "2026-06-30" vira "30/06". */
export const diaMes = (data: string) => `${data.slice(8, 10)}/${data.slice(5, 7)}`

/** "2026-06-30" vira "ter., 30/06": o cabeçalho de um dia da lista; `comAno` ("ter., 30/06/2026") é o de uma lista que junta mais de um ano. */
export function rotuloDia(data: string, comAno = false): string {
  const dia = new Date(data.slice(0, 10) + 'T00:00:00Z')
  const ano = comAno ? '/' + data.slice(0, 4) : ''
  return `${diaDaSemana.format(dia)}, ${diaMes(data)}${ano}`
}

/** O mês de uma data, no fuso de quem olha. */
export const mesDe = (hoje: Date) => `${hoje.getFullYear()}-${String(hoje.getMonth() + 1).padStart(2, '0')}`

/** O mês `n` meses depois (ou antes, com n negativo). */
export function deslocar(mes: string, n: number): string {
  const total = Number(mes.slice(0, 4)) * 12 + Number(mes.slice(5, 7)) - 1 + n
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`
}

/** "2026-06" vira "junho de 2026". */
export const rotuloMes = (mes: string) =>
  nomeMes.format(new Date(Date.UTC(Number(mes.slice(0, 4)), Number(mes.slice(5, 7)) - 1, 1)))

const mesCurto = new Intl.DateTimeFormat('pt-BR', { month: 'short', timeZone: 'UTC' })

/** "2026-06" vira "jun": o mês na grade de meses e num período. */
export const rotuloMesCurto = (mes: string) =>
  mesCurto.format(new Date(Date.UTC(Number(mes.slice(0, 4)), Number(mes.slice(5, 7)) - 1, 1))).replace('.', '')

/** Um mês só é "junho de 2026"; um período é "mar – jun 2026" ou, virando o ano, "nov 2025 – jan 2026". */
export function rotuloPeriodo(de: string, ate: string): string {
  if (de === ate) return rotuloMes(de)
  const inicio = de.slice(0, 4) === ate.slice(0, 4) ? rotuloMesCurto(de) : `${rotuloMesCurto(de)} ${de.slice(0, 4)}`
  return `${inicio} – ${rotuloMesCurto(ate)} ${ate.slice(0, 4)}`
}

const CONTAS: Record<string, string> = { BANK: 'Conta', CREDIT: 'Cartão' }

/** O tipo de conta da tabela (Pluggy) em português; um tipo desconhecido aparece como veio. */
export const tipoConta = (tipo: string) => CONTAS[tipo] ?? tipo

/** "0,32" vira "32%": a parcela da categoria no que saiu, arredondada ao inteiro. */
export const percentual = (fracao: number) => `${Math.round(fracao * 100)}%`

/** A largura da barra de uma categoria (largura vem de 0 a 1): nunca menos que uma fatia visível. */
export const larguraDaBarra = (largura: number) => `${Math.max(largura, 0.03) * 100}%`
