import { test, expect, type BrowserContext, type Page } from '@playwright/test'
import { login, soLista } from '../playwright.config'

// O painel de controle do admin (df-8x0m.23.6.8.9). A pessoa do login tem a marca de admin no
// esqueleto; as contas são as do finance_demo, nenhuma com dono, e as pessoas são as do esqueleto.

async function entrar(contexto: BrowserContext, quem: { nome: string; senha: string }) {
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
const contas = (page: Page) => page.getByRole('list', { name: 'Contas publicadas' }).getByRole('listitem')
const salva = (page: Page) => page.getByText('Marca salva. Vale na próxima rodada das finanças')

test('o admin abre o painel, vê uma conta sem dono, marca o dono e vê que a marca foi salva e quando vale', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  const marcas: string[] = []
  page.on('request', r => { if (new URL(r.url()).pathname.startsWith('/api/admin/')) marcas.push(`${r.method()} ${new URL(r.url()).pathname}`) })
  await page.goto('')
  await barra(page).getByRole('button', { name: 'Painel', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Painel', exact: true })).toBeVisible()
  await expect(page).toHaveURL(/[?&]tela=admin$/)
  await expect(contas(page).first()).toBeVisible()
  await expect(page.getByText(/^\d+ contas? sem dono\.$/)).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  const dono = contas(page).first().getByRole('combobox')
  await expect(dono).toHaveValue('')
  await expect(dono.locator('option:checked')).toHaveText('Sem dono')
  await expect(salva(page)).toHaveCount(0)

  await dono.selectOption({ label: soLista.nome })
  await expect(salva(page)).toBeVisible()
  await expect(dono.locator('option:checked')).toHaveText(soLista.nome)
  // Relido do servidor: a marca ficou gravada.
  await page.reload()
  await expect(contas(page).first().getByRole('combobox').locator('option:checked')).toHaveText(soLista.nome)

  // Desfaz, para a conta voltar a não ter dono e os outros testes acharem o esqueleto como estava.
  await contas(page).first().getByRole('combobox').selectOption({ label: 'Sem dono' })
  await expect(salva(page)).toBeVisible()
  await expect(contas(page).first().getByRole('combobox')).toHaveValue('')
  await expect(contas(page).first().getByRole('combobox')).toBeEnabled()
  // A conta vai no corpo do PUT, nunca no caminho, que o log de acesso guarda.
  expect(marcas.filter(m => m.startsWith('PUT'))).toEqual(['PUT /api/admin/contas', 'PUT /api/admin/contas'])
})

test('o painel cabe numa tela grande, com o dono ao lado da conta', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.goto('?tela=admin')
  const linha = contas(page).first()
  await expect(linha).toBeVisible()
  const nome = await linha.locator('span').first().boundingBox()
  const dono = await linha.getByRole('combobox').boundingBox()
  expect(dono!.x).toBeGreaterThan(nome!.x + nome!.width - 1)
  expect(Math.abs(dono!.y - nome!.y)).toBeLessThan(dono!.height)
})

test('quem não é admin não vê o Painel na barra, nem pelo endereço, e a rota o recusa', async ({ browser, baseURL }) => {
  const contexto = await browser.newContext({ baseURL })
  await entrar(contexto, soLista)
  const page = await contexto.newPage()
  vigiar(page)
  const pedidos: string[] = []
  page.on('request', r => pedidos.push(new URL(r.url()).pathname))
  await page.goto('?tela=admin')
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  await expect(barra(page).getByRole('button', { name: 'Painel', exact: true })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Painel', exact: true })).toHaveCount(0)
  expect(pedidos.filter(p => p.startsWith('/api/admin/'))).toEqual([])
  expect((await contexto.request.get('api/admin/contas')).status()).toBe(403)
  await contexto.close()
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
  await expect(backup).toContainText('O backup falhou há menos de um dia')
  await expect(backup).toHaveClass(/bg-alerta-fundo/)
  await expect(saude(page).filter({ hasText: 'Deploy' })).toContainText('Último deploy há menos de um dia')
  await expect(contas(page).first()).toBeVisible()   // as contas continuam abaixo

  falhou = false
  await page.reload()
  await expect(backup).toContainText('Último backup há menos de um dia')
  await expect(backup).toContainText('2,5 MB')
  await expect(backup).not.toHaveClass(/bg-alerta-fundo/)
})
