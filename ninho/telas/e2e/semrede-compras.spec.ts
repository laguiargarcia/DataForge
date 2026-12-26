import { test, expect, type APIRequestContext, type Page } from '@playwright/test'
import { login, soLista } from '../playwright.config'

// Compras sem rede (df-4x4ht.11, df-4x4ht.12): o teste de navegador do contrato (docs/architecture-v2/mobile-client.md, "Check").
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

type Lista = { id: string; nome: string; fixada: boolean }

const listasNoServidor = async (sessao: APIRequestContext) =>
  ((await (await sessao.get('api/lista/listas')).json()) as { listas: Lista[] }).listas

/** Segura o botão do mouse na linha de uma lista do índice até a edição dela abrir. */
async function segurarParaEditar(p: Page, nome: string) {
  await p.getByRole('button', { name: nome, exact: true }).hover()
  await p.mouse.down()
  const edicao = p.getByRole('form', { name: `Editar ${nome}` })
  await expect(edicao).toBeVisible()
  await p.mouse.up()
  return edicao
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

test('sem rede, o índice de Compras cria uma lista que abre e recebe um item, fixa outra, renomeia uma do alto da tela dela e apaga duas vazias, uma de cada lugar; com a rede o servidor recebe, e o apagar da lista em que a outra pessoa pôs um item aparece nas recusadas', async ({ page, context, browser, baseURL }) => {
  const ana = context.request
  expect((await ana.post('api/entrar', { data: login })).status()).toBe(204)
  await esvaziar(ana)
  const deAntes = (await listasNoServidor(ana)).map(l => l.nome)
  for (const nome of ['Padaria', 'Feira', 'Horta', 'Sobras']) {
    expect((await ana.post('api/lista/listas', { data: { nome, icone: '🛒', cor: '#addcaa' } })).status()).toBe(201)
  }
  const linha = (nome: string) => page.getByRole('button', { name: nome, exact: true })
  const voltar = page.getByRole('button', { name: 'Voltar para as listas' })
  const aComprar = page.getByRole('list', { name: 'A comprar', exact: true })

  // Com rede o aparelho só abre o índice, nunca uma lista.
  await page.goto('./?tela=listas')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  await expect(linha('Sobras')).toBeVisible()

  await context.setOffline(true)
  // A lista nova abre e recebe um item.
  await page.getByRole('button', { name: '+ Nova lista' }).click()
  const nova = page.getByRole('form', { name: 'Nova lista' })
  await nova.getByRole('textbox', { name: 'Nome da lista' }).fill('Farmácia')
  await nova.getByRole('button', { name: 'Criar lista' }).click()
  await expect(nova).toHaveCount(0)
  await linha('Farmácia').click()
  await expect(page.getByRole('heading', { name: 'Farmácia', exact: true })).toBeVisible()
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('dipirona')
  await campo.press('Enter')
  await expect(aComprar.getByRole('checkbox', { name: 'dipirona' })).toBeVisible()
  await voltar.click()
  // Outra é fixada pelo índice.
  await (await segurarParaEditar(page, 'Padaria')).getByRole('button', { name: 'Fixar no alto' }).click()
  const fixadas = page.getByRole('region', { name: 'Fixadas', exact: true })
  await expect(fixadas.getByRole('button', { name: 'Padaria', exact: true })).toBeVisible()
  // Uma muda de nome pelo alto da tela dela.
  await linha('Feira').click()
  await page.getByRole('button', { name: 'Editar Feira' }).click()
  const edicao = page.getByRole('form', { name: 'Editar Feira' })
  await edicao.getByRole('textbox', { name: 'Nome da lista' }).fill('Quitanda')
  await edicao.getByRole('button', { name: 'Salvar' }).click()
  await expect(page.getByRole('heading', { name: 'Quitanda', exact: true })).toBeVisible()
  await expect(page.getByRole('form', { name: /^Editar / })).toHaveCount(0)
  await voltar.click()
  // E duas vazias são apagadas: uma pelo índice, a outra pelo alto da tela dela, que volta ao índice já sem ela.
  await (await segurarParaEditar(page, 'Horta')).getByRole('button', { name: 'Apagar lista' }).click()
  await expect(linha('Horta')).toHaveCount(0)
  await linha('Sobras').click()
  await page.getByRole('button', { name: 'Editar Sobras' }).click()
  await page.getByRole('button', { name: 'Apagar lista' }).click()
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  await expect(linha('Quitanda')).toBeVisible()
  await expect(linha('Sobras')).toHaveCount(0)
  const cabecalho = page.locator('header').filter({ visible: true })
  await expect(cabecalho.getByText('6 a enviar', { exact: true })).toBeVisible()

  // A página reaberta com a rede ainda cortada mostra tudo, da cópia; o servidor ainda não sabe de nada.
  await page.reload()
  await expect(linha('Farmácia')).toHaveAccessibleDescription('1 em aberto')
  await expect(fixadas.getByRole('button', { name: 'Padaria', exact: true })).toBeVisible()
  await expect(linha('Quitanda')).toBeVisible()
  await expect(linha('Feira')).toHaveCount(0)
  await expect(linha('Horta')).toHaveCount(0)
  await expect(linha('Sobras')).toHaveCount(0)
  await expect(cabecalho.getByText('6 a enviar', { exact: true })).toBeVisible()
  await linha('Farmácia').click()
  await expect(aComprar.getByRole('checkbox', { name: 'dipirona' })).toBeVisible()
  expect((await listasNoServidor(ana)).map(l => [l.nome, l.fixada])).toEqual([
    ...deAntes.map(nome => [nome, false]), ['Padaria', false], ['Feira', false], ['Horta', false], ['Sobras', false],
  ])

  // Nesse meio tempo a outra pessoa pôs um item na lista que a ana apagou.
  const outra = await browser.newContext({ baseURL })
  const beto = outra.request
  expect((await beto.post('api/entrar', { data: soLista })).status()).toBe(204)
  const horta = (await listasNoServidor(beto)).find(l => l.nome === 'Horta')!.id
  expect((await beto.post('api/lista/itens', { data: { texto: 'adubo', lista_id: horta } })).status()).toBe(201)
  await outra.close()

  // A rede volta: a fila sai em ordem. O servidor fica com a lista nova e o item dela, a fixada e o nome novo, sem a
  // vazia que foi apagada, e recusa apagar a que tem um item.
  await context.setOffline(false)
  await expect.poll(async () => (await listasNoServidor(ana)).map(l => [l.nome, l.fixada])).toEqual([
    ...deAntes.map(nome => [nome, false]), ['Padaria', true], ['Quitanda', false], ['Horta', false], ['Farmácia', false],
  ])
  const farmacia = (await listasNoServidor(ana)).find(l => l.nome === 'Farmácia')!.id
  expect((await (await ana.get('api/lista/itens')).json() as { itens: { texto: string; lista_id: string }[] }).itens
    .map(i => [i.texto, i.lista_id])).toEqual(expect.arrayContaining([['dipirona', farmacia], ['adubo', horta]]))
  await expect(page.getByText('Apagar a lista Horta', { exact: true })).toBeVisible()
  await expect(page.getByText(/^Não foi feito: /)).toBeVisible()
  // Dispensada a recusa, que fica por cima do alto da tela, o índice relê do servidor: a lista que não se apagou
  // volta, com o item da outra pessoa.
  await page.getByRole('button', { name: 'Dispensar', exact: true }).click()
  await voltar.click()
  await expect(linha('Horta')).toHaveAccessibleDescription('1 em aberto')

  // Os outros specs usam o mesmo servidor: ele volta às listas de antes.
  await esvaziar(ana)
  for (const { id, nome } of await listasNoServidor(ana)) {
    if (!deAntes.includes(nome)) expect((await ana.delete(`api/lista/listas/${id}`)).status()).toBe(204)
  }
})
