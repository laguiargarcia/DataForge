import { test, expect, type BrowserContext, type Page } from '@playwright/test'
import { login, soLista } from '../playwright.config'

// O painel de controle do admin (df-8x0m.23.6.8.9). A pessoa do login tem a marca de admin no esqueleto. De quem é
// cada conta fica nos Bancos das Finanças (e2e/bancos.spec.ts, df-qrc49.11).

async function entrar(contexto: BrowserContext, quem: { nome: string }) {
  const r = await contexto.request.post('api/entrar', { data: quem })
  expect(r.status()).toBe(204)
}

let problemas: string[] = []

function vigiar(page: Page) {
  page.on('console', m => { if (m.type() === 'error') problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
}

test.beforeEach(() => { problemas = [] })
test.afterEach(() => { expect(problemas).toEqual([]) })

const barra = (page: Page) => page.getByRole('navigation', { name: 'Módulos' })

test('quem não é admin não vê o Painel nos Ajustes, nem pelo endereço, e a rota o recusa', async ({ browser, baseURL }) => {
  const contexto = await browser.newContext({ baseURL })
  await entrar(contexto, soLista)
  const page = await contexto.newPage()
  vigiar(page)
  const pedidos: string[] = []
  page.on('request', r => pedidos.push(new URL(r.url()).pathname))
  await page.goto('?tela=admin')
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Painel', exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: 'Ajustes', exact: true }).first().click()
  await expect(page.getByRole('heading', { name: 'Ajustes', exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Casa' })).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Finanças' })).toHaveCount(0)
  expect(pedidos.filter(p => p.startsWith('/api/admin/'))).toEqual([])
  expect((await contexto.request.get('api/admin/contas')).status()).toBe(403)
  await contexto.close()
})

test('para o admin sem módulos o Painel é a tela inicial: sem voltar para os Ajustes, que ainda o oferecem', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  const eu = await (await page.request.get('api/eu')).json()
  await page.route('**/api/eu', r => r.fulfill({ json: { ...eu, modulos: [] } }))
  await page.goto('')
  await expect(page.getByRole('heading', { name: 'Painel', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Voltar para os ajustes' })).toHaveCount(0)
  await expect(barra(page)).toHaveCount(0)
  await page.getByRole('button', { name: 'Ajustes', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Casa' }).getByRole('button', { name: 'Painel', exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Finanças' })).toHaveCount(0)
})

// O último backup e o último deploy no topo do painel (df-fghwr). O esqueleto não tem backup.json nem
// deploy.json: a rota de verdade responde, e o backup sem registro é pendência. Depois a rota é trocada
// por uma falha do backup e, em seguida, por um sucesso, que tira o destaque.
const saude = (page: Page) => page.getByRole('list', { name: 'Último backup e último deploy' }).getByRole('listitem')
const AGORA = new Date().toISOString()
const SHA = 'abcdef1234567890abcdef1234567890abcdef12'

test('o painel mostra o último backup e o último deploy, e a falha fica em destaque até um sucesso', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  const lida = page.waitForResponse(r => new URL(r.url()).pathname === '/api/admin/saude')
  await page.goto('?tela=admin')
  expect((await lida).status()).toBe(200)
  await expect(saude(page).filter({ hasText: 'Backup' })).toContainText('Nenhum backup com sucesso registrado.')
  await expect(saude(page).filter({ hasText: 'Deploy' })).toContainText('Sem registro de deploy.')

  let falhou = true
  await page.route('**/api/admin/saude', rota => rota.fulfill({ json: {
    backup: { ultimo_sucesso: { em: AGORA, bytes: 2_500_000 }, falha: falhou ? { em: AGORA } : null },
    deploy: { sucesso: { sha: SHA, em: AGORA }, tentativa: { sha: SHA, codigo: 0, em: AGORA }, falha: null, pendente_desde: null },
  } }))
  await page.reload()
  const backup = saude(page).filter({ hasText: 'Backup' })
  await expect(backup).toContainText(/O backup falhou em \d{2}\/\d{2} às \d{2}:\d{2}/)
  await expect(backup).toHaveClass(/bg-alerta-fundo/)
  await expect(saude(page).filter({ hasText: 'Deploy' })).toContainText(/Último deploy em \d{2}\/\d{2} às \d{2}:\d{2}/)

  falhou = false
  await page.reload()
  await expect(backup).toContainText(/Último backup em \d{2}\/\d{2} às \d{2}:\d{2}/)
  await expect(backup).toContainText('2,5 MB')
  await expect(backup).not.toHaveClass(/bg-alerta-fundo/)
})
