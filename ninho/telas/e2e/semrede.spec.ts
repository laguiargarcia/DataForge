import { test, expect, type Page } from '@playwright/test'

// O ninho e o calendário abrem sem rede (df-4x4ht.5): o service worker guarda os arquivos das telas, e só eles.
// Roda no projeto que deixa o service worker ligado (playwright.config.ts). Sem rede o Chromium escreve cada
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
