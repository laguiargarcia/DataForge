import { test, expect, type APIRequestContext, type Page } from '@playwright/test'
import { login, soDesejos } from '../playwright.config'

// Desejos sem rede (df-4x4ht.13, df-4x4ht.14): o teste de navegador do contrato (docs/architecture-v2/mobile-client.md, "Check").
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

type ListaNoServidor = { id: string; nome: string; dono: string | null; escondida_de: string | null; arquivada: boolean }
const listasNoServidor = async (sessao: APIRequestContext) =>
  ((await (await sessao.get('api/desejos/listas')).json()) as { listas: ListaNoServidor[] }).listas

// As listas que o teste do índice cria, com os desejos delas: os outros specs usam o mesmo servidor, e o CI repete um
// caso no mesmo banco.
async function semAsListas(sessao: APIRequestContext, nomes: readonly string[]) {
  for (const { id } of (await listasNoServidor(sessao)).filter(l => nomes.includes(l.nome))) {
    await esvaziar(sessao, id)
    expect((await sessao.delete(`api/desejos/listas/${id}`)).status()).toBe(204)
  }
}

test('sem rede, o índice de Desejos cria uma lista escondida de uma pessoa, que abre e recebe um desejo, e arquiva outra; a página reaberta sem rede mostra tudo, e com a rede o servidor recebe e a pessoa de quem ela se esconde não a vê', async ({ page, context, browser, baseURL }) => {
  const ana = context.request
  const idDaAna = await entrar(ana, login)
  await semAsListas(ana, ['Viagens', 'Filmes'])
  expect((await ana.post('api/desejos/listas', { data: { nome: 'Viagens', icone: '🎁', cor: '#addcaa', dono: idDaAna } })).status()).toBe(201)
  const daAna = page.getByRole('region', { name: 'De ana', exact: true })
  const filmes = daAna.getByRole('button', { name: 'Filmes', exact: true })
  const viagens = daAna.getByRole('button', { name: 'Viagens', exact: true })

  await page.goto('./?tela=listas&tipo=desejos')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  await expect(viagens).toBeVisible()

  await context.setOffline(true)
  // Uma lista é arquivada pelo índice: segurar o dedo nela abre a edição. As arquivadas ficam recolhidas no fim:
  // abertas, ela está lá, com a dona no nome.
  await viagens.hover()
  await page.mouse.down()
  const edicao = page.getByRole('form', { name: 'Editar Viagens' })
  await expect(edicao).toBeVisible()
  await page.mouse.up()
  await edicao.getByRole('button', { name: 'Arquivar' }).click()
  await expect(viagens).toHaveCount(0)
  const arquivadas = page.getByText(/^Arquivadas \(\d+\)$/)
  const arquivada = page.getByRole('list', { name: 'Arquivadas', exact: true }).getByRole('button', { name: 'Viagens · ana', exact: true })
  await arquivadas.click()
  await expect(arquivada).toBeVisible()
  // A lista nova, da ana e escondida do caio, abre e recebe um desejo.
  await page.getByRole('button', { name: '+ Nova lista' }).click()
  const nova = page.getByRole('form', { name: 'Nova lista' })
  await nova.getByRole('textbox', { name: 'Nome da lista' }).fill('Filmes')
  await nova.getByRole('combobox', { name: 'Escondida de' }).selectOption({ label: 'caio' })
  await nova.getByRole('button', { name: 'Criar lista' }).click()
  await expect(nova).toHaveCount(0)
  await filmes.click()
  await expect(page.getByRole('heading', { name: 'Filmes', exact: true })).toBeVisible()
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('Amélie')
  await campo.press('Enter')
  const amelie = abertosDe(page).getByRole('button', { name: 'Amélie', exact: true })
  await expect(amelie).toBeVisible()
  // O índice a que a tela volta lê da cópia: a lista nova já conta o desejo dela.
  await page.getByRole('button', { name: 'Voltar para as listas' }).click()
  const comUmDesejo = /^sem caio\s*1 em aberto$/
  await expect(filmes).toHaveAccessibleDescription(comUmDesejo)
  const cabecalho = page.locator('header').filter({ visible: true })
  await expect(cabecalho.getByText('3 a enviar', { exact: true })).toBeVisible()

  // A página reaberta com a rede ainda cortada mostra tudo, da cópia; o servidor ainda não sabe de nada.
  await page.reload()
  await expect(filmes).toHaveAccessibleDescription(comUmDesejo)
  await expect(viagens).toHaveCount(0)
  await arquivadas.click()
  await expect(arquivada).toBeVisible()
  await expect(cabecalho.getByText('3 a enviar', { exact: true })).toBeVisible()
  await filmes.click()
  await expect(amelie).toBeVisible()
  const doTeste = async (sessao: APIRequestContext) =>
    (await listasNoServidor(sessao)).filter(l => ['Viagens', 'Filmes'].includes(l.nome)).map(l => [l.nome, l.dono, l.escondida_de, l.arquivada])
  expect(await doTeste(ana)).toEqual([['Viagens', idDaAna, null, false]])

  // A rede volta: a fila sai em ordem. O servidor fica com a lista nova, do dono e escondida de quem a ana escolheu,
  // com o desejo dela, e com a outra arquivada; o caio não vê a escondida.
  const outra = await browser.newContext({ baseURL })
  const caio = outra.request
  const idDoCaio = await entrar(caio, soDesejos)
  await context.setOffline(false)
  await expect.poll(() => doTeste(ana)).toEqual([['Viagens', idDaAna, null, true], ['Filmes', idDaAna, idDoCaio, false]])
  const idDeFilmes = (await listasNoServidor(ana)).find(l => l.nome === 'Filmes')!.id
  await expect.poll(async () => (await desejosDa(ana, idDeFilmes)).map(d => d.titulo)).toEqual(['Amélie'])
  expect(await doTeste(caio)).toEqual([['Viagens', idDaAna, null, true]])
  await outra.close()
  await expect(cabecalho.getByText(/a enviar$/)).toHaveCount(0)
  await expect(page.getByText(/^Não foi feito: /)).toHaveCount(0)

  await semAsListas(ana, ['Viagens', 'Filmes'])
})
