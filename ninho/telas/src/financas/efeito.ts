import type { Efeito } from './api'

// O texto do efeito de uma regra salva, como o app do PC o mostra (workspaces/GetFinance/apps/financas
// /src/edicao.ts::textoEfeito): quantas transações casam, em quantas ela vale e o aviso de direção.

const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`

/** Vale = onde a regra é a mais longa e o portão de direção a deixa passar. */
export function textoEfeito(efeito: Efeito, subcategoria: string): { resumo: string; aviso: string | null } {
  const resumo = efeito.casa === 0
    ? 'Nenhuma transação tem esse padrão por enquanto.'
    : `Casa ${plural(efeito.casa, 'transação', 'transações')}; vale em ${efeito.vence - efeito.barradas}.`
  if (efeito.barradas === 0) return { resumo, aviso: null }
  return {
    resumo,
    aviso: `${plural(efeito.barradas, 'delas é', 'delas são')} do lado oposto ao Tipo de «${subcategoria}» (entrada com Tipo de saída, ou o contrário): ` +
      'a regra não vale nelas, e elas continuam na categoria de antes.',
  }
}
