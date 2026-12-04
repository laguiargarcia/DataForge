// Os textos de uma linha da parte Investimentos: o nome que vale, a linha de baixo e se o apelido
// gravado ainda espera o Aplicar.
import { type Holding } from './api'

/** O maior apelido que o servidor aceita (APELIDO_MAXIMO em ninho/financas/pipeline/scripts/report/edicao.py). */
export const APELIDO_MAXIMO = 80

/** O nome da linha: o apelido da pessoa, senão o nome publicado, senão um texto fixo. */
export const titulo = (h: Holding) => h.apelido ?? h.nome ?? 'Sem nome'

/** "2027-01-15" vira "15/01/2027". */
export const dia = (data: string) => `${data.slice(8, 10)}/${data.slice(5, 7)}/${data.slice(0, 4)}`

/** A linha de baixo: a instituição, o tipo e o vencimento que o holding tiver, e se ele fica fora do Investido. */
export const detalhe = (h: Holding) => [
  h.instituicao,
  h.subtipo,
  h.vencimento && `vence ${dia(h.vencimento)}`,
  !h.conta_no_investido && 'fora do Investido',
].filter(Boolean).join(' · ')

/** O apelido gravado ainda não é o nome publicado: vale depois do Aplicar. */
export const esperaAplicar = (h: Holding) => h.apelido !== null && h.apelido !== h.nome

/** O apelido como o servidor o grava (sem as pontas), ou null quando ele o recusaria. */
export function apelidoValido(texto: string): string | null {
  const limpo = texto.trim()
  return limpo !== '' && limpo.length <= APELIDO_MAXIMO ? limpo : null
}
