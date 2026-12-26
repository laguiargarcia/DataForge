import { test, expect, type Page } from '@playwright/test'
import { login } from '../playwright.config'
import { abrirNoMes, irParaParte, mes, semColeta } from './financas'

// Finanças sem rede (df-4x4ht.15, df-4x4ht.16): o teste de navegador do contrato (docs/architecture-v2/mobile-client.md, "Check").
// Roda no projeto que deixa o service worker ligado (playwright.config.ts), e a rede é cortada de verdade, só a da
// página. Sem rede o Chromium escreve cada pedido que falha no console, então aqui só um erro da página reprova o teste.
let erros: string[] = []

test.beforeEach(({ page }) => {
  erros = []
  page.on('pageerror', e => erros.push(e.message))
})

test.afterEach(() => {
  expect(erros).toEqual([])
})

const PARTES = ['Resumo', 'Transações', 'Investimentos', 'Categorias', 'Conferência', 'Extratos', 'Bancos', 'O que mudou']
const conteudo = (page: Page) => page.locator('main').first()

/** O que a parte aberta mostra, depois de chegar tudo o que ela lê: a linha de quando é o dado (src/financas/Avisos.tsx),
 * que não mostra nada enquanto lê, e a parte. */
async function lido(page: Page) {
  await expect(conteudo(page).getByText(/Atualizado em|Ainda sem registro/)).toBeVisible()
  await expect(conteudo(page).getByText('Carregando…')).toHaveCount(0)
  return conteudo(page).innerText()
}

/** O aviso da parte que só lê porque o servidor não responde (src/financas/AvisoDaCopia.tsx). */
const avisoDaCopia = (page: Page) => conteudo(page).getByRole('region', { name: 'Cópia do aparelho' })
const semRedeNoCabecalho = (page: Page) => page.locator('header').filter({ visible: true }).getByText('Sem rede', { exact: true })
const linhas = (texto: string) => texto.split('\n').map(linha => linha.trim()).filter(linha => linha !== '')
// O que a parte só oferece com rede e some da tela sem ela (o que fica desligado segue na tela).
const SO_COM_REDE = ['Adicionar categoria']

const engrenagem = (page: Page) => page.getByRole('button', { name: 'Ajustes', exact: true }).first()
const itemDosAjustes = (page: Page, nome: string) => page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: nome, exact: true })

/** Os meses que a grade do Resumo deixa escolher: os que o servidor disse que existem. */
async function mesesDaGrade(page: Page) {
  if (await mes(page).getAttribute('aria-expanded') !== 'true') await mes(page).click()
  return page.getByRole('group', { name: 'Meses' }).locator('button:enabled').evaluateAll(botoes => botoes.map(b => (b as HTMLButtonElement).value))
}

test('sem rede, cada parte de Finanças já aberta neste aparelho mostra o que leu por último, com o aviso de quando é; um mês do Resumo nunca aberto não tem cópia', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  // Sem a rodada da coleta que a tela pede ao abrir: no fim dela as partes releriam no meio do teste.
  await semColeta(page)
  await abrirNoMes(page, 'Resumo', './?tela=financas')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  const comRede: Record<string, string> = {}
  for (const parte of PARTES) {
    if (parte !== 'Resumo') await irParaParte(page, parte)
    comRede[parte] = await lido(page)
    expect(comRede[parte]).not.toContain('Não foi possível')
  }

  await page.unroute('**/api/financas/coleta')
  await context.setOffline(true)
  await page.reload()
  await expect(semRedeNoCabecalho(page)).toBeVisible()
  for (const parte of PARTES) {
    if (parte !== 'Resumo') await irParaParte(page, parte)
    // O relógio da página está em 15 de junho de 2026 (abrirNoMes): a cópia é desse dia.
    await expect(avisoDaCopia(page), parte).toContainText(/você vê o que este aparelho leu em 15\/06 às \d\d:\d\d\. Mudar, enviar e aplicar pedem rede\./)
    const doAviso = linhas(await avisoDaCopia(page).innerText())
    await expect.poll(async () => linhas(await conteudo(page).innerText()).filter(linha => !doAviso.includes(linha)), { message: parte })
      .toEqual(linhas(comRede[parte]).filter(linha => !SO_COM_REDE.includes(linha)))
  }

  await irParaParte(page, 'Resumo')
  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await expect(page.getByText(/^Não foi possível carregar o resumo/)).toBeVisible()
})

test('sem rede, os meses do Resumo e as bolinhas dos Ajustes são os que o aparelho leu por último', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  await semColeta(page)
  // Uma conexão parada e um intervalo que não fecha, inventados: no finance_demo nenhuma das duas bolinhas acende.
  const eu = (await (await context.request.get('api/eu')).json()).id as string
  await page.route('**/api/financas/bancos', r => r.fulfill({ json: {
    bancos: [{ numero: 1, pessoa_id: eu, banco: 'Banco Fictício', estado: 'sem_atualizar', parado_aceito: false, atualizado_em: '2026-06-01T12:00:00+00:00', contas: [] }],
    atencao: true,
  } }))
  await page.route('**/api/financas/conferencia', r => r.fulfill({ json: {
    intervalos: [{
      account_uuid: 'conta-e2e', de: '2026-06-06T12:00:00.000000+00:00', ate: '2026-06-08T15:30:00.123456+00:00', coletado_em: '2026-06-08', saldo_de: 100,
      saldo_ate: 80, variacao_saldo: -20, soma_lancamentos: -140, n_lancamentos: 2, diferenca: 120, diferenca_acumulada: 120, estado: 'nao_fecha', explicacao: null,
    }],
    suspeitos: [], explicacoes: [],
  } }))
  await abrirNoMes(page, 'Resumo', './?tela=financas')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  await expect.poll(async () => (await mesesDaGrade(page)).length).toBeGreaterThan(1)
  const meses = await mesesDaGrade(page)
  await mes(page).click()
  await engrenagem(page).click()
  await expect(itemDosAjustes(page, 'Bancos')).toHaveAccessibleDescription('Um banco parou de atualizar.')
  await expect(itemDosAjustes(page, 'Conferência')).toHaveAccessibleDescription('A diferença acumulada não fecha.')

  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await context.setOffline(true)
  await page.reload()
  await expect(semRedeNoCabecalho(page)).toBeVisible()
  await expect.poll(() => mesesDaGrade(page)).toEqual(meses)
  await mes(page).click()
  await expect(engrenagem(page)).toHaveAccessibleDescription('Há o que conferir nos Ajustes.')
  await engrenagem(page).click()
  await expect(itemDosAjustes(page, 'Bancos')).toHaveAccessibleDescription('Um banco parou de atualizar.')
  await expect(itemDosAjustes(page, 'Conferência')).toHaveAccessibleDescription('A diferença acumulada não fecha.')
})

// O "Check" do contrato: abrir Finanças, cortar a rede, recarregar, e a tela mostra a cópia com o aviso, o aplicar e as
// edições desligados; volta a rede e eles ligam de novo.
test('sem rede, o aplicar e as edições ficam desligados, com o aviso, e a coleta não é pedida; volta a rede e tudo liga de novo', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  // Uma edição por aplicar, inventada: no finance_demo não há nenhuma, e sem ela o Aplicar não é oferecido.
  const comEdicaoPorAplicar = () => page.route('**/api/financas/edicoes', async rota => {
    const resposta = await rota.fetch()
    return rota.fulfill({ response: resposta, json: { ...await resposta.json(), pendente: true } })
  })
  await semColeta(page)
  await comEdicaoPorAplicar()
  await abrirNoMes(page, 'Resumo', './?tela=financas')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  for (const parte of ['Transações', 'Investimentos', 'Categorias', 'Extratos', 'Bancos']) {
    await irParaParte(page, parte)
    await lido(page)
  }
  const transacoes = page.getByRole('region', { name: 'Transações', exact: true })
  const aplicar = page.getByRole('button', { name: 'Aplicar', exact: true })
  const investimentos = page.getByRole('region', { name: 'Investimentos', exact: true })
  const adicionar = page.getByRole('button', { name: 'Adicionar categoria', exact: true })
  const escolherPdf = page.getByRole('button', { name: 'Escolher PDF', exact: true })
  const conectar = page.getByRole('button', { name: 'Conectar um banco', exact: true })
  await expect(aplicar).toBeVisible()
  await expect(conectar).toBeEnabled()

  const coletas: string[] = []
  page.on('request', pedido => { if (pedido.url().includes('/api/financas/coleta')) coletas.push(pedido.method()) })
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await context.setOffline(true)
  // O app que volta à frente sem rede (o celular destravado) não pede a checagem.
  await expect(semRedeNoCabecalho(page)).toBeVisible()
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await page.reload()
  await expect(semRedeNoCabecalho(page)).toBeVisible()
  await expect(avisoDaCopia(page)).toBeVisible()
  await expect(page.getByText('Há edições não aplicadas')).toBeVisible()
  await expect(aplicar).toHaveCount(0)
  await irParaParte(page, 'Transações')
  await expect(transacoes.getByRole('listitem').first()).toBeVisible()
  await expect(transacoes.getByRole('listitem').getByRole('button')).toHaveCount(0)
  await irParaParte(page, 'Investimentos')
  await expect(investimentos.getByRole('listitem').first()).toBeVisible()
  await expect(investimentos.getByRole('listitem').getByRole('button')).toHaveCount(0)
  await irParaParte(page, 'Categorias')
  await expect(avisoDaCopia(page)).toBeVisible()
  await expect(adicionar).toHaveCount(0)
  await irParaParte(page, 'Extratos')
  await expect(escolherPdf).toBeDisabled()
  await irParaParte(page, 'Bancos')
  await expect(conectar).toBeDisabled()
  expect(coletas).toEqual([])

  // A rede volta, com o app na frente: as partes relêem sozinhas, e a checagem da coleta é pedida.
  await semColeta(page)
  await comEdicaoPorAplicar()
  await context.setOffline(false)
  await expect(conectar).toBeEnabled()
  await expect(avisoDaCopia(page)).toHaveCount(0)
  await expect(semRedeNoCabecalho(page)).toHaveCount(0)
  await expect(aplicar).toBeVisible()
  await expect.poll(() => coletas).toEqual(['POST'])
  await irParaParte(page, 'Extratos')
  await expect(escolherPdf).toBeEnabled()
  await irParaParte(page, 'Categorias')
  await expect(adicionar).toBeVisible()
  await irParaParte(page, 'Transações')
  await expect(transacoes.getByRole('listitem').first().getByRole('button').first()).toBeVisible()
})

// O pedido que fica sem resposta é o que acende o "Sem rede": o que a pessoa tinha aberto fica aberto, com o erro da
// gravação e o que ela digitou; só o que estava fechado deixa de abrir.
test('a rede que cai com uma edição aberta deixa-a aberta, com o erro da gravação e o que a pessoa digitou', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  await semColeta(page)
  await abrirNoMes(page, 'Investimentos', './?tela=financas')
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  const investimentos = page.getByRole('region', { name: 'Investimentos', exact: true })
  const primeiro = investimentos.getByRole('listitem').first()
  await primeiro.getByRole('button').first().click()
  await primeiro.getByLabel('Apelido').fill('Reserva e2e')
  await context.setOffline(true)
  await primeiro.getByRole('button', { name: 'Salvar' }).click()
  await expect(primeiro.getByRole('alert')).toBeVisible()
  await expect(avisoDaCopia(page)).toBeVisible()
  await expect(primeiro.getByLabel('Apelido')).toHaveValue('Reserva e2e')
  await expect(primeiro.getByRole('button', { name: 'Salvar' })).toBeEnabled()
  await expect(investimentos.getByRole('listitem').nth(1).getByRole('button')).toHaveCount(0)

  // A rede volta: a segunda edição, nas Categorias, abre, e cai do mesmo jeito.
  await context.setOffline(false)
  await expect(semRedeNoCabecalho(page)).toHaveCount(0)
  await irParaParte(page, 'Categorias')
  const dicionario = page.getByRole('region', { name: 'Dicionário de categorias' })
  await dicionario.getByRole('button', { name: 'Adicionar categoria' }).click()
  await dicionario.getByLabel('Subcategoria').fill('Subcat sem rede')
  await dicionario.getByLabel('Categoria', { exact: true }).fill('Grupo sem rede')
  await dicionario.getByLabel('Tipo').selectOption({ index: 1 })
  await context.setOffline(true)
  await dicionario.getByRole('button', { name: 'Salvar' }).click()
  await expect(dicionario.getByRole('alert')).toBeVisible()
  await expect(avisoDaCopia(page)).toBeVisible()
  await expect(dicionario.getByLabel('Subcategoria')).toHaveValue('Subcat sem rede')
  await expect(dicionario.getByRole('listitem').first()).toBeVisible()
  await expect(dicionario.getByRole('listitem').getByRole('button')).toHaveCount(0)
})

// Uma rota que quebra sem dizer o motivo conta como sem resposta (src/pedido.ts): respondida antes das outras, acende
// o "Sem rede", e a resposta seguinte o apaga. Sem o mínimo entre duas voltas (src/financas/leitura.ts::ENTRE_VOLTAS),
// cada volta faria a tela reler tudo e pedir a coleta de novo, sem parar.
test('uma rota de Finanças que quebra a cada pedido não faz a tela reler nem pedir a coleta sem parar', async ({ page, context }) => {
  expect((await context.request.post('api/entrar', { data: login })).status()).toBe(204)
  const depois = () => new Promise(pronto => { setTimeout(pronto, 150) })
  await page.route('**/api/financas/**', async rota => { await depois(); await rota.fallback() })
  await page.route('**/api/financas/coleta', async rota => { await depois(); await rota.fulfill({ status: 202, json: { run_id: null, motivo: 'recente' } }) })
  await page.route('**/api/financas/avisos', rota => rota.fulfill({ status: 500, body: '' }))
  const pedidos: Record<string, number> = {}
  page.on('request', pedido => {
    const rota = `${pedido.method()} ${new URL(pedido.url()).pathname.split('/api/financas/')[1]}`
    if (!rota.endsWith('undefined')) pedidos[rota] = (pedidos[rota] ?? 0) + 1
  })
  await abrirNoMes(page, 'Transações', './?tela=financas')
  await expect(page.getByRole('region', { name: 'Transações', exact: true }).getByRole('listitem').first()).toBeVisible()
  await expect.poll(() => pedidos['GET avisos']).toBeGreaterThanOrEqual(2)   // a volta que conta fez reler uma vez
  await page.waitForTimeout(2000)
  expect(Object.entries(pedidos).filter(([, vezes]) => vezes > 3)).toEqual([])
  expect(pedidos['POST coleta']).toBeLessThanOrEqual(2)
})
