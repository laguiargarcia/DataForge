import { test, expect, type Page } from '@playwright/test'
import { login } from '../playwright.config'

// O voltar do celular (decisão df-c0vna, df-ezrzv; src/voltar.ts): o page.goBack() faz o que o botão
// do Android e o gesto do iPhone fazem. Cada voltar desfaz um passo (uma camada aberta, depois o módulo
// que não é o inicial) e só então sai do app, para a página de antes (about:blank no teste). O mês e a
// parte de Finanças não são passos.

let problemas: string[] = []

test.beforeEach(async ({ page }) => {
  problemas = []
  const r = await page.context().request.post('api/entrar', { data: login })
  expect(r.status()).toBe(204)
  page.on('console', m => { if (m.type() === 'error') problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
})

test.afterEach(() => {
  expect(problemas).toEqual([])
})

const MES = '2026-06'
const barra = (page: Page) => page.getByRole('navigation', { name: 'Módulos' })
const titulo = (page: Page, nome: string) => page.getByRole('heading', { name: nome, exact: true })
const totais = (page: Page) => page.getByRole('region', { name: 'Totais do mês' })

async function voltar(page: Page) {
  await page.goBack()
}

async function saiuDoApp(page: Page) {
  await voltar(page)
  await expect(page).toHaveURL('about:blank')
}

async function abrirAjustes(page: Page) {
  await page.getByRole('button', { name: 'Ajustes', exact: true }).click()
  await expect(titulo(page, 'Ajustes')).toBeVisible()
}

test('os Ajustes fecham com o voltar, e o que se abre por eles volta a eles, pelo voltar ou pelo botão do cabeçalho', async ({ page }) => {
  await page.goto(`?mes=${MES}`)
  await expect(titulo(page, 'Transações')).toBeVisible()
  await barra(page).getByRole('button', { name: 'Agenda', exact: true }).click()
  await expect(page).toHaveURL(/tela=agenda/)

  // Sobre a Agenda, os Ajustes cobrem a tela e a barra; o voltar os fecha e devolve a Agenda.
  await abrirAjustes(page)
  await expect(barra(page)).toHaveCount(0)
  await voltar(page)
  await expect(titulo(page, 'Ajustes')).toHaveCount(0)
  await expect(barra(page).getByRole('button', { name: 'Agenda', exact: true })).toHaveAttribute('aria-current', 'page')

  // Uma parte de Finanças aberta pelos Ajustes não tem a linha das partes; o voltar leva aos Ajustes, e o
  // seguinte à tela inicial, na parte inicial.
  await abrirAjustes(page)
  await page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: 'Categorias', exact: true }).click()
  await expect(titulo(page, 'Categorias')).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Partes de Finanças' })).toBeHidden()
  await voltar(page)
  await expect(titulo(page, 'Ajustes')).toBeVisible()
  await voltar(page)
  await expect(titulo(page, 'Transações')).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Partes de Finanças' })).toBeVisible()

  // O Painel também: o Voltar do cabeçalho leva aos Ajustes, e o deles à tela inicial.
  await abrirAjustes(page)
  await page.getByRole('region', { name: 'Casa' }).getByRole('button', { name: 'Painel', exact: true }).click()
  await expect(titulo(page, 'Painel')).toBeVisible()
  await page.getByRole('button', { name: 'Voltar para os ajustes' }).click()
  await expect(titulo(page, 'Ajustes')).toBeVisible()
  await page.getByRole('button', { name: 'Voltar', exact: true }).click()
  await expect(titulo(page, 'Transações')).toBeVisible()
  await saiuDoApp(page)
})

test('o voltar fecha o detalhe, a lista e o módulo, um por vez, sem andar por meses nem partes, e só então sai', async ({ page }) => {
  await page.goto(`?mes=${MES}`)
  await expect(titulo(page, 'Transações')).toBeVisible()
  // Mês e parte trocam o endereço sem entrar no histórico.
  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await page.getByRole('navigation', { name: 'Partes de Finanças' }).getByRole('button', { name: 'Resumo' }).click()
  await expect(page).toHaveURL(/\?mes=2026-05&parte=resumo$/)
  await expect(totais(page)).toBeVisible()

  // O detalhe de uma categoria do Resumo fecha com o voltar, e o Resumo fica no mesmo mês.
  await page.getByRole('region', { name: 'Para onde foi' }).getByRole('button').first().click()
  await expect(totais(page)).toBeHidden()
  await voltar(page)
  await expect(totais(page)).toBeVisible()
  await expect(page).toHaveURL(/\?mes=2026-05&parte=resumo$/)

  // Compras: a lista aberta volta ao índice, o índice volta a Finanças.
  await barra(page).getByRole('button', { name: 'Listas', exact: true }).click()
  await expect(titulo(page, 'Compras')).toBeVisible()
  await page.getByRole('button', { name: 'Mercado', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Voltar para as listas' })).toBeVisible()
  await expect(page).toHaveURL(/tela=listas$/)
  await voltar(page)
  await expect(titulo(page, 'Compras')).toBeVisible()
  await expect(page).toHaveURL(/tela=listas$/)
  await voltar(page)
  await expect(titulo(page, 'Resumo')).toBeVisible()
  await expect(page).toHaveURL(/\?mes=2026-05&parte=resumo$/)

  await saiuDoApp(page)
})

test('trocar de módulo não empilha, a edição de uma lista fecha com o voltar e o endereço direto abre a tela', async ({ page }) => {
  await page.goto(`?tela=listas&tipo=desejos&mes=${MES}`)
  await expect(titulo(page, 'Desejos')).toBeVisible()
  await page.getByRole('navigation', { name: 'Tipos de lista' }).getByRole('button', { name: 'Compras', exact: true }).click()
  await expect(titulo(page, 'Compras')).toBeVisible()
  // Segurar a linha abre a edição (df-2cxyr).
  await page.getByRole('button', { name: 'Mercado', exact: true }).hover()
  await page.mouse.down()
  const edicao = page.getByRole('form', { name: 'Editar Mercado' })
  await expect(edicao).toBeVisible()
  await page.mouse.up()
  await voltar(page)
  await expect(edicao).toBeHidden()
  await expect(titulo(page, 'Compras')).toBeVisible()

  await barra(page).getByRole('button', { name: 'Agenda', exact: true }).click()
  await expect(page).toHaveURL(/tela=agenda/)
  // Três módulos depois, um voltar só leva ao inicial.
  await voltar(page)
  await expect(titulo(page, 'Transações')).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`\\?mes=${MES}$`))
  await saiuDoApp(page)
})

test('no módulo inicial, sem nada aberto, o primeiro voltar sai do app; voltar ao inicial pela barra também tira o passo', async ({ page }) => {
  await page.goto(`?mes=${MES}`)
  await expect(titulo(page, 'Transações')).toBeVisible()
  await barra(page).getByRole('button', { name: 'Listas', exact: true }).click()
  await expect(titulo(page, 'Compras')).toBeVisible()
  await barra(page).getByRole('button', { name: 'Finanças', exact: true }).click()
  await expect(titulo(page, 'Transações')).toBeVisible()
  await saiuDoApp(page)
})

test('a linha aberta de Transações fecha com o voltar e, escondida por outra parte, não é um passo', async ({ page }) => {
  await page.goto(`?mes=${MES}`)
  const linha = page.getByRole('region', { name: 'Transações do mês' }).getByRole('listitem').first()
  await linha.getByRole('button').first().click()
  await expect(linha.getByLabel('Categoria')).toBeVisible()
  await voltar(page)
  await expect(linha.getByLabel('Categoria')).toBeHidden()
  await expect(titulo(page, 'Transações')).toBeVisible()

  await linha.getByRole('button').first().click()
  await expect(linha.getByLabel('Categoria')).toBeVisible()
  await page.getByRole('navigation', { name: 'Partes de Finanças' }).getByRole('button', { name: 'Resumo' }).click()
  await expect(totais(page)).toBeVisible()
  await saiuDoApp(page)
})

test('a lista nova e a edição de uma lista, escondidas pela outra parte das Listas, não são um passo', async ({ page }) => {
  const paraDesejosEVoltar = async () => {
    await page.getByRole('navigation', { name: 'Tipos de lista' }).getByRole('button', { name: 'Desejos', exact: true }).click()
    await expect(titulo(page, 'Desejos')).toBeVisible()
    // Nada aberto à vista: o voltar sai das Listas para o módulo inicial.
    await voltar(page)
    await expect(titulo(page, 'Transações')).toBeVisible()
  }
  await page.goto('?tela=listas')
  await expect(titulo(page, 'Compras')).toBeVisible()
  await page.getByRole('button', { name: '+ Nova lista' }).click()
  await expect(page.getByRole('form', { name: 'Nova lista' })).toBeVisible()
  await paraDesejosEVoltar()

  await page.goto('?tela=listas')
  await page.getByRole('button', { name: 'Mercado', exact: true }).hover()   // segurar a linha abre a edição (df-2cxyr)
  await page.mouse.down()
  await expect(page.getByRole('form', { name: 'Editar Mercado' })).toBeVisible()
  await page.mouse.up()
  await paraDesejosEVoltar()
})

test('nas Categorias, o voltar fecha a linha aberta e o seguinte leva aos Ajustes', async ({ page }) => {
  await page.goto('?parte=categorias')
  const dicionario = page.getByRole('region', { name: 'Dicionário de categorias' })
  await dicionario.getByRole('listitem').first().getByRole('button').click()
  await expect(dicionario.getByRole('button', { name: 'Salvar' })).toBeVisible()
  await voltar(page)
  await expect(dicionario.getByRole('button', { name: 'Salvar' })).toBeHidden()
  // Categorias é dos Ajustes (df-kzeez): aberta pelo endereço também, volta a eles.
  await voltar(page)
  await expect(titulo(page, 'Ajustes')).toBeVisible()
  await voltar(page)
  await expect(titulo(page, 'Transações')).toBeVisible()
  await saiuDoApp(page)
})

