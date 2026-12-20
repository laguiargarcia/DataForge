import type { Page } from '@playwright/test'

// Finanças abre sempre no Resumo do mês de hoje (df-ys7ut): o endereço não leva a um mês nem a uma parte. Os
// testes que leem os dados do mês põem o relógio da página num dia de junho de 2026, mês que tem transações no
// finance_demo (gerador sintético determinístico), e chegam às outras partes pela tela.
export const MES = '2026-06'
const DIA_DO_MES = new Date(2026, 5, 15, 12)

/** O botão do mês no cabeçalho, que abre a grade de meses; o `value` dele é o mês (AAAA-MM) ou o período (AAAA-MM/AAAA-MM). */
export const mes = (page: Page) => page.locator('nav[aria-label="Mês"] button[aria-expanded]')

// As partes de pouco uso (Categorias, Conferência, Extratos, O que mudou) ficam nos Ajustes (df-kzeez); as outras,
// na linha das partes.
export async function irParaParte(page: Page, nome: string) {
  if (['Resumo', 'Investimentos', 'Transações'].includes(nome)) {
    // De uma parte dos Ajustes, a linha das partes volta pelos Ajustes.
    const voltar = page.getByRole('button', { name: 'Voltar para os ajustes' })
    if (await voltar.count()) {
      await voltar.click()
      await page.getByRole('button', { name: 'Voltar', exact: true }).click()
    }
    return page.getByRole('navigation', { name: 'Partes de Finanças' }).getByRole('button', { name: nome }).click()
  }
  // Numa parte dos Ajustes não há engrenagem (df-fjyxz): o "‹ Ajustes" leva a eles.
  const voltar = page.getByRole('button', { name: 'Voltar para os ajustes' })
  await (await voltar.count() ? voltar : page.getByRole('button', { name: 'Ajustes', exact: true })).click()
  await page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: nome, exact: true }).click()
}

/** Abre o endereço e vai à parte pedida; o Resumo é onde Finanças abre. */
export async function abrirParte(page: Page, parte: string, endereco = '') {
  await page.goto(endereco)
  if (parte !== 'Resumo') await irParaParte(page, parte)
}

/** Como abrirParte, com o relógio da página em junho de 2026 (MES), que vale também depois de recarregar. */
export async function abrirNoMes(page: Page, parte = 'Resumo', endereco = '') {
  await page.clock.install({ time: DIA_DO_MES })
  await abrirParte(page, parte, endereco)
}

/** O servidor responde ao pedido da coleta que a tela faz ao abrir (df-7p0bm.4) sem rodada a seguir: para o teste que
 * conta os pedidos de andamento, que a rodada de uma coleta também usa, ou que espera um só status na tela. */
export const semColeta = (page: Page) =>
  page.route('**/api/financas/coleta', r => r.fulfill({ status: 202, json: { run_id: null, motivo: 'recente' } }))

/** Recarrega e volta à parte: a página recarregada abre Finanças no Resumo. */
export async function recarregar(page: Page, parte: string) {
  await page.reload()
  if (parte !== 'Resumo') await irParaParte(page, parte)
}
