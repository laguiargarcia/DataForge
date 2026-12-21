import { test, expect, type BrowserContext, type Page } from '@playwright/test'
import { login, soLista } from '../playwright.config'
import { abrirParte, semColeta } from './financas'

// A parte Bancos dos Ajustes (df-qrc49.9). O finance_demo não tem nenhum banco conectado: estes testes dão à tela as
// conexões que o servidor listaria, com bancos e contas inventados, e o servidor de mentira guarda o que ela manda.
// O Conectar um banco (df-qrc49.10) é visto pela volta do login no celular, que não passa pelo Connect: o Connect
// de mentira está em src/financas/ConectarBanco.test.tsx. De quem é cada conta (df-qrc49.11) é visto com as rotas de
// verdade: as contas do finance_demo, que nenhum banco trouxe e o esqueleto entrega à pessoa do login, que é admin.

let problemas: string[] = []
test.beforeEach(async ({ page }) => {
  problemas = []
  expect((await page.context().request.post('api/entrar', { data: login })).status()).toBe(204)
  page.on('console', m => { if (m.type() === 'error') problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
})
test.afterEach(() => { expect(problemas).toEqual([]) })

const DIA = 86_400_000
type Banco = { numero: number; pessoa_id: string; banco: string | null; estado: string; parado_aceito: boolean; atualizado_em: string | null; link?: boolean; contas: unknown[] }

/** Um servidor de bancos que marca, desconecta e guarda o link como o de verdade; devolve os pedidos de escrita que recebeu. */
async function servidorDeBancos(page: Page, bancos: Banco[], eu: string) {
  const pedidos: string[] = []
  await page.route('**/api/financas/bancos', r => r.fulfill({
    json: { bancos, atencao: bancos.some(b => b.pessoa_id === eu && ['sem_atualizar', 'reconectar'].includes(b.estado)) },
  }))
  await page.route('**/api/financas/bancos/**', r => {
    const pedido = r.request()
    const caminho = new URL(pedido.url()).pathname.replace(/^.*\/api\/financas\//, '')
    pedidos.push(`${pedido.method()} ${caminho} ${pedido.postData() ?? ''}`.trim())
    const banco = bancos.find(b => b.numero === Number(caminho.split('/')[1]))!
    if (pedido.method() === 'DELETE') bancos.splice(bancos.indexOf(banco), 1)
    else if (caminho.endsWith('/conexao')) banco.link = pedido.postDataJSON().link !== null
    else {
      banco.parado_aceito = pedido.postDataJSON().parado
      banco.estado = banco.parado_aceito ? 'parado' : 'sem_atualizar'
    }
    return r.fulfill({ status: 204 })
  })
  return pedidos
}

const engrenagem = (page: Page) => page.getByRole('button', { name: 'Ajustes', exact: true }).first()
const itemBancos = (page: Page) => page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: 'Bancos', exact: true })

test('nos Bancos, a conexão parada acende a bolinha, o Sei que está parado a apaga, e o Desconectar pede o segundo toque', async ({ page }) => {
  const eu = (await (await page.request.get('api/eu')).json()).id as string
  const pessoas = (await (await page.request.get('api/pessoas')).json()).pessoas as { id: string; nome: string }[]
  const outra = pessoas.find(p => p.nome === soLista.nome)!.id
  const pedidos = await servidorDeBancos(page, [
    { numero: 1, pessoa_id: eu, banco: 'Banco Fictício', estado: 'sem_atualizar', parado_aceito: false,
      atualizado_em: new Date(Date.now() - 9 * DIA - 3_600_000).toISOString(),
      contas: [{ account_uuid: 'c-1', nome: 'Conta Corrente Fictícia', pessoa_id: eu }, { account_uuid: 'c-2', nome: 'Cartão Fictício', pessoa_id: eu }] },
    { numero: 2, pessoa_id: outra, banco: 'Banco de Mentira', estado: 'atualizado', parado_aceito: false,
      atualizado_em: new Date(Date.now() - 3_600_000).toISOString(), contas: [{ account_uuid: 'c-3', nome: 'Conta de Mentira', pessoa_id: outra }] },
  ], eu)

  // A bolinha: na engrenagem e no item dos Ajustes, cada uma com o que quer dizer.
  await page.goto('')
  await expect(engrenagem(page)).toHaveAccessibleDescription('Há o que conferir nos Ajustes.')
  await engrenagem(page).click()
  await expect(itemBancos(page)).toHaveAccessibleDescription('Um banco parou de atualizar.')
  await itemBancos(page).click()
  await expect(page.getByRole('heading', { name: 'Bancos', exact: true })).toBeVisible()

  const cartoes = page.getByRole('list', { name: 'Bancos conectados' }).locator('> li')
  await expect(cartoes).toHaveCount(2)
  const meu = cartoes.nth(0)
  await expect(meu.getByRole('heading', { name: 'Banco Fictício' })).toBeVisible()
  await expect(meu).toContainText('Parado há 9 dias')
  await expect(meu.getByRole('list', { name: 'Contas de Banco Fictício' }).locator('li > span')).toHaveText(['Conta Corrente Fictícia', 'Cartão Fictício'])
  // A de outra pessoa, que o admin vê: de quem é, sem nada para mexer além do dono de cada conta.
  const dela = cartoes.nth(1)
  await expect(dela).toContainText(`De ${soLista.nome}`)
  await expect(dela).toContainText('Atualizado')
  await expect(dela.getByRole('switch')).toHaveCount(0)
  await expect(dela.getByRole('button')).toHaveCount(0)
  await expect(dela.getByRole('combobox', { name: 'De quem é Conta de Mentira' }).locator('option:checked')).toHaveText(soLista.nome)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  await meu.getByRole('switch', { name: 'Sei que está parado' }).click()   // marcado só depois que o servidor responde
  await expect(meu.getByRole('switch')).toBeChecked()
  expect(pedidos).toEqual(['PUT bancos/1/parado {"parado":true}'])
  await page.getByRole('button', { name: 'Voltar para os ajustes' }).click()
  await expect(itemBancos(page)).toHaveAccessibleDescription('')
  await itemBancos(page).click()

  await cartoes.nth(0).getByRole('button', { name: 'Desconectar', exact: true }).click()
  await expect(cartoes.nth(0).getByRole('button', { name: 'Desconectar?', exact: true })).toBeVisible()
  expect(pedidos).toHaveLength(1)   // um toque só não desconecta
  await cartoes.nth(0).getByRole('button', { name: 'Desconectar?', exact: true }).click()
  await expect(cartoes).toHaveCount(1)
  await expect(cartoes.nth(0)).toContainText('Banco de Mentira')
  expect(pedidos[1]).toBe('DELETE bancos/1')
})

test('nos Bancos, o link do Meu Pluggy é colado uma vez, e o Atualizar agora abre o banco em outra aba e espera o dado novo', async ({ page }) => {
  const eu = (await (await page.request.get('api/eu')).json()).id as string
  const pedidos = await servidorDeBancos(page, [
    { numero: 1, pessoa_id: eu, banco: 'Banco Fictício', estado: 'atualizado', parado_aceito: false, link: false,
      atualizado_em: new Date(Date.now() - 3_600_000).toISOString(), contas: [] },
  ], eu)
  await page.route('**/api/financas/coleta', r => r.fulfill({ status: 202, json: { run_id: null, motivo: 'ocupado' } }))
  // O atalho abre outra aba, que as rotas da página não alcançam: a de mentira é do contexto, para a aba não sair para a internet.
  await page.context().route('**/api/financas/bancos/*/pluggy', r => r.fulfill({ contentType: 'text/html', body: '<title>Meu Pluggy de mentira</title>' }))
  await abrirParte(page, 'Bancos')
  const cartao = page.getByRole('list', { name: 'Bancos conectados' }).locator('> li')

  const LINK = 'https://passport.pluggy.ai/connections/bbbbbbbb-0000-4000-8000-000000000001'   // inventado
  await cartao.getByRole('button', { name: 'Colar o link do Meu Pluggy' }).click()
  await cartao.getByLabel('Link deste banco no Meu Pluggy').fill(LINK)
  await cartao.getByRole('button', { name: 'Guardar' }).click()
  await expect(cartao.getByRole('button', { name: 'Trocar o link do Meu Pluggy' })).toBeVisible()
  expect(pedidos).toEqual([`PUT bancos/1/conexao {"link":"${LINK}"}`])

  const outraAba = page.waitForEvent('popup')
  await cartao.getByRole('link', { name: 'Atualizar agora' }).click()
  const aba = await outraAba
  await expect(aba).toHaveTitle('Meu Pluggy de mentira')
  expect(new URL(aba.url()).pathname).toMatch(/\/api\/financas\/bancos\/1\/pluggy$/)
  await expect(cartao.getByText('Esperando o banco atualizar…', { exact: true })).toBeVisible()
  await aba.close()
})

test('nos Bancos, sem nenhuma conexão a parte diz só isso e nada pede atenção', async ({ page }) => {
  await servidorDeBancos(page, [], 'ninguém')
  await abrirParte(page, 'Bancos')
  await expect(page.getByText('Nenhum banco conectado.', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Voltar para os ajustes' }).click()
  await expect(itemBancos(page)).toHaveAccessibleDescription('')
})

test('na volta do login do banco no celular, a tela abre nos Bancos, guarda a conexão, segue a coleta e mostra o banco', async ({ page }) => {
  const eu = (await (await page.request.get('api/eu')).json()).id as string
  const ITEM = 'aaaaaaaa-0000-4000-8000-000000000001'   // inventado
  const bancos: Banco[] = []
  const pedidos = await servidorDeBancos(page, bancos, eu)
  await semColeta(page)   // o único status da tela é o do banco que se conecta
  let acabar = () => undefined as void
  const coleta = new Promise<void>(r => { acabar = r })
  // O registro: o servidor guarda o banco (ainda sem dado) e pede a coleta; a rodada acaba quando o teste mandar.
  await page.route('**/api/financas/bancos', async r => {
    if (r.request().method() !== 'POST') return r.fallback()
    pedidos.push(`POST bancos ${r.request().postData()}`)
    bancos.push({ numero: 1, pessoa_id: eu, banco: null, estado: 'esperando', parado_aceito: false, atualizado_em: null, contas: [] })
    return r.fulfill({ json: { numero: 1, trocou: false, coleta: { run_id: 'r1' } } })
  })
  await page.route('**/api/financas/aplicar/r1**', async r => {
    await coleta
    Object.assign(bancos[0], { banco: 'Banco Fictício', estado: 'atualizado', atualizado_em: new Date().toISOString(),
      contas: [{ account_uuid: 'c-1', nome: 'Conta Corrente Fictícia', pessoa_id: eu }] })
    return r.fulfill({ json: { run_id: 'r1', state: 'success', finished_at: new Date().toISOString() } })
  })

  await page.goto(`?itemId=${ITEM}`)
  await expect(page.getByRole('heading', { name: 'Bancos', exact: true })).toBeVisible()
  await expect(page.getByRole('status')).toHaveText('Banco conectado. Buscando os dados…')
  expect(pedidos).toEqual([`POST bancos {"item_id":"${ITEM}"}`])
  expect(page.url()).not.toContain('itemId')
  const cartao = page.getByRole('list', { name: 'Bancos conectados' }).locator('> li')
  await expect(cartao).toContainText('Banco novo')
  await expect(page.getByRole('button', { name: 'Conectar um banco' })).toBeDisabled()

  acabar()
  await expect(page.getByRole('status')).toHaveText('Banco conectado.')
  await expect(cartao.getByRole('heading', { name: 'Banco Fictício' })).toBeVisible()
  await expect(cartao).toContainText('Conta Corrente Fictícia')
  await expect(page.getByRole('button', { name: 'Conectar um banco' })).toBeEnabled()
  await expect(page.locator('body')).not.toContainText(ITEM)
})

const soltas = (page: Page) => page.getByRole('region', { name: 'Contas sem banco' }).getByRole('listitem')
const pendente = (page: Page) => page.getByText('Há trocas de dono não aplicadas.', { exact: true })
// Aplica as edições pela rota de verdade e espera a execução acabar: nada fica pendente para a ana.
async function aplicar(contexto: BrowserContext) {
  const pedido = await contexto.request.post('api/financas/aplicar')
  expect(pedido.status()).toBe(202)
  const { run_id } = await pedido.json()
  await expect.poll(async () => (await (await contexto.request.get(`api/financas/aplicar/${run_id}?esperar=30`)).json()).state,
    { timeout: 120_000 }).toBe('success')
  expect((await (await contexto.request.get('api/financas/edicoes')).json()).pendente).toBe(false)
}

test('nos Bancos, o admin tira o dono de uma conta sem banco, marca outro, e o aviso de troca não aplicada segue ao reabrir até o aplicar', async ({ page }) => {
  await servidorDeBancos(page, [], 'ninguém')
  const marcas: string[] = []
  page.on('request', r => { if (r.method() === 'PUT') marcas.push(`PUT ${new URL(r.url()).pathname}`) })
  await abrirParte(page, 'Bancos')
  const dono = soltas(page).first().getByRole('combobox')
  await expect(dono.locator('option:checked')).toHaveText(login.nome)
  await expect(pendente(page)).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  await dono.selectOption({ label: 'Sem dono' })
  await expect(pendente(page)).toBeVisible()
  await expect(dono).toHaveValue('')
  await dono.selectOption({ label: soLista.nome })
  await expect(dono.locator('option:checked')).toHaveText(soLista.nome)
  await expect(dono).toBeEnabled()   // o PUT respondeu e a lista foi relida: o seletor fica travado até lá
  // Relido do servidor: a marca ficou gravada, e o aviso vem da rota, não do toque.
  await abrirParte(page, 'Bancos')
  await expect(soltas(page).first().getByRole('combobox').locator('option:checked')).toHaveText(soLista.nome)
  await expect(pendente(page)).toBeVisible()

  // Devolve a conta ao admin, para os outros testes acharem o esqueleto como estava, e aplica: o aviso some quando
  // o dono marcado e o publicado voltam a ser iguais.
  await soltas(page).first().getByRole('combobox').selectOption({ label: login.nome })
  await expect(soltas(page).first().getByRole('combobox').locator('option:checked')).toHaveText(login.nome)
  await expect(soltas(page).first().getByRole('combobox')).toBeEnabled()
  // A conta vai no corpo do PUT, nunca no caminho, que o log de acesso guarda.
  expect(marcas).toEqual(new Array(3).fill('PUT /api/admin/contas'))
  await aplicar(page.context())
  await abrirParte(page, 'Bancos')
  await expect(soltas(page).first()).toBeVisible()
  await expect(pendente(page)).toHaveCount(0)
})

test('nos Bancos, numa tela grande o dono fica ao lado da conta', async ({ page }) => {
  await servidorDeBancos(page, [], 'ninguém')
  await page.setViewportSize({ width: 1280, height: 800 })
  await abrirParte(page, 'Bancos')
  const linha = soltas(page).first()
  await expect(linha).toBeVisible()
  const nome = await linha.locator('span').first().boundingBox()
  const dono = await linha.getByRole('combobox').boundingBox()
  expect(dono!.x).toBeGreaterThan(nome!.x + nome!.width - 1)
  expect(Math.abs(dono!.y - nome!.y)).toBeLessThan(dono!.height)
})
