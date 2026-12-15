import { test, expect, type BrowserContext, type Page } from '@playwright/test'
import { login, soAgenda, soLista } from '../playwright.config'
import { abrirNoMes, mes, MES } from './financas'

// "De quem" nas Finanças (df-8x0m.23.6.8.10): o admin (a pessoa do login, no esqueleto) escolhe, nos Ajustes
// (df-hncv6), de quem são os dados que a tela mostra. No esqueleto as contas do finance_demo são da ana; o beto não tem nenhuma.
// A escolha vale para todas as partes, fica no endereço (?pessoa=), e com outra pessoa a tela só lê.

async function entrar(contexto: BrowserContext, quem: { nome: string }) {
  const r = await contexto.request.post('api/entrar', { data: quem })
  expect(r.status()).toBe(204)
}

let problemas: string[] = []

function vigiar(page: Page) {
  page.on('console', m => { if (m.type() === 'error') problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
}

/** Cada pedido a /api/financas que a página faz, como "MÉTODO caminho?busca". */
function pedidos(page: Page): string[] {
  const feitos: string[] = []
  page.on('request', r => {
    const u = new URL(r.url())
    if (u.pathname.startsWith('/api/financas/')) feitos.push(`${r.method()} ${u.pathname}${u.search}`)
  })
  return feitos
}

test.beforeEach(() => { problemas = [] })
test.afterEach(() => { expect(problemas).toEqual([]) })

const deQuem = (page: Page) => page.getByRole('combobox', { name: /^Ver as finanças de/ })
const transacoesNaTela = (page: Page) => page.getByRole('region', { name: 'Transações', exact: true })
const linhas = (page: Page) => transacoesNaTela(page).getByRole('listitem')
const parte = (page: Page, nome: string) => page.getByRole('navigation', { name: 'Partes de Finanças' }).getByRole('button', { name: nome })
const abrirAjustes = (page: Page) => page.getByRole('button', { name: 'Ajustes', exact: true }).first().click()
const fecharAjustes = (page: Page) => page.getByRole('button', { name: 'Voltar', exact: true }).click()
// As partes de pouco uso abrem pelos Ajustes (df-kzeez); a escolha do De quem fica. Numa delas não há engrenagem
// (df-fjyxz): o "‹ Ajustes" leva a eles.
async function pelosAjustes(page: Page, nome: string) {
  const voltar = page.getByRole('button', { name: 'Voltar para os ajustes' })
  if (await voltar.count()) await voltar.click()
  else await abrirAjustes(page)
  await page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: nome, exact: true }).click()
}
/** Escolhe a pessoa nos Ajustes e volta à tela. */
async function escolher(page: Page, rotulo: string) {
  await abrirAjustes(page)
  await deQuem(page).selectOption({ label: rotulo })
  await fecharAjustes(page)
}
/** A escolha que os Ajustes mostram, e de volta à tela. */
async function escolhido(page: Page, valor: string) {
  await abrirAjustes(page)
  await expect(deQuem(page)).toHaveValue(valor)
  await fecharAjustes(page)
}
const paraAsSuas = (page: Page) => page.getByRole('button', { name: 'Voltar para as suas' })
const SO_LEITURA = /^Você está vendo as finanças de beto, só para ler/

async function idDe(page: Page, nome: string): Promise<string> {
  const { pessoas } = await (await page.request.get('api/pessoas')).json() as { pessoas: { id: string; nome: string }[] }
  return pessoas.find(p => p.nome === nome)!.id
}

test('o admin troca a pessoa: as Transações e o Resumo passam a ser os dela, a escolha fica ao recarregar, e volta a ele', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  const beto = await idDe(page, soLista.nome)
  await abrirNoMes(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  // Na tela de Finanças não há seletor nem cartão: a escolha fica nos Ajustes.
  await expect(deQuem(page)).toHaveCount(0)
  await expect(page.getByText(SO_LEITURA)).toHaveCount(0)
  await expect(paraAsSuas(page)).toHaveCount(0)
  await abrirAjustes(page)
  await expect(deQuem(page)).toHaveValue('')
  await expect(deQuem(page).locator('option')).toHaveText([`${login.nome} (você)`, soLista.nome, 'caio', soAgenda.nome, 'Sem dono'])
  await fecharAjustes(page)

  const feitos = pedidos(page)
  await escolher(page, soLista.nome)
  await expect(page).toHaveURL(new RegExp(`[?&]pessoa=${beto}(&|$)`))
  await expect(page.getByText(SO_LEITURA)).toBeVisible()
  // O beto não tem conta: a lista dele é vazia, e nada da ana fica na tela.
  await expect(page.getByText('Nenhuma transação ainda.', { exact: true })).toBeVisible()
  await expect(linhas(page)).toHaveCount(0)
  await parte(page, 'Resumo').click()
  await expect(page.getByText('Nada saiu neste mês.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Totais do mês' }).getByText('Sobrou este mês')).toBeVisible()
  // As leituras da pessoa levam o id dela; nenhuma vai sem.
  const comPessoa = (caminho: string) => feitos.filter(f => f.startsWith(`GET /api/financas/${caminho}`))
  for (const caminho of ['transacoes', 'meses', 'edicoes', 'resumo']) {
    expect(comPessoa(caminho).length, caminho).toBeGreaterThan(0)
    expect(comPessoa(caminho).every(f => f.includes(`pessoa=${beto}`)), caminho).toBe(true)
  }
  const doServidor = await (await page.request.get(`api/financas/resumo?mes=${MES}&pessoa=${beto}`)).json()
  expect(doServidor.categorias).toEqual([])

  // Recarregar mantém a escolha: ela está no endereço.
  await page.reload()
  await expect(page.getByText(SO_LEITURA)).toBeVisible()
  await expect(page.getByText('Nada saiu neste mês.')).toBeVisible()
  await escolhido(page, beto)

  // De volta a ele, pelo botão do cartão: sem ?pessoa= no endereço, e os dados dele de novo.
  await paraAsSuas(page).click()
  await expect(page).not.toHaveURL(/[?&]pessoa=/)
  await expect(page.getByText(SO_LEITURA)).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Para onde foi' }).getByRole('button').first()).toBeVisible()
  await parte(page, 'Transações').click()
  await expect(linhas(page).first()).toBeVisible()
})

test('sair leva a escolha embora: quem entra depois no mesmo aparelho vê os próprios dados', async ({ page }) => {
  await entrar(page.context(), login)
  // O 401 de depois do Trocar de pessoa é como a tela sabe que ninguém entrou, e o Chromium o escreve no console.
  page.on('console', m => { if (m.type() === 'error' && !m.text().includes('401')) problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
  await abrirNoMes(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  await escolher(page, soLista.nome)
  await expect(page.getByText(SO_LEITURA)).toBeVisible()
  await abrirAjustes(page)
  const conta = page.getByRole('region', { name: 'Conta' })
  await conta.getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
  await conta.getByRole('button', { name: 'Trocar?', exact: true }).click()
  // Sem recarregar a página: a escolha que a casca guardava não pode valer para a sessão seguinte.
  await page.getByRole('region', { name: 'Quem é você?' }).getByRole('button', { name: login.nome, exact: true }).click()
  // A tela abre no Resumo do mês de hoje, que o relógio do teste põe no mês do dado de demonstração.
  await expect(mes(page)).toHaveAttribute('value', MES)
  await parte(page, 'Transações').click()
  await expect(linhas(page).first()).toBeVisible()
  await expect(page.getByText(SO_LEITURA)).toHaveCount(0)
  await expect(page).not.toHaveURL(/[?&]pessoa=/)
  await escolhido(page, '')
})

test('as contas sem dono: o admin as escolhe, a tela diz que só lê e não pede o que elas não têm', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  const feitos = pedidos(page)
  await abrirNoMes(page, 'Resumo', '?pessoa=sem-dono')
  await pelosAjustes(page, 'Categorias')
  await expect(page.getByText('Você está vendo as contas sem dono, só para ler')).toBeVisible()
  await expect(page.getByText('As contas sem dono não têm categorias nem regras')).toBeVisible()
  // Categorias é dos Ajustes (df-kzeez): o voltar dela leva a eles, e o deles ao Resumo; a escolha fica.
  await page.getByRole('button', { name: 'Voltar para os ajustes' }).click()
  await expect(deQuem(page)).toHaveValue('sem-dono')
  await fecharAjustes(page)
  await expect(page.getByText('Você está vendo as contas sem dono, só para ler')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await parte(page, 'Transações').click()
  await expect(page.getByText('Nenhuma transação ainda.', { exact: true })).toBeVisible()
  // As linhas sem dono não têm edições (o servidor diria 422): a tela nem pede.
  expect(feitos.filter(f => f.startsWith('GET /api/financas/edicoes'))).toEqual([])
  expect(feitos.filter(f => f.startsWith('GET /api/financas/transacoes')).every(f => f.includes('pessoa=sem-dono'))).toBe(true)
})

test('um endereço com uma pessoa que a casa não tem volta para os dados do admin', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  await abrirNoMes(page, 'Transações', '?pessoa=id-que-ninguem-tem')
  await expect(linhas(page).first()).toBeVisible()
  await expect(page).not.toHaveURL(/[?&]pessoa=/)
  await escolhido(page, '')
})

test('com outra pessoa escolhida nenhum controle de escrita é oferecido, e a tela diz por quê', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  const beto = await idDe(page, soLista.nome)
  // O beto não tem dados no esqueleto: as leituras dele (só as que levam ?pessoa=<beto>) devolvem dados falsos,
  // pendências incluídas, que as da ana não têm: o que aparece na tela prova que cada parte pediu as dele.
  const daAna = async (caminho: string) => (await page.request.get(`api/financas/${caminho}`)).json()
  const [primeira, ...outras] = (await daAna('transacoes')).transacoes
  const transacoes = { transacoes: [{ ...primeira, description_normalized: 'COMPRA FALSA DO BETO' }, ...outras] }
  const edicoes = { ...await daAna('edicoes'), pendente: true, regras: [{ padrao: 'PADRAO FALSO', subcategoria: 'Mercado' }] }
  const investimentos = {
    holdings: [{ holding_uuid: 'holding-falso', nome: 'Tesouro Falso do Beto', apelido: null, instituicao: 'Banco Falso',
      subtipo: null, vencimento: null, valor: 10 }],
    investido: 10,
  }
  const intervalo = (conta: string, ate: string) => ({
    account_uuid: conta, de: '2026-06-01T12:00:00+00:00', ate, coletado_em: null,
    saldo_de: 100, saldo_ate: 90, variacao_saldo: -10, soma_lancamentos: -5, n_lancamentos: 1, diferenca: -5,
    diferenca_acumulada: -5, estado: 'nao_fecha', explicacao: null,
  })
  const conferencia = {
    intervalos: [intervalo('conta-falsa', '2026-06-08T12:00:00+00:00'), intervalo('conta-marcada', '2026-06-09T12:00:00+00:00')],
    suspeitos: [],
    explicacoes: [{ conta: 'conta-marcada', ate: '2026-06-09T12:00:00+00:00', diferenca: -5, motivo: 'Tarifa falsa' }],
  }
  // Um aplicar do admin, guardado no aparelho, que falhou: na tela do beto ele não é seguido nem mostrado.
  await page.addInitScript(() => localStorage.setItem('ninho.aplicar.run_id', 'run-falso-do-admin'))
  let andamentos = 0
  await page.route('**/api/financas/aplicar/**', r => {
    andamentos += 1
    return r.fulfill({ json: { run_id: 'run-falso-do-admin', state: 'failed', finished_at: '2026-06-30T12:00:00+00:00', failed_task: 'classify' } })
  })
  const servidas: Record<string, unknown> = { transacoes, edicoes, investimentos, conferencia }
  await page.route(`**/api/financas/*pessoa=${beto}*`, r => {
    const caminho = new URL(r.request().url()).pathname.split('/').pop()!
    return caminho in servidas ? r.fulfill({ json: servidas[caminho] }) : r.continue()
  })
  const feitos = pedidos(page)
  await abrirNoMes(page, 'Transações', `?pessoa=${beto}`)
  await expect(page.getByText(SO_LEITURA)).toBeVisible()

  // Transações: as linhas dela não abrem, a pendência dela não oferece o Aplicar, e o aplicar do admin não aparece.
  await expect(linhas(page).first()).toContainText('COMPRA FALSA DO BETO')
  await expect(linhas(page).getByRole('button')).toHaveCount(0)
  await expect(page.getByText('Há edições não aplicadas')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Aplicar' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Tentar de novo' })).toHaveCount(0)
  await expect(page.getByText(/^Aplicando/)).toHaveCount(0)

  // Investimentos: os holdings só se leem.
  await parte(page, 'Investimentos').click()
  const holdings = page.getByRole('region', { name: 'Investimentos', exact: true })
  await expect(holdings.getByRole('listitem').first()).toContainText('Tesouro Falso do Beto')
  await expect(holdings.getByRole('button')).toHaveCount(0)

  // Categorias: o dicionário e as regras dela, cada um na sua aba, sem formulário nem "Adicionar".
  await pelosAjustes(page, 'Categorias')
  const dicionario = page.getByRole('region', { name: 'Dicionário de categorias' })
  await expect(dicionario.getByRole('listitem').first()).toBeVisible()
  await expect(dicionario.getByRole('button')).toHaveCount(0)
  await page.getByRole('group', { name: 'Listas das categorias' }).getByRole('button', { name: /^Regras/ }).click()
  await expect(page.getByText('PADRAO FALSO')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Regras' }).getByRole('button')).toHaveCount(0)

  // Conferência: os intervalos dela abrem, sem "Marcar como explicado" no que não fecha nem "Desfazer" no marcado.
  await pelosAjustes(page, 'Conferência')
  const intervalos = page.getByRole('region', { name: 'Intervalos entre coletas' }).getByRole('button')
  await intervalos.filter({ hasText: 'conta-falsa' }).click()
  await expect(page.getByRole('region', { name: 'Intervalo' })).toContainText('conta-falsa')
  await expect(page.getByRole('button', { name: 'Marcar como explicado' })).toHaveCount(0)
  await page.getByRole('region', { name: 'Intervalo' }).getByRole('button', { name: 'Conferência', exact: true }).click()   // no celular, de volta à lista
  await intervalos.filter({ hasText: 'conta-marcada' }).click()
  await expect(page.getByRole('region', { name: 'Intervalo' })).toContainText('Tarifa falsa')
  await expect(page.getByRole('button', { name: 'Desfazer' })).toHaveCount(0)

  // Extratos: nem a lista (é de quem enviou) nem o envio.
  await pelosAjustes(page, 'Extratos')
  await expect(page.getByText('Os extratos ficam com quem os enviou')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Escolher PDF' })).toHaveCount(0)

  expect(feitos.filter(f => !f.startsWith('GET '))).toEqual([])
  expect(feitos.filter(f => f.startsWith('GET /api/financas/extratos'))).toEqual([])
  expect(andamentos).toBe(0)

  // De volta aos dados do admin, o aplicar dele volta a ser seguido: a falha aparece, com "Tentar de novo".
  await paraAsSuas(page).click()
  await expect(page.getByRole('button', { name: 'Tentar de novo' })).toBeVisible()
  expect(andamentos).toBeGreaterThan(0)
})

test('a resposta atrasada dos meses de quem o admin deixou de escolher não troca os meses dele', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  const beto = await idDe(page, soLista.nome)
  let chegou: () => void
  const respondida = new Promise<void>(pronto => { chegou = pronto })
  await page.route(`**/api/financas/meses?pessoa=${beto}`, async r => {
    await new Promise(pronto => setTimeout(pronto, 1500))
    await r.fulfill({ json: { meses: ['2020-01'] } })
    chegou()
  })
  // O Mês só aparece no Resumo (df-65be2), onde Finanças abre.
  await abrirNoMes(page)
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()
  await abrirAjustes(page)
  await deQuem(page).selectOption({ label: soLista.nome })
  await deQuem(page).selectOption({ label: `${login.nome} (você)` })
  await fecharAjustes(page)
  await respondida
  await page.evaluate(() => new Promise(pronto => requestAnimationFrame(() => requestAnimationFrame(pronto))))   // a tela já tratou a resposta
  await mes(page).click()
  await expect(page.getByRole('group', { name: 'Meses' })).toBeVisible()
  await expect(page.locator('button[value="2020-01"]')).toHaveCount(0)
  await mes(page).click()
  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await expect(mes(page)).toHaveAttribute('value', '2026-05')
})

test('quem não é admin não vê a escolha, e um ?pessoa= digitado no endereço não lhe dá nada de outra pessoa', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  const beto = await idDe(page, soLista.nome)
  // No esqueleto só a ana tem finanças, e ela é admin: a tela a vê sem a marca, e prova que não pede ?pessoa=.
  await page.route('**/api/eu', async r => {
    const eu = await (await r.fetch()).json()
    await r.fulfill({ json: { ...eu, admin: false } })
  })
  const feitos = pedidos(page)
  await abrirNoMes(page, 'Transações', `?pessoa=${beto}`)
  await expect(linhas(page).first()).toBeVisible()
  await expect(page.getByText('Você está vendo')).toHaveCount(0)
  await abrirAjustes(page)
  await expect(page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: 'Categorias', exact: true })).toBeVisible()
  await expect(deQuem(page)).toHaveCount(0)
  await fecharAjustes(page)
  await expect(page).not.toHaveURL(/[?&]pessoa=/)
  expect(feitos.length).toBeGreaterThan(0)
  expect(feitos.filter(f => f.includes('pessoa='))).toEqual([])
  await expect(transacoesNaTela(page).getByRole('button').first()).toBeVisible()

  // E o servidor também recusa: quem não é admin pedindo as finanças de outra pessoa não recebe nada.
  const ana = await idDe(page, login.nome)
  const contexto = await page.context().browser()!.newContext({ baseURL: new URL(page.url()).origin + '/' })
  await entrar(contexto, soLista)
  expect((await contexto.request.get(`api/financas/transacoes?pessoa=${ana}`)).status()).toBe(403)
  await contexto.close()
})

test('trocar "De quem" com a fila de revisão aberta volta a todas as transações, sem ler a fila da outra pessoa', async ({ page }) => {
  await entrar(page.context(), login)
  vigiar(page)
  await abrirNoMes(page)
  await page.getByRole('button', { name: /para revisar$/ }).click()
  await expect(page.getByRole('heading', { name: 'Para revisar', exact: true })).toBeVisible()
  const feitos = pedidos(page)
  await escolher(page, soLista.nome)
  await expect(page.getByText(SO_LEITURA)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Transações', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Para revisar', exact: true })).toHaveCount(0)
  expect(feitos.filter(f => f.includes('revisoes/transacoes'))).toEqual([])
})
