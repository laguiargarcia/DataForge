import { test, expect, type Page } from '@playwright/test'
import { login, soLista } from '../playwright.config'

// O app do calendário (df-8j22x.17): a segunda página do build, em /calendario/, com a casca dela e a sessão do ninho.
// Cada teste começa num navegador sem sessão. O 401 de quem ainda não entrou o Chromium escreve no console; qualquer
// outro erro de console ou de página reprova o teste.
let problemas: string[] = []

test.beforeEach(({ page }) => {
  problemas = []
  page.on('console', m => {
    if (m.type() === 'error' && !m.text().includes('401')) problemas.push(`console: ${m.text()}`)
  })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
})

test.afterEach(() => {
  expect(problemas).toEqual([])
})

const abas = (page: Page) => page.getByRole('navigation', { name: 'Telas' })
const titulo = (page: Page, nome: string) => page.getByRole('heading', { level: 1, name: nome, exact: true })
const escolher = (page: Page, nome: string) =>
  page.getByRole('region', { name: 'Quem é você?' }).getByRole('button', { name: nome, exact: true }).click()

test('o calendário pergunta quem é você, entra e troca entre as quatro abas', async ({ page }) => {
  await page.goto('calendario/')
  await expect(titulo(page, 'Quem é você?')).toBeVisible()
  await expect(abas(page)).toHaveCount(0)
  await escolher(page, login.nome)

  await expect(titulo(page, 'Hoje')).toBeVisible()
  await expect(abas(page).getByRole('button')).toHaveText(['Hoje', 'Semana', 'Mês', 'Sem data'])
  for (const nome of ['Semana', 'Mês', 'Sem data', 'Hoje']) {
    const aba = abas(page).getByRole('button', { name: nome, exact: true })
    await aba.click()
    await expect(aba).toHaveAttribute('aria-current', 'page')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText([nome])   // só a tela da aba aberta
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), nome).toBe(true)
  }

  await page.reload()   // o aparelho segue com a sessão
  await expect(titulo(page, 'Hoje')).toBeVisible()
})

test('o voltar do celular leva de outra aba a Hoje', async ({ page }) => {
  await page.goto('calendario/')
  await escolher(page, login.nome)
  await abas(page).getByRole('button', { name: 'Semana', exact: true }).click()
  await abas(page).getByRole('button', { name: 'Mês', exact: true }).click()
  await expect(titulo(page, 'Mês')).toBeVisible()
  await page.goBack()
  await expect(titulo(page, 'Hoje')).toBeVisible()
  expect(new URL(page.url()).pathname).toBe('/calendario/')
})

test('quem não tem o módulo vê um aviso no lugar das abas e pode trocar de pessoa', async ({ page }) => {
  await page.goto('calendario/')
  await expect(titulo(page, 'Quem é você?')).toBeVisible()
  // Todas as pessoas do esqueleto têm o módulo: a resposta de quem não tem é trocada aqui.
  await page.route('**/api/eu', rota => rota.fulfill({ json: { id: 'p9', nome: 'rui', modulos: ['lista'], admin: false } }))
  await escolher(page, soLista.nome)
  await expect(page.getByText('rui, você ainda não tem acesso ao calendário.')).toBeVisible()
  await expect(abas(page)).toHaveCount(0)
  await page.getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
  await expect(titulo(page, 'Quem é você?')).toBeVisible()
})

test('a página do calendário tem o nome, os ícones e o manifesto dela', async ({ page }) => {
  await page.goto('calendario')   // sem a barra do fim, o servidor leva ao endereço certo
  await expect(page).toHaveURL(/\/calendario\/$/)
  await expect(page).toHaveTitle('Calendário')
  for (const [rel, tipo] of [['icon', 'image/png'], ['apple-touch-icon', 'image/png'], ['manifest', 'application/manifest+json']]) {
    const endereco = await page.locator(`link[rel="${rel}"]`).evaluate((l: HTMLLinkElement) => l.href)
    expect(new URL(endereco).pathname).toMatch(/^\/calendario\//)
    const r = await page.request.get(endereco)
    expect([r.status(), r.headers()['content-type']], rel).toEqual([200, tipo])
  }
  const manifesto = await (await page.request.get('calendario/app.webmanifest')).json() as { start_url: string; icons: { src: string }[] }
  expect(manifesto.start_url).toBe('/calendario/')
  for (const { src } of manifesto.icons) expect((await page.request.get(`calendario/${src}`)).status(), src).toBe(200)
})

test('quem entrou pelo calendário já está no ninho em /, que segue com o nome e a barra dele', async ({ page }) => {
  await page.goto('calendario/')
  await escolher(page, soLista.nome)
  await expect(titulo(page, 'Hoje')).toBeVisible()
  await page.goto('')
  await expect(page).toHaveTitle('ninho')
  await expect(titulo(page, 'Compras')).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Módulos' }).getByRole('button')).toHaveText(['Listas'])
  await expect(abas(page)).toHaveCount(0)
})
