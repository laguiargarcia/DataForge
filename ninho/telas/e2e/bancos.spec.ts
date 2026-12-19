import { test, expect, type Page } from '@playwright/test'
import { login, soLista } from '../playwright.config'
import { abrirParte } from './financas'

// A parte Bancos dos Ajustes (df-qrc49.9). O finance_demo não tem nenhum banco conectado: estes testes dão à tela as
// conexões que o servidor listaria, com bancos e contas inventados, e o servidor de mentira guarda o que ela manda.
// O Conectar um banco (df-qrc49.10) é visto pela volta do login no celular, que não passa pelo Connect: o Connect
// de mentira está em src/financas/ConectarBanco.test.tsx.

let problemas: string[] = []
test.beforeEach(async ({ page }) => {
  problemas = []
  expect((await page.context().request.post('api/entrar', { data: login })).status()).toBe(204)
  page.on('console', m => { if (m.type() === 'error') problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
})
test.afterEach(() => { expect(problemas).toEqual([]) })

const DIA = 86_400_000
type Banco = { numero: number; pessoa_id: string; banco: string | null; estado: string; parado_aceito: boolean; atualizado_em: string | null; contas: unknown[] }

/** Um servidor de bancos que marca e desconecta como o de verdade; devolve os pedidos de escrita que recebeu. */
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
  await expect(meu.getByRole('list', { name: 'Contas de Banco Fictício' }).getByRole('listitem')).toHaveText(['Conta Corrente Fictícia', 'Cartão Fictício'])
  // A de outra pessoa, que o admin vê: de quem é, sem nada para mexer.
  const dela = cartoes.nth(1)
  await expect(dela).toContainText(`De ${soLista.nome}`)
  await expect(dela).toContainText('Atualizado')
  await expect(dela.getByRole('switch')).toHaveCount(0)
  await expect(dela.getByRole('button')).toHaveCount(0)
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
