import { test, expect, type Page } from '@playwright/test'
import { appendFileSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { login } from '../playwright.config'

// O ninho e o calendário abrem sem rede (df-4x4ht.5): o service worker guarda os arquivos das telas, e só eles; e
// uma versão nova só entra no toque da pessoa. Roda no projeto que deixa o service worker ligado (playwright.config.ts). Sem rede o Chromium escreve cada
// pedido que falha no console, então aqui só um erro da página reprova o teste.
let erros: string[] = []

test.beforeEach(({ page }) => {
  erros = []
  page.on('pageerror', e => erros.push(e.message))
})

test.afterEach(() => {
  expect(erros).toEqual([])
})

/** Abre a página com rede e espera o service worker guardar os arquivos e ficar ativo. */
async function abrirEGuardar(page: Page, endereco: string) {
  await page.goto(endereco)
  await expect(page.getByRole('main')).toBeVisible()
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
}

for (const [nome, endereco] of [['o ninho', './'], ['o calendário', './calendario/'], ['o ninho com o ?tela=', './?tela=listas']]) {
  test(`${nome} abre de novo sem rede`, async ({ page, context, baseURL }) => {
    await abrirEGuardar(page, endereco)
    await context.setOffline(true)
    await page.reload()
    await expect(page.getByRole('main')).toBeVisible()
    // Quem entregou a página foi o service worker da raiz, o mesmo para as duas.
    expect(await page.evaluate(() => navigator.serviceWorker.controller?.scriptURL)).toBe(new URL('sw.js', baseURL).href)
  })
}

test('sem rede um pedido a /api falha, em vez de vir de um cache', async ({ page, context }) => {
  await abrirEGuardar(page, './')
  const pedir = () => page.evaluate(() => fetch('/api/pessoas').then(r => `respondeu ${r.status}`, () => 'falhou'))
  await page.reload()   // agora o service worker controla a página
  expect(await pedir()).toBe('respondeu 200')
  await context.setOffline(true)
  expect(await pedir()).toBe('falhou')
})

/** Abre a página já entregue pelo service worker, com a ana dentro. */
async function abrirControlada(page: Page, endereco: string) {
  await abrirEGuardar(page, endereco)
  await page.reload()
  await expect(page.getByRole('main').or(page.getByRole('navigation'))).not.toHaveCount(0)
  expect(await page.evaluate(() => navigator.serviceWorker.controller !== null)).toBe(true)
}

// O sw.js que o servidor do teste entrega, do build. O pedido do navegador por ele não passa pelo page.route, então
// o teste que faz as vezes de um deploy muda o arquivo, e ele volta ao que era quando o teste acaba.
const SW = resolve(import.meta.dirname, '../dist/sw.js')
const swDoBuild = readFileSync(SW, 'utf8')
test.afterEach(() => writeFileSync(SW, swDoBuild))

/** Faz as vezes de um deploy: o servidor passa a entregar outro sw.js, e a página pergunta por ele. */
async function publicarVersaoNova(page: Page) {
  appendFileSync(SW, '\n// outra versão')
  await page.evaluate(async () => { await (await navigator.serviceWorker.ready).update() })
}

const aviso = (page: Page) => page.getByText('Há uma versão nova.')

test('a versão nova avisa sem tapar o que fica embaixo da tela, e Depois tira o aviso', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  await abrirControlada(page, './?tela=listas')
  const calendario = await context.newPage()
  await abrirControlada(calendario, './calendario/')
  await publicarVersaoNova(page)
  await expect(aviso(page)).toBeVisible()
  await expect(aviso(calendario)).toBeVisible()
  // O toque de teste falha se outra coisa, como o aviso, estiver por cima do botão.
  await page.getByRole('button', { name: '+ Nova lista' }).click({ trial: true })
  await calendario.getByRole('button', { name: 'Criar', exact: true }).click({ trial: true })
  await page.getByRole('button', { name: 'Depois' }).click()
  await expect(aviso(page)).toHaveCount(0)
  await expect(aviso(calendario)).toBeVisible()
})

test('Atualizar recarrega só a página do toque: a outra segue aberta, com o aviso, até o toque nela', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  await abrirControlada(page, './?tela=listas')
  const calendario = await context.newPage()
  await abrirControlada(calendario, './calendario/')
  await publicarVersaoNova(page)
  await expect(aviso(page)).toBeVisible()
  await expect(aviso(calendario)).toBeVisible()
  // Uma marca que só some se a página recarregar.
  const marcar = (p: Page) => p.evaluate(() => { document.documentElement.dataset.aberta = 'sim' })
  const marca = (p: Page) => p.locator('html[data-aberta]')
  await marcar(page)
  await marcar(calendario)
  await page.getByRole('button', { name: 'Atualizar' }).click()
  await expect(marca(page)).toHaveCount(0)
  await expect(aviso(page)).toHaveCount(0)
  await expect(marca(calendario)).toHaveCount(1)
  await expect(aviso(calendario)).toBeVisible()
  await calendario.getByRole('button', { name: 'Atualizar' }).click()
  await expect(marca(calendario)).toHaveCount(0)
  await expect(aviso(calendario)).toHaveCount(0)
})
