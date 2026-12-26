import { test, expect, type Page } from '@playwright/test'
import { login } from '../playwright.config'
import { abrirNoMes, irParaParte, semColeta } from './financas'

// Finanças sem rede (df-4x4ht.15): o teste de navegador do contrato (docs/architecture-v2/mobile-client.md, "Check").
// Roda no projeto que deixa o service worker ligado (playwright.config.ts), e a rede é cortada de verdade, só a da
// página. Sem rede o Chromium escreve cada pedido que falha no console, então aqui só um erro da página reprova o teste.
let erros: string[] = []

test.beforeEach(({ page }) => {
  erros = []
  page.on('pageerror', e => erros.push(e.message))
})

test.afterEach(() => {
  expect(erros).toEqual([])
})

const PARTES = ['Resumo', 'Transações', 'Investimentos', 'Categorias', 'Conferência', 'Extratos', 'Bancos', 'O que mudou']
const conteudo = (page: Page) => page.locator('main').first()

/** O que a parte aberta mostra, depois de chegar tudo o que ela lê. */
async function lido(page: Page) {
  await expect(conteudo(page).getByText('Carregando…')).toHaveCount(0)
  return conteudo(page).innerText()
}

test('sem rede, cada parte de Finanças já aberta neste aparelho mostra o que leu por último; um mês do Resumo nunca aberto não tem cópia', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  // Sem a rodada da coleta que a tela pede ao abrir: no fim dela as partes releriam no meio do teste.
  await semColeta(page)
  await abrirNoMes(page, 'Resumo', './?tela=financas')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  const comRede: Record<string, string> = {}
  for (const parte of PARTES) {
    if (parte !== 'Resumo') await irParaParte(page, parte)
    comRede[parte] = await lido(page)
    expect(comRede[parte]).not.toContain('Não foi possível')
  }

  await page.unroute('**/api/financas/coleta')
  await context.setOffline(true)
  await page.reload()
  await expect(page.locator('header').filter({ visible: true }).getByText('Sem rede', { exact: true })).toBeVisible()
  for (const parte of PARTES) {
    if (parte !== 'Resumo') await irParaParte(page, parte)
    await expect.poll(() => conteudo(page).innerText(), { message: parte }).toBe(comRede[parte])
  }

  await irParaParte(page, 'Resumo')
  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await expect(page.getByText(/^Não foi possível carregar o resumo/)).toBeVisible()
})
