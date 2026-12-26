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

test('sem rede a casca abre com quem entrou por último, e quem troca de pessoa sem rede não volta a entrar com a rede', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  await abrirEGuardar(page, './')
  const barra = page.getByRole('navigation', { name: 'Módulos' })
  await expect(barra).toBeVisible()

  await context.setOffline(true)
  await page.reload()
  await expect(barra).toBeVisible()   // o /api/eu não respondeu: abriu com a ana, que o aparelho lembra

  await page.getByRole('button', { name: 'Ajustes', exact: true }).first().click()
  const conta = page.getByRole('region', { name: 'Conta' })
  await conta.getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
  await conta.getByRole('button', { name: 'Trocar?', exact: true }).click()
  await expect(barra).toHaveCount(0)
  await page.reload()
  await expect(page.getByText('Entrar no ninho pede rede. Confira a rede e tente de novo.')).toBeVisible()

  // A rede volta com o cookie da ana ainda valendo: a saída guardada vai antes da pergunta de quem entrou.
  await context.setOffline(false)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Quem é você?', exact: true })).toBeVisible()
  await expect(barra).toHaveCount(0)
  expect((await context.request.get('api/eu')).status()).toBe(401)
})

test('sem rede o canto do cabeçalho avisa e conta o que espera; com a rede, a mudança que o servidor recusa aparece até ser dispensada', async ({ page, context }, info) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  await abrirEGuardar(page, './?tela=listas')
  const cabecalho = page.locator('header').filter({ visible: true })
  await expect(cabecalho.getByAltText('ninho')).toBeVisible()
  await expect(cabecalho.getByText('Sem rede', { exact: true })).toHaveCount(0)

  // Uma mudança na fila da ana, como a tela de uma lista a poria: marcar um item que já não existe no servidor.
  const eu = await (await context.request.get('api/eu')).json() as { id: string }
  await context.setOffline(true)
  await page.evaluate(async pessoa => {
    const banco = await new Promise<IDBDatabase>((abriu, falhou) => {
      const pedido = indexedDB.open(`ninho-pessoa-${pessoa}`)
      pedido.onsuccess = () => abriu(pedido.result)
      pedido.onerror = () => falhou(pedido.error)
    })
    const troca = banco.transaction('fila', 'readwrite')
    troca.objectStore('fila').add({
      metodo: 'PATCH', rota: `api/lista/itens/${'e'.repeat(32)}`, corpo: { comprado: true }, descricao: 'Marcar Leite como comprado',
      op_id: 'f'.repeat(32), pessoa, feitaEm: new Date().toISOString(),
    })
    await new Promise<void>((feito, falhou) => {
      troca.oncomplete = () => feito()
      troca.onerror = () => falhou(troca.error)
    })
    banco.close()
  }, eu.id)
  await page.reload()
  await expect(cabecalho.getByText('Sem rede', { exact: true })).toBeVisible()
  await expect(cabecalho.getByText('1 a enviar', { exact: true })).toBeVisible()
  await expect(cabecalho.getByAltText('ninho')).toBeHidden()
  await page.screenshot({ path: info.outputPath('sem-rede.png') })
  // A rede volta: a fila sai, o servidor recusa a mudança, e ela aparece no alto com o motivo.
  await context.setOffline(false)
  await expect(page.getByText('Marcar Leite como comprado', { exact: true })).toBeVisible()
  await expect(page.getByText(/^Não foi feito: /)).toBeVisible()
  await expect(cabecalho.getByText('Sem rede', { exact: true })).toHaveCount(0)
  await page.screenshot({ path: info.outputPath('recusada.png') })
  await page.getByRole('button', { name: 'Dispensar', exact: true }).click()
  await expect(page.getByText('Marcar Leite como comprado', { exact: true })).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('navigation', { name: 'Módulos' })).toBeVisible()
  await expect(page.getByText('Marcar Leite como comprado', { exact: true })).toHaveCount(0)   // dispensada, não volta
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
