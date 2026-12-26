import { test, expect, type APIRequestContext } from '@playwright/test'
import { login, soLista } from '../playwright.config'

// Compras sem rede (df-4x4ht.11): o teste de navegador do contrato (docs/architecture-v2/mobile-client.md, "Check").
// Roda no projeto que deixa o service worker ligado (playwright.config.ts), e a rede é cortada de verdade, só a da
// página: os pedidos do teste ao servidor (`request`) seguem. Sem rede o Chromium escreve cada pedido que falha no
// console, então aqui só um erro da página reprova o teste.
let erros: string[] = []

test.beforeEach(({ page }) => {
  erros = []
  page.on('pageerror', e => erros.push(e.message))
})

test.afterEach(() => {
  expect(erros).toEqual([])
})

type Item = { id: string; texto: string; comprado: boolean; adicionado_por: string }

const itensNoServidor = async (sessao: APIRequestContext) =>
  ((await (await sessao.get('api/lista/itens')).json()) as { itens: Item[] }).itens

async function esvaziar(sessao: APIRequestContext) {
  for (const { id } of await itensNoServidor(sessao)) expect((await sessao.delete(`api/lista/itens/${id}`)).status()).toBe(204)
}

test('sem rede, Compras mostra a cópia e guarda o que a pessoa acrescenta e marca; com a rede o servidor recebe, e a mudança no item que a outra pessoa apagou aparece nas recusadas', async ({ page, context, browser, baseURL }) => {
  const ana = context.request
  expect((await ana.post('api/entrar', { data: login })).status()).toBe(204)
  await esvaziar(ana)
  const { listas } = await (await ana.get('api/lista/listas')).json() as { listas: { id: string; nome: string }[] }
  const mercado = listas.find(l => l.nome === 'Mercado')!.id
  // O que a outra pessoa da casa já tinha posto na lista.
  const outra = await browser.newContext({ baseURL })
  const beto = outra.request
  expect((await beto.post('api/entrar', { data: soLista })).status()).toBe(204)
  for (const texto of ['leite', 'sabão']) {
    expect((await beto.post('api/lista/itens', { data: { texto, lista_id: mercado } })).status()).toBe(201)
  }

  await page.goto('./?tela=listas')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  await page.getByRole('button', { name: 'Mercado', exact: true }).click()
  const aComprar = page.getByRole('list', { name: 'A comprar', exact: true })
  const comprados = page.getByRole('list', { name: 'Comprados', exact: true })
  await expect(aComprar.getByRole('checkbox')).toHaveCount(2)

  await context.setOffline(true)
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('pão')
  await campo.press('Enter')
  await expect(aComprar.getByRole('checkbox', { name: 'pão' })).toBeVisible()
  await aComprar.getByRole('checkbox', { name: 'leite' }).click()   // marcado, o item muda de lista
  await aComprar.getByRole('checkbox', { name: 'sabão' }).click()
  await expect(comprados.getByRole('checkbox')).toHaveCount(2)
  const cabecalho = page.locator('header').filter({ visible: true })
  await expect(cabecalho.getByText('3 a enviar', { exact: true })).toBeVisible()

  // A página reaberta com a rede ainda cortada: o índice e a lista vêm da cópia, com o que a pessoa fez.
  await page.reload()
  await page.getByRole('button', { name: 'Mercado', exact: true }).click()
  await expect(aComprar.getByRole('checkbox', { name: 'pão' })).toBeVisible()
  await expect(comprados.getByRole('checkbox', { name: 'leite' })).toBeChecked()
  await expect(comprados.getByRole('checkbox', { name: 'sabão' })).toBeChecked()
  await expect(cabecalho.getByText('3 a enviar', { exact: true })).toBeVisible()
  expect((await itensNoServidor(ana)).map(i => [i.texto, i.comprado])).toEqual([['sabão', false], ['leite', false]])

  // Nesse meio tempo a outra pessoa apagou o sabão.
  const sabao = (await itensNoServidor(beto)).find(i => i.texto === 'sabão')!
  expect((await beto.delete(`api/lista/itens/${sabao.id}`)).status()).toBe(204)
  await outra.close()

  // A rede volta: a fila sai em ordem, o servidor fica com o pão da ana e o leite comprado, e recusa marcar o sabão.
  await context.setOffline(false)
  await expect.poll(async () => (await itensNoServidor(ana)).map(i => [i.texto, i.comprado, i.adicionado_por]))
    .toEqual([['pão', false, login.nome], ['leite', true, soLista.nome]])
  await expect(page.getByText('Marcar sabão como comprado', { exact: true })).toBeVisible()
  await expect(page.getByText(/^Não foi feito: /)).toBeVisible()
  await expect(cabecalho.getByText('Sem rede', { exact: true })).toHaveCount(0)
  // A tela relê do servidor: o sabão, que não existe mais, sai dela.
  await expect(page.getByRole('checkbox', { name: 'sabão' })).toHaveCount(0)
  await expect(aComprar.getByRole('checkbox', { name: 'pão' })).toBeVisible()
  await expect(comprados.getByRole('checkbox', { name: 'leite' })).toBeChecked()

  await esvaziar(ana)   // os outros specs usam o mesmo servidor
})
