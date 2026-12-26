import { test, expect, type Page } from '@playwright/test'
import { login } from '../playwright.config'
import { abrirNoMes, irParaParte, mes, semColeta } from './financas'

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

/** O que a parte aberta mostra, depois de chegar tudo o que ela lê: a linha de quando é o dado (src/financas/Avisos.tsx),
 * que não mostra nada enquanto lê, e a parte. */
async function lido(page: Page) {
  await expect(conteudo(page).getByText(/Atualizado em|Ainda sem registro/)).toBeVisible()
  await expect(conteudo(page).getByText('Carregando…')).toHaveCount(0)
  return conteudo(page).innerText()
}

const engrenagem = (page: Page) => page.getByRole('button', { name: 'Ajustes', exact: true }).first()
const itemDosAjustes = (page: Page, nome: string) => page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: nome, exact: true })

/** Os meses que a grade do Resumo deixa escolher: os que o servidor disse que existem. */
async function mesesDaGrade(page: Page) {
  if (await mes(page).getAttribute('aria-expanded') !== 'true') await mes(page).click()
  return page.getByRole('group', { name: 'Meses' }).locator('button:enabled').evaluateAll(botoes => botoes.map(b => (b as HTMLButtonElement).value))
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

test('sem rede, os meses do Resumo e as bolinhas dos Ajustes são os que o aparelho leu por último', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  await semColeta(page)
  // Uma conexão parada e um intervalo que não fecha, inventados: no finance_demo nenhuma das duas bolinhas acende.
  const eu = (await (await context.request.get('api/eu')).json()).id as string
  await page.route('**/api/financas/bancos', r => r.fulfill({ json: {
    bancos: [{ numero: 1, pessoa_id: eu, banco: 'Banco Fictício', estado: 'sem_atualizar', parado_aceito: false, atualizado_em: '2026-06-01T12:00:00+00:00', contas: [] }],
    atencao: true,
  } }))
  await page.route('**/api/financas/conferencia', r => r.fulfill({ json: {
    intervalos: [{
      account_uuid: 'conta-e2e', de: '2026-06-06T12:00:00.000000+00:00', ate: '2026-06-08T15:30:00.123456+00:00', coletado_em: '2026-06-08', saldo_de: 100,
      saldo_ate: 80, variacao_saldo: -20, soma_lancamentos: -140, n_lancamentos: 2, diferenca: 120, diferenca_acumulada: 120, estado: 'nao_fecha', explicacao: null,
    }],
    suspeitos: [], explicacoes: [],
  } }))
  await abrirNoMes(page, 'Resumo', './?tela=financas')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  await expect.poll(async () => (await mesesDaGrade(page)).length).toBeGreaterThan(1)
  const meses = await mesesDaGrade(page)
  await mes(page).click()
  await engrenagem(page).click()
  await expect(itemDosAjustes(page, 'Bancos')).toHaveAccessibleDescription('Um banco parou de atualizar.')
  await expect(itemDosAjustes(page, 'Conferência')).toHaveAccessibleDescription('A diferença acumulada não fecha.')

  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await context.setOffline(true)
  await page.reload()
  await expect(page.locator('header').filter({ visible: true }).getByText('Sem rede', { exact: true })).toBeVisible()
  await expect.poll(() => mesesDaGrade(page)).toEqual(meses)
  await mes(page).click()
  await expect(engrenagem(page)).toHaveAccessibleDescription('Há o que conferir nos Ajustes.')
  await engrenagem(page).click()
  await expect(itemDosAjustes(page, 'Bancos')).toHaveAccessibleDescription('Um banco parou de atualizar.')
  await expect(itemDosAjustes(page, 'Conferência')).toHaveAccessibleDescription('A diferença acumulada não fecha.')
})
