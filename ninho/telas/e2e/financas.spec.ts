import { test, expect, type Page } from '@playwright/test'
import { login } from '../playwright.config'
import { abrirNoMes } from './financas'

// A checagem da coleta ao abrir a tela de Finanças (df-7p0bm.4). O finance_demo não tem banco conectado: estes testes
// respondem pelo servidor ao pedido da coleta e ao andamento da rodada, e o resto da tela lê as rotas de verdade.

let problemas: string[] = []
test.beforeEach(async ({ page }) => {
  problemas = []
  expect((await page.context().request.post('api/entrar', { data: login })).status()).toBe(204)
  page.on('console', m => { if (m.type() === 'error') problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
})
test.afterEach(() => { expect(problemas).toEqual([]) })

/** O servidor responde ao pedido da coleta com `resposta`; devolve os corpos dos pedidos que recebeu. */
async function servirColeta(page: Page, resposta: { run_id: string | null; motivo: string | null }) {
  const pedidos: unknown[] = []
  await page.route('**/api/financas/coleta', r => {
    pedidos.push(r.request().postDataJSON())
    return r.fulfill({ status: 202, json: resposta })
  })
  return pedidos
}

const idade = (page: Page) => page.getByText(/^Atualizado em \d{2}\/\d{2} às \d{2}:\d{2}\.$/)
const totais = (page: Page) => page.getByRole('region', { name: 'Totais do mês' })

test('ao abrir, a tela pede a checagem da coleta, diz que está atualizando ao lado da hora do dado e relê quando a rodada acaba, sem voltar ao esqueleto', async ({ page }) => {
  const pedidos = await servirColeta(page, { run_id: 'r1', motivo: null })
  let acabar!: () => void
  const rodada = new Promise<void>(r => { acabar = r })
  await page.route('**/api/financas/aplicar/r1**', async r => {
    await rodada
    return r.fulfill({ json: { run_id: 'r1', state: 'success', finished_at: '2026-06-15T12:00:00+00:00' } })
  })
  const resumos: string[] = []
  page.on('request', r => { if (new URL(r.url()).pathname.endsWith('/api/financas/resumo')) resumos.push(r.url()) })

  await abrirNoMes(page)
  const atualizando = page.getByRole('status').filter({ hasText: /^Atualizando…$/ })
  await expect(atualizando).toBeVisible()
  await expect(idade(page)).toBeVisible()
  await expect(totais(page)).toBeVisible()
  expect(pedidos).toEqual([{ origem: 'tela' }])
  // Uma linha pequena no fim do conteúdo, na mesma linha da hora do dado, sem cobrir a tela.
  expect(await atualizando.evaluate(n => n.previousElementSibling?.textContent)).toMatch(/^Atualizado em /)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  // Ir a outro módulo e voltar no meio da rodada não a larga nem pede outra.
  const barra = page.getByRole('navigation', { name: 'Módulos' })
  await barra.getByRole('button', { name: 'Listas', exact: true }).click()
  await barra.getByRole('button', { name: 'Finanças', exact: true }).click()
  await expect(atualizando).toBeVisible()
  expect(pedidos).toHaveLength(1)

  // A rodada acaba: o Resumo relê, e o cartão que estava na tela é o mesmo (nenhum esqueleto no lugar dele).
  const cartao = await totais(page).elementHandle()
  expect(resumos).toHaveLength(1)
  acabar()
  await expect(atualizando).toHaveCount(0)
  await expect.poll(() => resumos.length).toBe(2)
  await expect(idade(page)).toBeVisible()
  expect(await cartao!.evaluate(n => n.isConnected)).toBe(true)
})

test('dentro do piso de 10 minutos, sem rodada a seguir, a tela não diz que está atualizando nem pede o andamento', async ({ page }) => {
  const pedidos = await servirColeta(page, { run_id: null, motivo: 'recente' })
  const andamentos: string[] = []
  page.on('request', r => { if (new URL(r.url()).pathname.includes('/api/financas/aplicar/')) andamentos.push(r.url()) })
  const respondido = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/api/financas/coleta'))
  await abrirNoMes(page)
  await respondido
  await expect(idade(page)).toBeVisible()
  await expect(totais(page)).toBeVisible()
  await expect(page.getByText('Atualizando…')).toHaveCount(0)
  expect(pedidos).toEqual([{ origem: 'tela' }])
  expect(andamentos).toEqual([])
})

test('com o dado velho, o atualizando fica logo abaixo do alerta, no alto', async ({ page }) => {
  await servirColeta(page, { run_id: 'r1', motivo: null })
  let acabar!: () => void
  const rodada = new Promise<void>(r => { acabar = r })
  await page.route('**/api/financas/aplicar/r1**', async r => {
    await rodada
    return r.fulfill({ json: { run_id: 'r1', state: 'success', finished_at: '2026-06-15T12:00:00+00:00' } })
  })
  let ultima = new Date(Date.now() - 3 * 24 * 60 * 60 * 1000).toISOString()
  await page.route('**/api/financas/avisos', r => r.fulfill({ json: { avisos: [], ultima_rodada_boa: ultima } }))
  await page.goto('')
  const velho = page.getByRole('alert').filter({ hasText: 'os dados podem estar velhos' })
  await expect(velho).toBeVisible()
  expect(await velho.evaluate(n => n.nextElementSibling?.textContent)).toBe('Atualizando…')
  // A rodada acaba e traz o dado novo: o alerta e o atualizando somem, fica a hora do dado.
  ultima = new Date().toISOString()
  acabar()
  await expect(velho).toHaveCount(0)
  await expect(page.getByText('Atualizando…')).toHaveCount(0)
  await expect(idade(page)).toBeVisible()
})

test('com o pipeline ocupado com outra rodada, a tela diz que atualiza na próxima coleta', async ({ page }) => {
  await servirColeta(page, { run_id: null, motivo: 'ocupado' })
  await abrirNoMes(page)
  await expect(idade(page)).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: /^Atualiza na próxima coleta\.$/ })).toBeVisible()
  await expect(page.getByText('Atualizando…')).toHaveCount(0)
})
