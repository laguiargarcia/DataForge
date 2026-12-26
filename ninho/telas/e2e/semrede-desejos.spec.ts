import { test, expect, type APIRequestContext, type Page } from '@playwright/test'
import { login, soDesejos } from '../playwright.config'

// Desejos sem rede (df-4x4ht.13): o teste de navegador do contrato (docs/architecture-v2/mobile-client.md, "Check").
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

type Desejo = {
  id: string; titulo: string; lista_id: string; realizado: boolean; prioridade: number | null; adicionado_por: string
  anotacoes: { texto: string; link: boolean }[]
}

async function entrar(sessao: APIRequestContext, quem: { nome: string }) {
  expect((await sessao.post('api/entrar', { data: quem })).status()).toBe(204)
  return ((await (await sessao.get('api/eu')).json()) as { id: string }).id
}

/** A lista "Desejos" de <dono>, que o esqueleto dá a cada pessoa. */
async function listaDe(sessao: APIRequestContext, dono: string) {
  const { listas } = (await (await sessao.get('api/desejos/listas')).json()) as { listas: { id: string; nome: string; dono: string | null }[] }
  return listas.find(l => l.dono === dono && l.nome === 'Desejos')!.id
}

const desejosDa = async (sessao: APIRequestContext, lista: string) =>
  ((await (await sessao.get(`api/desejos?lista=${lista}`)).json()) as { desejos: Desejo[] }).desejos

// Os outros specs usam o mesmo servidor, e o CI repete um caso no mesmo banco: a lista começa e acaba vazia.
async function esvaziar(sessao: APIRequestContext, lista: string) {
  for (const { id } of await desejosDa(sessao, lista)) expect((await sessao.delete(`api/desejos/${id}`)).status()).toBe(204)
}

const linhaDaLista = (p: Page, grupo: string) =>
  p.getByRole('region', { name: grupo, exact: true }).getByRole('button', { name: 'Desejos', exact: true })
const abertosDe = (p: Page) => p.getByRole('list', { name: 'Abertos', exact: true })

test('sem rede, uma lista de desejos mostra a cópia e guarda o desejo criado, a descrição, o link, a prioridade e o realizado; a página reaberta sem rede mostra tudo, e com a rede o servidor recebe', async ({ page, context }) => {
  const ana = context.request
  const lista = await listaDe(ana, await entrar(ana, login))
  await esvaziar(ana, lista)
  expect((await ana.post('api/desejos', { data: { titulo: 'bicicleta', lista_id: lista } })).status()).toBe(201)

  await page.goto('./?tela=listas&tipo=desejos')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  await linhaDaLista(page, 'De ana').click()
  const abertos = abertosDe(page)
  const bicicleta = abertos.getByRole('button', { name: 'bicicleta', exact: true })
  const patins = abertos.getByRole('button', { name: 'patins', exact: true })
  await expect(bicicleta).toBeVisible()

  await context.setOffline(true)
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('patins')
  await campo.press('Enter')
  await patins.click()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  const nota = page.getByRole('textbox', { name: 'Nova descrição' })
  await nota.fill('tamanho 38')
  await nota.press('Enter')
  const descricao = page.getByRole('list', { name: 'Descrição de patins' })
  await expect(descricao.getByRole('listitem')).toHaveText(['tamanho 38'])
  // Quem diz que a anotação é um link é o servidor; sem ele, a tela já a põe na parte dos links.
  await page.getByRole('textbox', { name: 'Novo link' }).fill('exemplo.invalid/patins')
  await page.getByRole('button', { name: 'Incluir' }).click()
  const link = page.getByRole('list', { name: 'Links de patins' }).getByRole('link', { name: 'exemplo.invalid/patins', exact: true })
  await expect(link).toHaveAttribute('href', 'https://exemplo.invalid/patins')
  await expect(descricao.getByRole('listitem')).toHaveCount(1)
  await page.getByRole('combobox', { name: /^Prioridade/ }).selectOption('3')
  await expect(page.getByText('Prioridade alta')).toBeVisible()
  await bicicleta.click()
  await page.getByRole('button', { name: 'Realizado', exact: true }).click()
  await expect(bicicleta).toHaveCount(0)
  await expect(page.getByText('Realizados (1)')).toBeVisible()
  const cabecalho = page.locator('header').filter({ visible: true })
  await expect(cabecalho.getByText('5 a enviar', { exact: true })).toBeVisible()

  // A página reaberta com a rede ainda cortada: o índice e a lista vêm da cópia, com o que a pessoa fez.
  await page.reload()
  await expect(linhaDaLista(page, 'De ana')).toHaveAccessibleDescription('1 em aberto')
  await linhaDaLista(page, 'De ana').click()
  await patins.click()
  await expect(descricao.getByRole('listitem')).toHaveText(['tamanho 38'])
  await expect(link).toHaveAttribute('href', 'https://exemplo.invalid/patins')
  await expect(page.getByText('Prioridade alta')).toBeVisible()
  await expect(page.getByText('Realizados (1)')).toBeVisible()
  await expect(cabecalho.getByText('5 a enviar', { exact: true })).toBeVisible()
  expect((await desejosDa(ana, lista)).map(d => [d.titulo, d.realizado])).toEqual([['bicicleta', false]])

  // A rede volta: a fila sai em ordem, e o servidor fica com tudo.
  await context.setOffline(false)
  await expect.poll(async () => (await desejosDa(ana, lista)).map(d => [d.titulo, d.realizado, d.prioridade, d.adicionado_por, d.anotacoes.map(a => ({ texto: a.texto, link: a.link }))])).toEqual([
    ['patins', false, 3, login.nome, [{ texto: 'tamanho 38', link: false }, { texto: 'https://exemplo.invalid/patins', link: true }]],
    ['bicicleta', true, null, login.nome, []],
  ])
  await expect(cabecalho.getByText('Sem rede', { exact: true })).toHaveCount(0)
  await expect(page.getByText(/^Não foi feito: /)).toHaveCount(0)
  // A tela relê do servidor e segue com o que ele guardou.
  await expect(link).toHaveAttribute('href', 'https://exemplo.invalid/patins')
  await expect(page.getByText('Realizados (1)')).toBeVisible()

  await esvaziar(ana, lista)
})

test('outra pessoa no mesmo aparelho, sem rede, não vê a cópia de quem entrou antes: nem as listas dele, nem o presente que ele marcou para ela', async ({ page, context }) => {
  const sessao = context.request
  const lista = await listaDe(sessao, await entrar(sessao, login))
  await esvaziar(sessao, lista)
  const criado = await sessao.post('api/desejos', { data: { titulo: 'violão', lista_id: lista } })
  expect(criado.status()).toBe(201)
  const { id: violao } = (await criado.json()) as { id: string }

  // O caio entra neste aparelho, marca o violão da ana e abre a lista dela: a cópia dele guarda a marca.
  await entrar(sessao, soDesejos)
  expect((await sessao.put(`api/desejos/${violao}/presente`)).status()).toBe(200)
  await page.goto('./?tela=listas&tipo=desejos')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  await linhaDaLista(page, 'De ana').click()
  await expect(abertosDe(page).getByRole('button', { name: 'violão', exact: true })).toBeVisible()
  await expect(page.getByText('Você vai dar', { exact: true })).toBeVisible()

  // A ana entra no mesmo aparelho, sem abrir os Desejos, e a rede cai.
  await entrar(sessao, login)
  await page.goto('./?tela=financas')
  await expect(page.getByRole('navigation', { name: 'Módulos' }).getByRole('button', { name: 'Finanças', exact: true })).toBeVisible()
  await context.setOffline(true)
  await page.goto('./?tela=listas&tipo=desejos')
  // Ela nunca leu os Desejos aqui: não há cópia dela, e a do caio não aparece.
  await expect(page.getByText(/^Não foi possível carregar as listas/)).toBeVisible()
  for (const grupo of ['De ana', 'De caio']) await expect(linhaDaLista(page, grupo)).toHaveCount(0)
  await expect(page.getByText(/vai dar/)).toHaveCount(0)

  // Com a rede ela lê o que o servidor manda a ela: o violão, sem marca.
  await context.setOffline(false)
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await linhaDaLista(page, 'De ana').click()
  await expect(abertosDe(page).getByRole('button', { name: 'violão', exact: true })).toBeVisible()
  await expect(page.getByText(/vai dar/)).toHaveCount(0)

  await esvaziar(sessao, lista)
})
