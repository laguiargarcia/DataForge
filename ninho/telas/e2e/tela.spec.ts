import { test, expect, type BrowserContext, type Locator, type Page } from '@playwright/test'
import { login, soDesejos, soLista } from '../playwright.config'
import { abrirNoMes, abrirParte, irParaParte, mes, MES, recarregar, semColeta } from './financas'

// Abre uma sessão da pessoa no servidor: o cookie fica no contexto, e a página já abre com ele.
// Estes testes são das telas, então entram direto pela rota; o "Quem é você?" tem os seus em
// e2e/entrar.spec.ts.
async function entrar(contexto: BrowserContext, quem: { nome: string }) {
  const r = await contexto.request.post('api/entrar', { data: quem })
  expect(r.status()).toBe(204)
}

// Guarda: requisição fora da origem, erro de console ou erro de página reprova o teste.
let problemas: string[] = []

function vigiar(page: Page, baseURL: string) {
  const origem = new URL(baseURL).origin
  page.on('request', r => {
    const u = r.url()
    if (!u.startsWith(origem) && !u.startsWith('data:')) problemas.push(`requisição externa: ${u}`)
  })
  page.on('console', m => { if (m.type() === 'error') problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
}

// As listas de compras são uma só casa no servidor do teste: cada caso começa só com Mercado e
// Diversos, vazias, nem fixadas nem arquivadas, também depois de um caso que caiu no meio e deixou itens ou listas.
async function esvaziarLista(contexto: BrowserContext) {
  const r = await contexto.request.get('api/lista/itens')
  expect(r.status()).toBe(200)
  for (const { id } of (await r.json()).itens as { id: string }[]) {
    expect((await contexto.request.delete(`api/lista/itens/${id}`)).status()).toBe(204)
  }
  const listas = await contexto.request.get('api/lista/listas')
  expect(listas.status()).toBe(200)
  for (const { id, nome } of (await listas.json()).listas as { id: string; nome: string }[]) {
    const r = nome === 'Mercado' || nome === 'Diversos'
      ? await contexto.request.patch(`api/lista/listas/${id}`, { data: { fixada: false, arquivada: false } })
      : await contexto.request.delete(`api/lista/listas/${id}`)
    expect(r.ok()).toBe(true)
  }
}

// Compras abre no índice das listas (df-jck71.2); tocar numa lista abre os itens dela.
const abrirCompras = (p: Page, nome = 'Mercado') => p.getByRole('button', { name: nome, exact: true }).click()
/** Os textos dos itens de compras que o servidor tem, na ordem dele: o que a fila da tela já mandou (df-4x4ht.11). */
const comprasNoServidor = async (p: Page) =>
  ((await (await p.request.get('api/lista/itens')).json()) as { itens: { texto: string }[] }).itens.map(i => i.texto)
/** Segura o botão do mouse na linha de uma lista do índice até a edição dela abrir (df-2cxyr): o clique de quando
 * ele sobe não abre a lista. */
async function segurarParaEditar(p: Page, linha: Locator, nome: string) {
  await linha.hover()
  await p.mouse.down()
  const edicao = p.getByRole('form', { name: `Editar ${nome}` })
  await expect(edicao).toBeVisible()
  await p.mouse.up()
  return edicao
}

test.beforeEach(async ({ page, baseURL }) => {
  problemas = []
  await entrar(page.context(), login)
  await esvaziarLista(page.context())
  vigiar(page, baseURL!)
})

test.afterEach(() => {
  expect(problemas).toEqual([])
})

const transacoesNaTela = (page: Page) => page.getByRole('region', { name: 'Transações', exact: true })
const linhas = (page: Page) => transacoesNaTela(page).getByRole('listitem')
const pendencia = (page: Page) => page.getByText('Há edições não aplicadas')

// Apaga os desejos das listas "Desejos" que a pessoa vê: os casos que contam com elas vazias as
// esvaziam no começo, porque o CI repete um caso mudado no mesmo banco (e2e/mudados.mjs).
async function esvaziarDesejos(page: Page) {
  const listas = (await (await page.request.get('api/desejos/listas')).json()).listas as { id: string; nome: string }[]
  const alvo = new Set(listas.filter(l => l.nome === 'Desejos').map(l => l.id))
  const desejos = (await (await page.request.get('api/desejos')).json()).desejos as { id: string; lista_id: string }[]
  for (const d of desejos.filter(x => alvo.has(x.lista_id))) {
    expect((await page.request.delete(`api/desejos/${d.id}`)).status()).toBe(204)
  }
}

// O celular reabre o app no último endereço: um ?mes= ou ?parte= de antes não prende Finanças (df-ys7ut).
test('abre sempre no Resumo do mês de hoje, mesmo com mês e parte velhos no endereço, cabe na largura do iPhone e troca de mês', async ({ page }) => {
  await abrirNoMes(page, 'Resumo', '?mes=2025-11&parte=transacoes')
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Partes de Finanças' }).getByRole('button').first()).toHaveText('Resumo')
  await expect(mes(page)).toHaveAttribute('value', MES)
  await expect(page).not.toHaveURL(/[?&](mes|parte)=/)
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await expect(mes(page)).toHaveAttribute('value', '2026-05')
  await expect(page).not.toHaveURL(/[?&]mes=/)
  // As Transações são de todos os meses: lá não há o Mês (df-65be2).
  await irParaParte(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  await expect(mes(page)).toHaveCount(0)
})

test('as Transações mostram todos os meses, desenham mais ao deslizar e cabem na largura do iPhone', async ({ page }) => {
  const { transacoes } = await (await page.request.get('api/financas/transacoes')).json() as
    { transacoes: { anomes_key: number; description_normalized: string }[] }
  expect(new Set(transacoes.map(t => t.anomes_key)).size).toBeGreaterThan(1)
  await abrirParte(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  await expect(page.getByText(`${transacoes.length} transações`, { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  // Só uma parte vem desenhada; deslizar até o fim desenha o resto, até a mais antiga.
  expect(await linhas(page).count()).toBeLessThan(transacoes.length)
  const mais = page.getByRole('button', { name: 'Mostrar mais' })
  while (await mais.count()) {
    await page.mouse.wheel(0, 20_000)
    await page.evaluate(() => new Promise(pronto => requestAnimationFrame(() => requestAnimationFrame(pronto))))
  }
  await expect(linhas(page)).toHaveCount(transacoes.length)
  await expect(linhas(page).last()).toContainText(transacoes.at(-1)!.description_normalized)
})

test('o Resumo mostra os totais do mês, abre o detalhe de uma categoria e vai às Transações', async ({ page }) => {
  await abrirNoMes(page)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Totais do mês' }).getByText('Sobrou este mês')).toBeVisible()
  await expect(page.getByText('Próxima fatura')).toBeVisible()
  const categorias = page.getByRole('region', { name: 'Para onde foi' }).getByRole('button')
  await expect(categorias.first()).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  const resumo = await (await page.request.get(`api/financas/resumo?mes=${MES}`)).json()
  const nome: string = resumo.categorias[0].categoria
  await categorias.last().scrollIntoViewIfNeeded()
  await categorias.first().click()
  const detalhe = page.getByRole('region', { name: `Detalhe de ${nome}` })
  await expect(detalhe).toBeVisible()
  await expect(detalhe.getByRole('button', { name: 'Resumo do mês' })).toBeFocused()
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  await expect(detalhe.getByRole('listitem').first()).toBeVisible()
  await detalhe.getByRole('button', { name: 'Resumo do mês' }).click()
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()

  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await expect(mes(page)).toHaveAttribute('value', '2026-05')
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()

  // As Transações são de todos os meses: sem o Mês; o do Resumo fica no endereço para a volta.
  await page.getByRole('navigation', { name: 'Partes de Finanças' }).getByRole('button', { name: 'Transações' }).click()
  await expect(page.getByRole('heading', { name: 'Transações', exact: true })).toBeVisible()
  await expect(linhas(page).first()).toBeVisible()
  await expect(mes(page)).toHaveCount(0)
})

// O dedo que desliza de lado sobre a linha do mês: `dx` negativo é para a esquerda (o mês seguinte).
const deslizarNoMes = (page: Page, dx: number) => page.locator('nav[aria-label="Mês"]').evaluate((linha, andou) => {
  const toque = (x: number) => new Touch({ identifier: 1, target: linha, clientX: x, clientY: 10 })
  linha.dispatchEvent(new TouchEvent('touchstart', { bubbles: true, cancelable: true, touches: [toque(200)], changedTouches: [toque(200)] }))
  linha.dispatchEvent(new TouchEvent('touchend', { bubbles: true, cancelable: true, changedTouches: [toque(200 + andou)] }))
}, dx)

test('o Resumo soma um período: dois toques na grade o escolhem, deslizar sobre o mês o aumenta, e tocar em Resumo de novo volta ao mês de hoje', async ({ page }) => {
  await abrirNoMes(page)
  const { meses } = await (await page.request.get('api/financas/meses')).json() as { meses: string[] }
  const antes = meses.find(m => m < '2026-05')!   // vêm do mais recente ao mais antigo: o vizinho de maio
  expect(antes).toBeTruthy()
  await mes(page).click()
  const grade = page.getByRole('group', { name: 'Meses' })
  await grade.locator('button[value="2026-05"]').click()
  await expect(mes(page)).toHaveAttribute('value', '2026-05')
  const veio = page.waitForResponse(r => r.url().includes(`resumo?mes=2026-05&ate=${MES}`) && r.ok())
  await grade.locator(`button[value="${MES}"]`).click()
  await expect(grade).toBeHidden()
  await expect(mes(page)).toHaveText('mai – jun 2026')
  const periodo = await (await veio).json()
  const [maio, junho] = await Promise.all(['2026-05', MES].map(async m => (await page.request.get(`api/financas/resumo?mes=${m}`)).json()))
  expect(periodo.saiu).toBeCloseTo(maio.saiu + junho.saiu, 2)
  expect(periodo.entrou).toBeCloseTo(maio.entrou + junho.entrou, 2)
  expect(periodo.na_conta).toBe(junho.na_conta)
  await expect(page.getByRole('region', { name: 'Totais do período' }).getByText('Sobrou no período')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  // Com um período, deslizar para trás recua só o mês inicial; não há mês depois de junho para avançar o final.
  await deslizarNoMes(page, 80)
  await expect(mes(page)).toHaveAttribute('value', `${antes}/${MES}`)
  await deslizarNoMes(page, -80)
  await expect(mes(page)).toHaveAttribute('value', `${antes}/${MES}`)
  await expect(page.getByRole('region', { name: 'Totais do período' })).toBeVisible()

  await page.getByRole('navigation', { name: 'Partes de Finanças' }).getByRole('button', { name: 'Resumo' }).click()
  await expect(mes(page)).toHaveAttribute('value', MES)
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()
  // Com um mês só, deslizar anda para o vizinho.
  await deslizarNoMes(page, 80)
  await expect(mes(page)).toHaveAttribute('value', '2026-05')
})

const RESUMO_VAZIO = { mes: MES, entrou: null, saiu: null, sobrou: null, fatura: null, na_conta: null, investido: null, categorias: [] }
const resumoDe = (mes: string, categoria: string, parcela: number | null) => ({
  ...RESUMO_VAZIO, mes, entrou: 100, saiu: 50, sobrou: 50, fatura: 10, na_conta: 20, investido: 30,
  categorias: [{ grupo: 'Fixo', categoria, valor: 50, parcela, largura: 0, transacoes: [] }],
})

test('o Resumo de um mês sem dados mostra traços e diz que nada saiu', async ({ page }) => {
  await page.route('**/api/financas/resumo?*', r => r.fulfill({ json: RESUMO_VAZIO }))
  await abrirNoMes(page)
  await expect(page.getByText('Nada saiu neste mês.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Totais do mês' }).getByText('—')).toHaveCount(6)
})

test('enquanto o Resumo não chega, a tela mostra o esqueleto anunciado como Carregando…, e depois o dado', async ({ page }) => {
  let soltar = () => {}
  const solto = new Promise<void>(ok => { soltar = ok })
  await page.route('**/api/financas/resumo?*', async r => {
    await solto
    return r.fulfill({ json: resumoDe(MES, 'Mercado', 0.5) })
  })
  await abrirNoMes(page)
  // Depois do título: antes dele, o esqueleto na tela pode ser o da casca, não o do Resumo.
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(page.getByRole('main').getByRole('status').filter({ hasText: 'Carregando…' })).toBeVisible()
  soltar()
  await expect(page.getByRole('button', { name: /Mercado/ })).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: 'Carregando…' })).toHaveCount(0)
})

test('no Resumo, o Na conta diz quando é o saldo calculado ou quando não fecha, e o que fecha não diz nada', async ({ page }) => {
  await page.route('**/api/financas/resumo?*', r => r.fulfill({ json: resumoDe(MES, 'Mercado', null) }))
  await abrirNoMes(page)
  await expect(page.getByText('Na conta')).toBeVisible()
  await expect(page.getByText(/Calculado pelos lançamentos/)).toHaveCount(0)
  await page.route('**/api/financas/resumo?*', r => r.fulfill({ json: { ...resumoDe(MES, 'Mercado', null), na_conta_corrigido: true } }))
  await page.reload()
  await expect(page.getByText(/Calculado pelos lançamentos/)).toBeVisible()
  await expect(page.getByText(/pode faltar um lançamento/)).toHaveCount(0)
  // df-19vnu: um saldo que não fecha e não foi corrigido só avisa, sem afirmar qual lado errou.
  await page.route('**/api/financas/resumo?*', r => r.fulfill({ json: { ...resumoDe(MES, 'Mercado', null), na_conta_nao_fecha: true } }))
  await page.reload()
  await expect(page.getByText(/O saldo de uma conta não fecha com os lançamentos: pode faltar um lançamento/)).toBeVisible()
  await expect(page.getByText(/Calculado pelos lançamentos/)).toHaveCount(0)
  // Uma conta corrigida e outra que não fecha no mesmo mês: as duas notas, em sequência.
  await page.route('**/api/financas/resumo?*', r => r.fulfill({ json: {
    ...resumoDe(MES, 'Mercado', null), na_conta_corrigido: true, na_conta_nao_fecha: true } }))
  await page.reload()
  await expect(page.getByText(/^Calculado pelos lançamentos: .* O saldo de uma conta não fecha com os lançamentos/)).toBeVisible()
})

test('no Resumo, sem parcela a categoria não mostra a fatia, e com parcela mostra', async ({ page }) => {
  await page.route('**/api/financas/resumo?*', r => r.fulfill({ json: resumoDe(MES, 'Mercado', null) }))
  await abrirNoMes(page)
  await page.getByRole('button', { name: /Mercado/ }).click()
  await expect(page.getByRole('region', { name: 'Detalhe de Mercado' })).toBeVisible()
  await expect(page.getByText('do que saiu')).toHaveCount(0)
  await page.route('**/api/financas/resumo?*', r => r.fulfill({ json: resumoDe(MES, 'Mercado', 0.5) }))
  await page.reload()
  await page.getByRole('button', { name: /Mercado/ }).click()
  await expect(page.getByText('50% do que saiu')).toBeVisible()
})

test('o Resumo que falha oferece Tentar de novo, e uma resposta velha não troca o mês na tela', async ({ page }) => {
  let falhar = true
  const velha: { soltar: () => void } = { soltar: () => {} }
  await page.route('**/api/financas/resumo?*', async r => {
    const mesPedido = new URL(r.request().url()).searchParams.get('mes')!
    if (mesPedido === MES && falhar) return r.fulfill({ status: 500, json: { detail: 'quebrou' } })
    if (mesPedido === MES) {
      // A releitura do mês antigo só responde depois da troca de mês.
      await new Promise<void>(ok => { velha.soltar = ok })
      return r.fulfill({ json: resumoDe(MES, 'DoMesVelho', 0.5) })
    }
    return r.fulfill({ json: resumoDe(mesPedido, 'DoMesNovo', 0.5) })
  })
  await abrirNoMes(page)
  await expect(page.getByText('Não foi possível carregar o resumo')).toBeVisible()
  falhar = false
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await expect(page.getByRole('button', { name: /DoMesNovo/ })).toBeVisible()
  const chegou = page.waitForResponse(r => r.url().includes(`resumo?mes=${MES}`) && r.ok())
  velha.soltar()
  await (await chegou).finished()
  await page.evaluate(() => new Promise(pronto => requestAnimationFrame(() => requestAnimationFrame(pronto))))   // a tela já tratou a resposta
  await expect(page.getByRole('button', { name: /DoMesNovo/ })).toBeVisible()
  await expect(page.getByRole('button', { name: /DoMesVelho/ })).toHaveCount(0)
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 500'))
})

test('a busca, o período, o banco e os outros filtros ficam no painel, afinam a lista de todos os meses e se limpam', async ({ page }) => {
  const { transacoes } = await (await page.request.get('api/financas/transacoes')).json() as
    { transacoes: { date: string; banco: string | null }[] }
  const quantas = (n: number) => page.getByText(n === 1 ? '1 transação' : `${n} transações`, { exact: true })
  await abrirParte(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  await expect(quantas(transacoes.length)).toBeVisible()

  // Tudo fica atrás do botão Filtros, que conta os escolhidos.
  const filtros = page.getByRole('button', { name: /^Filtros/ })
  const busca = page.getByRole('searchbox', { name: 'Buscar' })
  await expect(busca).toHaveCount(0)
  await filtros.click()
  await expect(filtros).toHaveAttribute('aria-expanded', 'true')
  await busca.fill('zzz-nada-assim')
  await expect(page.getByText('Nenhuma transação com esses filtros.')).toBeVisible()
  await expect(filtros).toHaveText('Filtros (1)')
  await page.getByRole('button', { name: 'Limpar filtros' }).click()
  await expect(quantas(transacoes.length)).toBeVisible()
  await expect(busca).toHaveValue('')

  // O período: as do mês de junho, pelas duas pontas.
  await page.getByLabel('De', { exact: true }).fill('2026-06-01')
  await page.getByLabel('Até', { exact: true }).fill('2026-06-30')
  await expect(quantas(transacoes.filter(t => t.date.startsWith('2026-06')).length)).toBeVisible()
  await expect(filtros).toHaveText('Filtros (1)')

  // O banco: as opções são os bancos das contas, e um deles afina a lista junto com o período.
  const banco = page.getByRole('combobox', { name: 'Banco' })
  const bancos = [...new Set(transacoes.map(t => t.banco ?? '(sem banco)'))]
  await expect(banco.locator('option')).toHaveCount(bancos.length + 1)
  const umBanco = bancos[0]
  await banco.selectOption(umBanco)
  await expect(quantas(transacoes.filter(t => t.date.startsWith('2026-06') && (t.banco ?? '(sem banco)') === umBanco).length)).toBeVisible()
  await page.getByRole('combobox', { name: 'Tipo de conta' }).selectOption({ index: 1 })
  await page.getByRole('combobox', { name: 'Categoria' }).selectOption({ index: 1 })
  await expect(filtros).toHaveText('Filtros (4)')

  await page.getByRole('button', { name: 'Limpar filtros' }).click()
  await expect(filtros).toHaveText('Filtros')
  await expect(banco).toHaveValue('')
  await expect(page.getByLabel('De', { exact: true })).toHaveValue('')
  await expect(quantas(transacoes.length)).toBeVisible()
})

test('o seletor de mês só oferece os meses que existem', async ({ page }) => {
  const resposta = page.waitForResponse(r => r.url().endsWith('api/financas/meses'))
  await abrirNoMes(page)
  const { meses } = await (await resposta).json() as { meses: string[] }
  expect(meses).toContain(MES)
  const seletor = mes(page)
  await expect(seletor).toHaveAttribute('value', MES)
  await seletor.click()
  const grade = page.getByRole('group', { name: 'Meses' })
  await expect(grade.locator('button:enabled')).toHaveCount(meses.length)
  const antigo = meses.at(-1)!
  // No Resumo o primeiro toque marca o começo de um período; o mesmo mês de novo escolhe só ele.
  await grade.locator(`button[value="${antigo}"]`).click()
  await grade.locator(`button[value="${antigo}"]`).click()
  await expect(grade).toBeHidden()
  await expect(seletor).toHaveAttribute('value', antigo)
  await expect(page.getByRole('button', { name: 'Mês anterior' })).toBeDisabled()
})

test('a barra embaixo abre a Lista, e a volta a Finanças é ao Resumo do mês de hoje; os Ajustes por cima não mudam nada', async ({ page }) => {
  const barra = page.getByRole('navigation', { name: 'Módulos' })
  const botao = (rotulo: string) => barra.getByRole('button', { name: rotulo, exact: true })
  const ajustes = page.getByRole('button', { name: 'Ajustes', exact: true }).first()
  const fecharAjustes = page.getByRole('button', { name: 'Voltar', exact: true })
  await abrirNoMes(page)
  await expect(botao('Finanças')).toHaveAttribute('aria-current', 'page')
  await expect(botao('Listas')).not.toHaveAttribute('aria-current')
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()
  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await expect(mes(page)).toHaveAttribute('value', '2026-05')

  // Os Ajustes abrem por cima: fechá-los devolve a parte e o mês.
  await ajustes.click()
  await fecharAjustes.click()
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(mes(page)).toHaveAttribute('value', '2026-05')

  await botao('Listas').click()
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  await abrirCompras(page)
  await expect(page.getByRole('region', { name: 'Itens da lista' })).toContainText('A lista está vazia.')
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeHidden()
  await expect(botao('Listas')).toHaveAttribute('aria-current', 'page')
  await expect(page).toHaveURL(/\?tela=listas$/)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  // Deixar Finanças esquece a parte e o mês (df-0pqkt).
  await botao('Finanças').click()
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(mes(page)).toHaveAttribute('value', MES)

  // Uma parte pedida pelos Ajustes de outro módulo abre essa parte.
  await page.getByRole('button', { name: 'Mês anterior' }).click()
  await botao('Listas').click()
  await ajustes.click()
  await page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: 'Categorias', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Categorias', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Voltar para os ajustes' }).click()
  await fecharAjustes.click()
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(mes(page)).toHaveAttribute('value', MES)

  // Recarregar fica na mesma tela, no índice; Finanças volta ao Resumo do mês de hoje (df-ys7ut).
  await botao('Listas').click()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  await botao('Finanças').click()
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(mes(page)).toHaveAttribute('value', MES)
})

/** Um dedo que pousa no meio de `alvo` e anda `dx` px de lado, com toques de verdade do navegador. */
// Desliza e, já com a parte nova entrando de lado, confere que a página não ficou mais larga que a tela.
const deslizar = async (alvo: Locator, dx: number) => {
  const aMais = await alvo.evaluate((el, dx) => {
    const caixa = el.getBoundingClientRect()
    const x = caixa.left + caixa.width / 2, y = caixa.top + Math.min(caixa.height / 2, 200)
    const toque = (clientX: number) => new Touch({ identifier: 1, target: el, clientX, clientY: y })
    el.dispatchEvent(new TouchEvent('touchstart', { bubbles: true, touches: [toque(x)], changedTouches: [toque(x)] }))
    el.dispatchEvent(new TouchEvent('touchend', { bubbles: true, touches: [], changedTouches: [toque(x + dx)] }))
    const raiz = document.documentElement
    return new Promise<number>(r => requestAnimationFrame(() => requestAnimationFrame(() => r(raiz.scrollWidth - raiz.clientWidth))))
  }, dx)
  expect(aMais).toBe(0)
}

test('deslizar o dedo de lado troca entre as partes de Finanças e entre os tipos de lista, sem passar das pontas', async ({ page }) => {
  await page.goto('')
  const conteudo = page.locator('main:visible').first()
  const parte = (nome: string) => expect(page.getByRole('heading', { name: nome, exact: true })).toBeVisible()
  await parte('Resumo')
  await deslizar(conteudo, 120)   // já na primeira: nada antes dela
  await parte('Resumo')
  await deslizar(conteudo, -120)
  await parte('Investimentos')
  await deslizar(conteudo, -120)
  await parte('Transações')
  await deslizar(conteudo, -120)   // a última: nada depois dela
  await parte('Transações')
  await deslizar(conteudo, 120)
  await parte('Investimentos')

  await page.getByRole('navigation', { name: 'Módulos' }).getByRole('button', { name: 'Listas', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  await deslizar(page.locator('main:visible').first(), -120)
  await expect(page.getByRole('heading', { name: 'Desejos', exact: true })).toBeVisible()
  await expect(page).toHaveURL(/tipo=desejos/)
  await expect(page.getByRole('navigation', { name: 'Tipos de lista' }).getByRole('button', { name: 'Desejos', exact: true }))
    .toHaveAttribute('aria-current', 'page')
  await deslizar(page.locator('main:visible').first(), -120)   // a última: nada depois dela
  await expect(page.getByRole('heading', { name: 'Desejos', exact: true })).toBeVisible()
  await deslizar(page.locator('main:visible').first(), 120)
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  // Com uma lista aberta, deslizar não troca de tipo.
  await abrirCompras(page)
  await deslizar(page.locator('main:visible').first(), -120)
  await expect(page.getByRole('button', { name: 'Voltar para as listas' })).toBeVisible()

  // Numa parte aberta pelos Ajustes, deslizar não leva às da linha.
  await page.goto('')
  await irParaParte(page, 'Categorias')
  await expect(page.getByRole('heading', { name: 'Categorias', exact: true })).toBeVisible()
  await deslizar(page.locator('main:visible').first(), -120)
  await deslizar(page.locator('main:visible').first(), 120)
  await expect(page.getByRole('heading', { name: 'Categorias', exact: true })).toBeVisible()
})

test('quem só tem a lista vê a barra sem Finanças, as Listas só com Compras, abre direto na Lista e não pede nada às finanças', async ({ browser, baseURL }) => {
  // Outra pessoa, outra sessão: um contexto próprio com a sessão dela (df-8x0m.23.6.3).
  const contexto = await browser.newContext({ baseURL })
  await entrar(contexto, soLista)
  const page = await contexto.newPage()
  const pedidos: string[] = []
  const erros: string[] = []
  page.on('request', r => pedidos.push(new URL(r.url()).pathname))
  page.on('console', m => { if (m.type() === 'error') erros.push(m.text()) })
  page.on('pageerror', e => erros.push(e.message))

  // O endereço pede as finanças, que ela não tem: cai na primeira tela dela.
  await page.goto('?tela=financas')
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  const barra = page.getByRole('navigation', { name: 'Módulos' })
  // Só o módulo dela: o Trocar de pessoa fica nos Ajustes.
  await expect(barra.getByRole('button')).toHaveText(['Listas'])
  await expect(barra.getByRole('button', { name: 'Listas', exact: true })).toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('navigation', { name: 'Tipos de lista' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Desejos', exact: true })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Transações' })).toHaveCount(0)
  await abrirCompras(page)
  await expect(page.getByRole('region', { name: 'Itens da lista' })).toContainText('A lista está vazia.')
  expect(pedidos).toContain('/api/eu')
  expect(pedidos.filter(p => p.startsWith('/api/financas') || p.startsWith('/api/desejos'))).toEqual([])
  expect(erros).toEqual([])
  await contexto.close()
})

test('em Compras e nas Listas, o campo de novo item fica embaixo, perto do polegar, e o nome de quem pôs vai na mesma linha', async ({ page, browser, baseURL }) => {
  await page.goto('?tela=listas')
  await expect(page.getByRole('button', { name: 'Mercado', exact: true })).toBeVisible()
  const altura = page.viewportSize()!.height
  const barra = (await page.getByRole('navigation', { name: 'Módulos' }).boundingBox())!
  // Na metade de baixo da tela, logo acima da barra dos módulos, sem ficar por baixo dela.
  const pertoDoPolegar = async (alvo: Locator) => {
    const caixa = (await alvo.boundingBox())!
    expect(caixa.y).toBeGreaterThan(altura / 2)
    expect(caixa.y + caixa.height).toBeLessThanOrEqual(barra.y)
  }
  await pertoDoPolegar(page.getByRole('button', { name: '+ Nova lista' }))

  // O beto põe um item no Mercado; a ana põe outro.
  const doBeto = await browser.newContext({ baseURL })
  await entrar(doBeto, soLista)
  const listas = (await (await doBeto.request.get('api/lista/listas')).json()).listas as { id: string; nome: string }[]
  const mercado = listas.find(l => l.nome === 'Mercado')!
  expect((await doBeto.request.post('api/lista/itens', { data: { texto: 'pão de queijo', lista_id: mercado.id } })).status()).toBe(201)
  await doBeto.close()
  await abrirCompras(page)
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await pertoDoPolegar(campo)
  await campo.fill('café')
  await campo.press('Enter')
  const aComprar = page.getByRole('list', { name: 'A comprar' })
  const linhaDe = (texto: string) => aComprar.getByRole('listitem').filter({ has: page.getByRole('checkbox', { name: texto, exact: true }) })
  await expect(linhaDe('café')).toBeVisible()
  // O nome do beto na mesma linha do item dele: a linha não cresce; no item da ana, nome nenhum.
  await expect(linhaDe('pão de queijo')).toContainText(soLista.nome)
  await expect(linhaDe('café')).not.toContainText(login.nome)
  for (const texto of ['pão de queijo', 'café']) {   // uma linha de 56 px, mais o 1 px do divisor
    expect((await linhaDe(texto).boundingBox())!.height).toBeLessThanOrEqual(57)
  }
  // O último item, rolado até o fim, não fica por baixo do campo.
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  const ultimo = (await aComprar.getByRole('listitem').last().boundingBox())!
  expect(ultimo.y + ultimo.height).toBeLessThanOrEqual((await campo.boundingBox())!.y)
  await pertoDoPolegar(campo)

  // Nas Listas: o "+ Nova lista" do índice e o campo de novo item, também embaixo.
  await page.getByRole('button', { name: 'Voltar para as listas' }).click()   // a linha dos tipos fica no índice
  await page.getByRole('navigation', { name: 'Tipos de lista' }).getByRole('button', { name: 'Desejos', exact: true }).click()
  await expect(linhaDaLista(page, 'Dos dois')).toBeVisible()
  await pertoDoPolegar(page.getByRole('button', { name: '+ Nova lista' }))
  await abrirLista(page, 'Dos dois')
  await pertoDoPolegar(page.getByRole('textbox', { name: 'Novo item' }))
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('na Lista, adiciona um item, recarrega, marca como comprado, limpa, desfaz e compra de novo do histórico', async ({ page }) => {
  // A Lista fica montada e escondida atrás de Finanças: ela só pede /api/lista quando é aberta.
  const pedidosLista: string[] = []
  page.on('request', r => { if (new URL(r.url()).pathname.includes('/api/lista/')) pedidosLista.push(r.url()) })
  await abrirNoMes(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  expect(pedidosLista).toEqual([])
  await page.getByRole('navigation', { name: 'Módulos' }).getByRole('button', { name: 'Listas', exact: true }).click()
  await abrirCompras(page)

  const itens = page.getByRole('region', { name: 'Itens da lista' })
  await expect(itens).toContainText('A lista está vazia.')
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('biscoito de polvilho')
  await campo.press('Enter')   // Enter também adiciona; o campo limpa e fica com o foco
  await expect(campo).toHaveValue('')
  await expect(campo).toBeFocused()
  const aComprar = page.getByRole('list', { name: 'A comprar' })
  await expect(aComprar.getByRole('checkbox', { name: 'biscoito de polvilho' })).toBeVisible()
  await expect(aComprar).not.toContainText('ana')   // quem adicionou foi quem vê: o nome não ocupa espaço
  await expect(page.getByRole('button', { name: 'Limpar comprados' })).toHaveCount(0)

  // Os alvos de toque têm pelo menos 44 px e a tela cabe na largura do iPhone.
  for (const alvo of [aComprar.locator('label').first(), page.getByRole('button', { name: 'Apagar biscoito de polvilho' }),
    page.getByRole('button', { name: 'Adicionar' })]) {
    const caixa = (await alvo.boundingBox())!
    expect(Math.min(caixa.width, caixa.height)).toBeGreaterThanOrEqual(44)
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  await page.reload()
  await abrirCompras(page)
  await expect(aComprar.getByRole('checkbox', { name: 'biscoito de polvilho' })).toBeVisible()

  // Um segundo item, pelo botão, e apagado.
  await campo.fill('sabão em pó')
  await page.getByRole('button', { name: 'Adicionar' }).click()
  await expect(campo).toBeFocused()   // pelo botão o foco também fica no campo (df-8x0m.23.20.7)
  await expect(aComprar.getByRole('checkbox')).toHaveCount(2)
  await page.getByRole('button', { name: 'Apagar sabão em pó' }).click()
  await expect(aComprar.getByRole('checkbox')).toHaveCount(1)

  await aComprar.getByRole('checkbox', { name: 'biscoito de polvilho' }).click()
  const comprados = page.getByRole('list', { name: 'Comprados' })
  await expect(comprados.getByRole('checkbox', { name: 'biscoito de polvilho' })).toBeChecked()
  await expect(aComprar).toHaveCount(0)

  // Limpar não pergunta (df-ah1t0): os comprados vão ao histórico e o aviso oferece desfazer.
  const limpar = page.getByRole('button', { name: 'Limpar comprados' })
  await limpar.click()
  await expect(itens).toContainText('A lista está vazia.')
  const aviso = page.getByRole('status').filter({ hasText: '1 item foi para o histórico' })
  // O aviso fica acima do campo de novo item, que fica embaixo (df-8p78f): não o cobre.
  const caixaDoAviso = (await aviso.getByRole('button', { name: 'Desfazer' }).boundingBox())!
  expect(caixaDoAviso.y + caixaDoAviso.height).toBeLessThanOrEqual((await campo.boundingBox())!.y)
  await aviso.getByRole('button', { name: 'Desfazer' }).click()
  await expect(comprados.getByRole('checkbox', { name: 'biscoito de polvilho' })).toBeChecked()
  await expect(aviso).toHaveCount(0)
  await limpar.click()
  await expect(itens).toContainText('A lista está vazia.')
  await expect(limpar).toHaveCount(0)

  // Do histórico, comprar de novo devolve o item à lista, a comprar, e ele sai do histórico.
  await itens.getByText(/^Histórico/).click()
  await page.getByRole('button', { name: 'Comprar de novo biscoito de polvilho' }).click()
  await expect(aComprar.getByRole('checkbox', { name: 'biscoito de polvilho' })).not.toBeChecked()
  await expect(page.getByRole('button', { name: 'Comprar de novo biscoito de polvilho' })).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('na Lista, o campo vazio mostra os mais comprados e digitar sem acento sugere o item do histórico', async ({ page }) => {
  await page.goto('?tela=listas')
  await abrirCompras(page)
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('Açúcar mascavo')
  await campo.press('Enter')
  await page.getByRole('checkbox', { name: 'Açúcar mascavo' }).click()
  await expect(page.getByRole('list', { name: 'Comprados' }).getByRole('checkbox', { name: 'Açúcar mascavo' })).toBeChecked()
  await page.getByRole('button', { name: 'Limpar comprados' }).click()

  // Campo vazio: o que foi comprado aparece entre os frequentes, para um toque.
  const frequentes = page.getByRole('list', { name: 'Frequentes' })
  await expect(frequentes.getByRole('button', { name: 'Açúcar mascavo' })).toBeVisible()
  // Digitar sem acento nem maiúscula sugere o item como foi escrito; o toque o põe na lista.
  await campo.fill('acucar')
  const sugestoes = page.getByRole('list', { name: 'Sugestões' })
  await sugestoes.getByRole('button', { name: 'Açúcar mascavo' }).click()
  await expect(page.getByRole('list', { name: 'A comprar' }).getByRole('checkbox', { name: 'Açúcar mascavo' })).not.toBeChecked()
  await expect(campo).toHaveValue('')
  // Já na lista, ele sai das sugestões.
  await expect(page.getByRole('button', { name: 'Açúcar mascavo', exact: true })).toHaveCount(0)
})

test('na Lista, um item que a outra sessão põe aparece em até 10 s com a tela aberta, sem mexer no que se digita', async ({ page, browser, baseURL }) => {
  await page.clock.install()
  await page.goto('?tela=listas')
  await abrirCompras(page)
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('meio digitado')
  await expect(page.getByRole('checkbox')).toHaveCount(0)

  const outra = await browser.newContext({ baseURL })
  await entrar(outra, login)
  const r = await outra.request.post('api/lista/itens', { data: { texto: 'leite' } })
  expect(r.status()).toBe(201)
  await outra.close()

  await page.clock.runFor(10_000)
  await expect(page.getByRole('checkbox', { name: 'leite' })).toBeVisible()
  await expect(campo).toHaveValue('meio digitado')
  await expect(campo).toBeFocused()
})

test('Compras abre no índice: cada lista guarda os seus itens, a contagem segue, segurar a linha ou o lápis da tela da lista a edita e a vazia se apaga', async ({ page }) => {
  await page.goto('?tela=listas')
  const linha = (nome: string) => page.getByRole('button', { name: nome, exact: true })
  await expect(linha('Mercado')).toBeVisible()
  await expect(linha('Diversos')).toHaveAccessibleDescription('0 em aberto')

  // Uma lista nova: nome, ícone e cor.
  await page.getByRole('button', { name: '+ Nova lista' }).click()
  const nova = page.getByRole('form', { name: 'Nova lista' })
  await nova.getByRole('textbox', { name: 'Nome da lista' }).fill('Farmácia')
  await nova.getByRole('group', { name: 'Ícone' }).getByRole('button', { name: '💊' }).click()
  await nova.getByRole('group', { name: 'Cor' }).getByRole('button', { name: 'Rosa' }).click()
  await nova.getByRole('button', { name: 'Criar lista' }).click()
  await expect(nova).toHaveCount(0)
  await expect(linha('Farmácia')).toHaveAccessibleDescription('0 em aberto')

  // Um item em Diversos fica só nela.
  await abrirCompras(page, 'Diversos')
  await expect(page.getByRole('heading', { name: 'Diversos', exact: true })).toBeVisible()
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('pilha AA')
  await campo.press('Enter')
  await expect(page.getByRole('list', { name: 'A comprar' }).getByRole('checkbox', { name: 'pilha AA' })).toBeVisible()
  await voltar(page).click()
  await expect(linha('Diversos')).toHaveAccessibleDescription('1 em aberto')
  await expect(linha('Mercado')).toHaveAccessibleDescription('0 em aberto')
  await abrirCompras(page, 'Mercado')
  await expect(page.getByRole('region', { name: 'Itens da lista' })).toContainText('A lista está vazia.')
  await voltar(page).click()

  // No índice não há lápis (df-2cxyr): segurar a linha abre a edição sem abrir a lista; a com itens não oferece apagar.
  const indice = page.getByRole('heading', { name: 'Compras', exact: true })
  await expect(page.getByRole('button', { name: /^Editar / })).toHaveCount(0)
  const edicaoDiversos = await segurarParaEditar(page, linha('Diversos'), 'Diversos')
  await expect(indice).toBeVisible()
  await expect(edicaoDiversos.getByRole('button', { name: 'Apagar lista' })).toHaveCount(0)
  await edicaoDiversos.getByRole('button', { name: 'Fechar' }).click()
  await expect(edicaoDiversos).toHaveCount(0)

  // Na tela da lista, o lápis a edita: o nome novo fica no alto; a vazia se apaga e volta ao índice.
  await abrirCompras(page, 'Farmácia')
  await page.getByRole('button', { name: 'Editar Farmácia' }).click()
  const edicao = page.getByRole('form', { name: 'Editar Farmácia' })
  await edicao.getByRole('textbox', { name: 'Nome da lista' }).fill('Remédios')
  await edicao.getByRole('button', { name: 'Salvar' }).click()
  await expect(page.getByRole('heading', { name: 'Remédios', exact: true })).toBeVisible()
  await expect(page.getByRole('form', { name: /^Editar / })).toHaveCount(0)
  await page.getByRole('button', { name: 'Editar Remédios' }).click()
  await page.getByRole('button', { name: 'Apagar lista' }).click()
  await expect(indice).toBeVisible()
  await expect(linha('Remédios')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

// O índice das Listas e a tela de uma lista (df-q0f5n.5): cada pessoa e os dois começam com uma lista
// "Desejos", a migração das três partes de antes.
const voltar = (p: Page) => p.getByRole('button', { name: 'Voltar para as listas' })
const linhaDaLista = (p: Page, grupo: string, nome = 'Desejos') =>
  p.getByRole('region', { name: grupo, exact: true }).getByRole('button', { name: nome, exact: true })
const itensDaLista = (p: Page) => p.getByRole('region', { name: 'Itens da lista' })
const abertosDe = (p: Page) => p.getByRole('list', { name: 'Abertos', exact: true })

/** Abre a lista <nome> do grupo <grupo> do índice, voltando a ele antes quando outra lista está aberta. */
async function abrirLista(p: Page, grupo: string, nome = 'Desejos') {
  if (await voltar(p).isVisible()) await voltar(p).click()
  await linhaDaLista(p, grupo, nome).click()
  await expect(p.getByRole('heading', { name: nome, exact: true })).toBeVisible()
  await expect(itensDaLista(p).getByText('Carregando…')).toHaveCount(0)
}

test('nas Listas, cria um desejo dos dois com um texto e um link, move para a lista da ana, marca realizado e apaga', async ({ page }) => {
  const LINK = 'https://exemplo.invalid/bicicleta'
  await esvaziarDesejos(page)
  // Montada e escondida, a tela das listas não pede nada antes de ser aberta.
  const pedidosDesejos: string[] = []
  page.on('request', r => { if (new URL(r.url()).pathname.startsWith('/api/desejos')) pedidosDesejos.push(r.url()) })
  await abrirNoMes(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  expect(pedidosDesejos).toEqual([])
  await page.getByRole('navigation', { name: 'Módulos' }).getByRole('button', { name: 'Listas', exact: true }).click()
  await page.getByRole('navigation', { name: 'Tipos de lista' }).getByRole('button', { name: 'Desejos', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Desejos', exact: true })).toBeVisible()
  await expect(page).toHaveURL(/tela=listas&tipo=desejos/)

  // O índice: um grupo por pessoa e o dos dois, cada um com a sua lista "Desejos".
  for (const grupo of ['De ana', 'De beto', 'Dos dois']) await expect(linhaDaLista(page, grupo)).toBeVisible()
  await abrirLista(page, 'Dos dois')
  await expect(page.getByRole('banner').getByText('Nós dois', { exact: true })).toBeVisible()
  const regiao = itensDaLista(page)
  await expect(regiao).toContainText('Nenhum item aqui ainda.')

  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('bicicleta')
  await campo.press('Enter')
  await expect(campo).toHaveValue('')
  const titulo = abertosDe(page).getByRole('button', { name: 'bicicleta', exact: true })
  await expect(titulo).toBeVisible()

  // Tocar abre o desejo: a descrição e o link, cada um na sua parte (df-haihx); o link ganha "https://".
  await titulo.click()
  await expect(titulo).toHaveAttribute('aria-expanded', 'true')
  // Aberto, o desejo só mostra; o Editar traz os campos (df-zfrqh).
  await expect(page.getByRole('textbox', { name: 'Nova descrição' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  const nota = page.getByRole('textbox', { name: 'Nova descrição' })
  await nota.fill('a azul, aro 29')
  await nota.press('Enter')
  const descricao = page.getByRole('list', { name: 'Descrição de bicicleta' })
  await expect(descricao.getByRole('listitem')).toHaveText(['a azul, aro 29'])
  await page.getByRole('textbox', { name: 'Novo link' }).fill(LINK.replace('https://', ''))
  await page.getByRole('button', { name: 'Incluir' }).click()
  const anotacoes = page.getByRole('list', { name: 'Links de bicicleta' })
  await expect(anotacoes.getByRole('link')).toHaveCount(1)
  await expect(descricao.getByRole('listitem')).toHaveCount(1)

  // O endereço é um link que abre em outra aba, com o texto sem "https://"; não é seguido (o domínio .invalid não existe).
  const link = anotacoes.getByRole('link', { name: 'exemplo.invalid/bicicleta', exact: true })
  await expect(link).toHaveAttribute('href', LINK)
  await expect(link).toHaveAttribute('target', '_blank')
  await expect(link).toHaveAttribute('rel', 'noopener noreferrer')

  // Alvos de toque de pelo menos 44 px, e a tela cabe na largura do iPhone.
  for (const alvo of [voltar(page), titulo, link, page.getByRole('button', { name: `Apagar a anotação ${LINK}` }),
    page.getByRole('button', { name: 'Anotar' }), page.getByRole('button', { name: 'Incluir' }), page.getByRole('combobox', { name: /^Mover para/ }),
    page.getByRole('combobox', { name: /^Prioridade/ }), page.getByRole('button', { name: 'Realizado' }),
    page.getByRole('button', { name: 'Apagar item' }), page.getByRole('button', { name: 'Pronto' })]) {
    const caixa = (await alvo.boundingBox())!
    expect(Math.min(caixa.width, caixa.height)).toBeGreaterThanOrEqual(44)
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  // Recarregar volta ao índice; a lista guardou o desejo, com o link.
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Desejos', exact: true })).toBeVisible()
  await abrirLista(page, 'Dos dois')
  // Fechado, o desejo mostra só o título: nem a descrição nem o link.
  await expect(titulo).toBeVisible()
  await expect(page.getByRole('link')).toHaveCount(0)
  await expect(page.getByText('a azul, aro 29')).toHaveCount(0)
  // Aberto, mostra a descrição e o link, sem campos nem apagar.
  await titulo.click()
  await expect(anotacoes.getByRole('link')).toHaveAttribute('href', LINK)
  await expect(descricao.getByRole('listitem')).toHaveText(['a azul, aro 29'])
  const cartao = abertosDe(page).getByRole('listitem').filter({ has: titulo })
  for (const campo of [cartao.getByRole('textbox'), cartao.getByRole('combobox'), cartao.getByRole('button', { name: /^Apagar / })]) {
    await expect(campo).toHaveCount(0)
  }
  await page.getByRole('button', { name: 'Editar', exact: true }).click()

  // Mover para a lista da ana (cada destino com o seu dono, as três se chamam "Desejos"): some daqui e aparece lá.
  await page.getByRole('combobox', { name: /^Mover para/ }).selectOption({ label: 'Desejos · ana' })
  await expect(regiao).toContainText('Nenhum item aqui ainda.')
  await abrirLista(page, 'De ana')
  await titulo.click()
  await expect(anotacoes.getByRole('listitem')).toHaveCount(1)
  await expect(descricao.getByRole('listitem')).toHaveCount(1)
  // O servidor guardou a mudança: recarregada, a página ainda o mostra na lista da ana.
  await page.reload()
  await abrirLista(page, 'De ana')
  await expect(titulo).toBeVisible()

  // Realizado: sai dos abertos e fica no arquivo recolhido, de onde é apagado.
  await titulo.click()
  await page.getByRole('button', { name: 'Realizado' }).click()
  await expect(regiao).toContainText('Nenhum item em aberto.')
  const realizados = page.getByRole('list', { name: 'Realizados' })
  await expect(realizados).toBeHidden()
  // A tela mostra a mudança no toque, antes de a fila a guardar e mandar: recarregar espera o servidor a ter.
  await expect.poll(async () => ((await (await page.request.get('api/desejos')).json()) as { desejos: { realizado: boolean }[] }).desejos.map(d => d.realizado)).toEqual([true])
  await page.reload()
  await abrirLista(page, 'De ana')
  await expect(regiao).toContainText('Nenhum item em aberto.')
  await page.getByText('Realizados (1)').click()
  const realizado = realizados.getByRole('button', { name: 'bicicleta', exact: true })
  await expect(realizado).toBeVisible()
  await realizado.click()
  await expect(page.getByRole('button', { name: 'Desmarcar realizado' })).toBeVisible()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  // Apagar não pergunta (df-d0b9v): o desejo some e o aviso oferece Desfazer, que o devolve.
  await page.getByRole('button', { name: 'Apagar item' }).click()
  await expect(regiao).toContainText('Nenhum item aqui ainda.')
  await expect(page.getByText('Realizados (1)')).toHaveCount(0)
  await page.getByRole('status').filter({ hasText: '“bicicleta” foi apagado' }).getByRole('button', { name: 'Desfazer' }).click()
  await page.getByText('Realizados (1)').click()
  await expect(realizado).toBeVisible()
  // Sem Desfazer, sair da lista leva o apagar ao servidor.
  await realizado.click()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  await page.getByRole('button', { name: 'Apagar item' }).click()
  await expect(page.getByText('Realizados (1)')).toHaveCount(0)
  const apagou = page.waitForResponse(r => r.request().method() === 'DELETE' && new URL(r.url()).pathname.startsWith('/api/desejos/'),
    { timeout: 3000 })   // bem antes do fim do aviso (8 s): é a saída que manda
  await voltar(page).click()
  expect((await apagou).status()).toBe(204)
  await page.reload()
  await abrirLista(page, 'De ana')
  await expect(regiao).toContainText('Nenhum item aqui ainda.')
  await abrirLista(page, 'Dos dois')
  await expect(regiao).toContainText('Nenhum item aqui ainda.')
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('nas Listas, cria uma lista dos dois, fixa, abre, adiciona um item, volta, arquiva e a acha nas arquivadas; uma escondida do caio não chega a ele e, vazia, se apaga', async ({ page, browser, baseURL }) => {
  // Um nome desta rodada: o CI repete o teste no mesmo banco, e a lista arquivada de uma rodada fica.
  const nome = `Cinema ${Math.random().toString(36).slice(2, 8)}`
  await page.goto('?tela=listas&tipo=desejos')
  await expect(linhaDaLista(page, 'Dos dois')).toBeVisible()
  await page.getByRole('button', { name: '+ Nova lista' }).click()
  const nova = page.getByRole('form', { name: 'Nova lista' })
  const criar = nova.getByRole('button', { name: 'Criar lista' })
  await expect(criar).toBeDisabled()
  await nova.getByRole('textbox', { name: 'Nome da lista' }).fill(nome)
  await nova.getByRole('group', { name: 'Ícone' }).getByRole('button', { name: '🎬' }).click()
  await nova.getByRole('group', { name: 'Cor' }).getByRole('button', { name: 'Verde' }).click()
  // Numa lista de quem cria, dá para escondê-la de outra pessoa; numa dos dois, não.
  await expect(nova.getByRole('combobox', { name: 'Escondida de' })).toBeVisible()
  await nova.getByRole('combobox', { name: 'De quem' }).selectOption({ label: 'Nós dois' })
  await expect(nova.getByRole('combobox', { name: 'Escondida de' })).toHaveCount(0)
  for (const alvo of [criar, nova.getByRole('button', { name: 'Cancelar' }), nova.getByRole('button', { name: 'Verde' }),
    nova.getByRole('button', { name: '🎬' })]) {
    expect(await menorLado(alvo)).toBeGreaterThanOrEqual(44)
  }
  expect(await cabeNaLargura(page)).toBe(true)
  await criar.click()
  await expect(nova).toHaveCount(0)
  const cinema = linhaDaLista(page, 'Dos dois', nome)
  await expect(cinema).toBeVisible()

  // Fixar (segurando a linha: o índice não tem lápis) leva a lista para o alto, com o dono no nome (as fixadas
  // não estão agrupadas por dono).
  await expect(page.getByRole('button', { name: /^Editar / })).toHaveCount(0)
  await (await segurarParaEditar(page, cinema, nome)).getByRole('button', { name: 'Fixar no alto' }).click()
  const fixada = linhaDaLista(page, 'Fixadas', `${nome} · Nós dois`)
  await expect(fixada).toBeVisible()
  await expect(cinema).toHaveCount(0)

  // Abre, adiciona um item (lista dos dois: sem presente-surpresa) e volta.
  await fixada.click()
  await expect(page.getByRole('heading', { name: nome, exact: true })).toBeVisible()
  const novo = page.getByRole('textbox', { name: 'Novo item' })
  await novo.fill('filme de domingo')
  await novo.press('Enter')
  const filme = abertosDe(page).getByRole('button', { name: 'filme de domingo', exact: true })
  await filme.click()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Apagar item' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Vou dar este' })).toHaveCount(0)
  await voltar(page).click()
  await expect(fixada).toBeVisible()
  await expect(fixada).toHaveAccessibleDescription('1 em aberto')

  // Arquivar pelo ícone com lápis da tela da lista (df-shar0) tira a lista do alto e a recolhe nas arquivadas;
  // com um item, ela não se apaga.
  await fixada.click()
  await page.getByRole('button', { name: `Editar ${nome}` }).click()
  const edicao = page.getByRole('form', { name: `Editar ${nome}` })
  await expect(edicao.getByRole('button', { name: 'Apagar lista' })).toHaveCount(0)
  await edicao.getByRole('button', { name: 'Arquivar' }).click()
  await expect(edicao).toHaveCount(0)
  await voltar(page).click()
  await expect(page.getByRole('heading', { name: 'Desejos', exact: true })).toBeVisible()
  await expect(fixada).toHaveCount(0)
  const arquivadas = page.getByRole('list', { name: 'Arquivadas' })
  await expect(arquivadas).toBeHidden()
  // A mudança numa lista espera na fila (df-4x4ht.14): a página só recarrega com ela já no servidor.
  const noServidor = async () =>
    ((await (await page.request.get('api/desejos/listas')).json()) as { listas: { nome: string; arquivada: boolean }[] }).listas
  await expect.poll(async () => (await noServidor()).find(l => l.nome === nome)?.arquivada).toBe(true)
  await page.reload()
  await page.getByText(/^Arquivadas \(\d+\)$/).click()
  await expect(arquivadas.getByRole('button', { name: `${nome} · Nós dois`, exact: true })).toBeVisible()

  // Uma lista da ana escondida do caio: a linha diz de quem, e o caio nem a recebe; vazia, ela se apaga.
  await page.getByRole('button', { name: '+ Nova lista' }).click()
  await nova.getByRole('textbox', { name: 'Nome da lista' }).fill('Surpresa')
  await nova.getByRole('combobox', { name: 'Escondida de' }).selectOption({ label: 'caio' })
  await criar.click()
  const surpresa = linhaDaLista(page, 'De ana', 'Surpresa')
  await expect(surpresa).toHaveAccessibleDescription(/sem caio/)
  await expect.poll(async () => (await noServidor()).map(l => l.nome)).toContain('Surpresa')
  const doCaio = await browser.newContext({ baseURL })
  await entrar(doCaio, soDesejos)
  const vistasPeloCaio = (await (await doCaio.request.get('api/desejos/listas')).json()).listas as { nome: string }[]
  expect(vistasPeloCaio.map(l => l.nome)).not.toContain('Surpresa')
  await doCaio.close()
  await (await segurarParaEditar(page, surpresa, 'Surpresa')).getByRole('button', { name: 'Apagar lista' }).click()
  await expect(surpresa).toHaveCount(0)
  await expect.poll(async () => (await noServidor()).map(l => l.nome)).not.toContain('Surpresa')
  await page.reload()
  await expect(linhaDaLista(page, 'De ana')).toBeVisible()
  await expect(surpresa).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('nas Listas, um item de prioridade alta sobe na lista e mostra o rótulo', async ({ page }) => {
  // Títulos desta rodada: o CI repete o teste no mesmo banco.
  const rodada = Math.random().toString(36).slice(2, 8)
  const [antigo, novo] = ['bicicleta', 'patins'].map(t => `${t} ${rodada}`)
  const titulos = async () => abertosDe(page).locator(':scope > li > button').allTextContents()
  const cartaoDe = (titulo: string) =>
    abertosDe(page).getByRole('listitem').filter({ has: page.getByRole('button', { name: titulo, exact: true }) })
  await page.goto('?tela=listas&tipo=desejos')
  await abrirLista(page, 'Dos dois')
  for (const titulo of [antigo, novo]) {
    await page.getByRole('textbox', { name: 'Novo item' }).fill(titulo)
    await page.getByRole('textbox', { name: 'Novo item' }).press('Enter')
    await expect(abertosDe(page).getByRole('button', { name: titulo, exact: true })).toBeVisible()
  }
  // O mais novo vem em cima; com prioridade alta, o antigo passa à frente e mostra ícone e rótulo.
  expect((await titulos()).map(t => t.trim()).filter(t => t === antigo || t === novo)).toEqual([novo, antigo])
  await abertosDe(page).getByRole('button', { name: antigo, exact: true }).click()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  const prioridade = page.getByRole('combobox', { name: 'Prioridade' })
  expect(await menorLado(prioridade)).toBeGreaterThanOrEqual(44)
  await prioridade.selectOption({ label: '★★★ Alta' })
  await expect(cartaoDe(antigo).getByRole('paragraph').filter({ hasText: 'Prioridade alta' })).toBeVisible()
  await expect.poll(async () => (await titulos()).map(t => t.trim()).filter(t => t === antigo || t === novo)).toEqual([antigo, novo])
  await page.reload()
  await abrirLista(page, 'Dos dois')
  await expect(cartaoDe(antigo).getByRole('paragraph').filter({ hasText: 'Prioridade alta' })).toBeVisible()
  await expect(cartaoDe(novo).getByRole('paragraph')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('nas Listas, "Meus presentes" no alto junta o que eu marquei, por pessoa, e conta quantos faltam dar', async ({ page }) => {
  const rodada = Math.random().toString(36).slice(2, 8)
  const relogio = `relógio ${rodada}`
  const entrada = page.getByRole('button', { name: 'Meus presentes', exact: true })
  // Quantos faltam dar segundo a entrada: o CI repete o teste no mesmo banco, então conta a diferença.
  const aDar = async () => {
    const texto = (await entrada.textContent()) ?? ''
    return texto.includes('nada a dar') ? 0 : Number(/(\d+) a dar/.exec(texto)![1])
  }

  // A ana marca "Vou dar este" num desejo do beto.
  await page.goto('?tela=listas&tipo=desejos')
  await expect(entrada).toBeVisible()
  const antes = await aDar()
  await abrirLista(page, 'De beto')
  // O desejo ainda espera na fila quando ela toca em "Vou dar este": a marca entra na fila atrás dele (df-4x4ht.18),
  // e o servidor não responde que o desejo não existe.
  let soltarCriacao = () => {}
  const criacaoPresa = new Promise<void>(soltar => { soltarCriacao = soltar })
  await page.route('**/api/desejos', async r => {
    if (r.request().method() === 'POST') await criacaoPresa
    await r.fallback()
  })
  const marca = page.waitForRequest(r => r.method() === 'PUT' && r.url().endsWith('/presente'))
  await page.getByRole('textbox', { name: 'Novo item' }).fill(relogio)
  await page.getByRole('textbox', { name: 'Novo item' }).press('Enter')
  await abertosDe(page).getByRole('button', { name: relogio, exact: true }).click()
  const cartao = abertosDe(page).getByRole('listitem').filter({ has: page.getByRole('button', { name: relogio, exact: true }) })
  await cartao.getByRole('button', { name: 'Vou dar este' }).click()
  const noServidor = ((await (await page.request.get('api/desejos')).json()) as { desejos: { titulo: string }[] }).desejos
  expect(noServidor.map(d => d.titulo)).not.toContain(relogio)   // o desejo ainda não chegou
  soltarCriacao()
  await marca
  await expect(cartao.getByText('Você vai dar')).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.unroute('**/api/desejos')
  await page.getByRole('button', { name: 'Voltar para as listas' }).click()

  // A entrada fica no alto, antes das seções, e conta um a mais.
  await expect.poll(aDar).toBe(antes + 1)
  const alto = (await entrada.boundingBox())!.y
  expect(alto).toBeLessThan((await page.getByRole('heading', { level: 2 }).first().boundingBox())!.y)
  expect((await entrada.boundingBox())!.height).toBeGreaterThanOrEqual(44)

  // A tela: o presente na seção do beto, falta dar; "Dei" o passa a dado e a conta desce.
  await entrada.click()
  await expect(page.getByRole('heading', { name: 'Meus presentes', level: 1 })).toBeVisible()
  const doBeto = page.getByRole('list', { name: 'Para beto' })
  const item = doBeto.getByRole('listitem').filter({ hasText: relogio })
  await expect(item).toContainText('Falta dar')
  await item.getByRole('button', { name: `Dei ${relogio}` }).click()
  await expect(item).toContainText('Dei ·')
  await expect(item.getByRole('button', { name: `Ainda não dei ${relogio}` })).toBeVisible()
  expect(await cabeNaLargura(page)).toBe(true)
  await page.reload()
  await expect(entrada).toBeVisible()
  await expect.poll(aDar).toBe(antes)
  await entrada.click()
  await expect(item).toContainText('Dei ·')

  // "Ainda não dei" volta; o voltar leva ao índice, que conta de novo.
  await item.getByRole('button', { name: `Ainda não dei ${relogio}` }).click()
  await expect(item).toContainText('Falta dar')
  await page.getByRole('button', { name: 'Voltar para as listas' }).click()
  await expect.poll(aDar).toBe(antes + 1)

  // Movido para a lista de outro dono, o desejo perde a marca no servidor: a tela não a mostra nem enquanto a
  // mudança espera na fila (df-4x4ht.13), e a conta desce.
  let soltarMudanca = () => {}
  const mudancaPresa = new Promise<void>(soltar => { soltarMudanca = soltar })
  await page.route('**/api/desejos/*', async r => {
    if (r.request().method() === 'PATCH') await mudancaPresa
    await r.fallback()
  })
  await abrirLista(page, 'De beto')
  await abertosDe(page).getByRole('button', { name: relogio, exact: true }).click()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  await page.getByRole('combobox', { name: /^Mover para/ }).selectOption({ label: 'Desejos · caio' })
  await abrirLista(page, 'De caio')
  await abertosDe(page).getByRole('button', { name: relogio, exact: true }).click()
  await expect(cartao.getByRole('button', { name: 'Vou dar este' })).toBeVisible()
  await expect(cartao.getByText('Você vai dar')).toHaveCount(0)
  await page.getByRole('button', { name: 'Voltar para as listas' }).click()
  await expect.poll(aDar).toBe(antes)
  const mudancaFeita = page.waitForResponse(r => r.request().method() === 'PATCH')   // antes de o teste apagar o desejo
  soltarMudanca()
  await mudancaFeita
  await page.unroute('**/api/desejos/*')

  // Some da conta quando o desejo é apagado (limpa a rodada).
  const desejos = (await (await page.request.get('api/desejos')).json()).desejos as { id: string; titulo: string }[]
  expect((await page.request.delete(`api/desejos/${desejos.find(d => d.titulo === relogio)!.id}`)).status()).toBe(204)
  await page.reload()
  await expect(entrada).toBeVisible()
  await expect.poll(aDar).toBe(antes)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

type DesejoVisto = { titulo: string; de_quem: string | null; presente: unknown }

test('o presente-surpresa: caio marca "Vou dar este" e depois "Dei" num desejo da ana, e a página da ana nunca recebe a marca', async ({ page, browser, baseURL }) => {
  // Tudo o que /api/desejos responde à página da ana, para conferir no fim que nenhum desejo dela traz a marca.
  const respostasDaAna: Promise<{ desejos?: DesejoVisto[] } & Partial<DesejoVisto>>[] = []
  page.on('response', r => {
    if (new URL(r.url()).pathname.startsWith('/api/desejos') && r.status() !== 204) respostasDaAna.push(r.json())
  })
  const idDaAna = (await (await page.request.get('api/eu')).json()).id as string
  // Títulos desta rodada: o CI repete o teste no mesmo banco, e cada conferência olha só o cartão do item.
  const rodada = Math.random().toString(36).slice(2, 8)
  const [bicicleta, viagem, livro] = ['bicicleta', 'viagem', 'livro'].map(t => `${t} ${rodada}`)
  const desejoEm = (p: Page, titulo: string) => abertosDe(p).getByRole('button', { name: titulo, exact: true })
  const cartaoDe = (p: Page, titulo: string) => abertosDe(p).getByRole('listitem').filter({ has: p.getByRole('button', { name: titulo, exact: true }) })
  const botoesDoPresente = (p: Page, titulo: string) =>
    cartaoDe(p, titulo).getByRole('button', { name: /^(Vou dar este|Dei|Ainda não dei|Não vou mais dar)$/ })
  const criar = async (p: Page, grupo: string, titulo: string) => {
    await abrirLista(p, grupo)
    await p.getByRole('textbox', { name: 'Novo item' }).fill(titulo)
    await p.getByRole('textbox', { name: 'Novo item' }).press('Enter')
    await expect(desejoEm(p, titulo)).toBeVisible()
  }

  // A ana cria um desejo dela, um dos dois e um do beto. No dela e no dos dois não há botão; no do beto, ela marca.
  await page.goto('?tela=listas&tipo=desejos')
  await criar(page, 'De ana', bicicleta)
  await desejoEm(page, bicicleta).click()
  await expect(page.getByRole('button', { name: 'Realizado' })).toBeVisible()
  await expect(botoesDoPresente(page, bicicleta)).toHaveCount(0)
  await criar(page, 'Dos dois', viagem)
  await desejoEm(page, viagem).click()
  await expect(page.getByRole('button', { name: 'Realizado' })).toBeVisible()
  await expect(botoesDoPresente(page, viagem)).toHaveCount(0)
  await criar(page, 'De beto', livro)
  await desejoEm(page, livro).click()
  await cartaoDe(page, livro).getByRole('button', { name: 'Vou dar este' }).click()
  await expect(cartaoDe(page, livro).getByText('Você vai dar')).toBeVisible()

  // O caio, no contexto dele, marca o desejo da ana.
  const contexto = await browser.newContext({ baseURL })
  await entrar(contexto, soDesejos)
  const caio = await contexto.newPage()
  vigiar(caio, baseURL!)
  await caio.goto('?tela=listas&tipo=desejos')
  await expect(linhaDaLista(caio, 'De caio')).toBeVisible()
  await abrirLista(caio, 'De ana')
  await desejoEm(caio, bicicleta).click()
  await expect(cartaoDe(caio, bicicleta).getByText(/vai dar/)).toHaveCount(0)
  const vouDar = cartaoDe(caio, bicicleta).getByRole('button', { name: 'Vou dar este' })
  const caixa = (await vouDar.boundingBox())!
  expect(Math.min(caixa.width, caixa.height)).toBeGreaterThanOrEqual(44)
  await vouDar.click()
  await expect(cartaoDe(caio, bicicleta).getByText('Você vai dar')).toBeVisible()
  await expect(cartaoDe(caio, bicicleta).getByRole('button', { name: 'Não vou mais dar' })).toBeVisible()
  await expect(vouDar).toHaveCount(0)
  await caio.reload()
  await abrirLista(caio, 'De ana')
  await expect(desejoEm(caio, bicicleta)).toBeVisible()
  await expect(cartaoDe(caio, bicicleta).getByText('Você vai dar')).toBeVisible()

  // O segundo passo: o caio deu o presente; "Dei" fica guardado e só volta por "Ainda não dei".
  await desejoEm(caio, bicicleta).click()
  await cartaoDe(caio, bicicleta).getByRole('button', { name: 'Dei', exact: true }).click()
  await expect(cartaoDe(caio, bicicleta).getByText('Você deu')).toBeVisible()
  await expect(cartaoDe(caio, bicicleta).getByRole('button', { name: 'Ainda não dei' })).toBeVisible()
  await expect(cartaoDe(caio, bicicleta).getByRole('button', { name: 'Não vou mais dar' })).toHaveCount(0)
  await caio.reload()
  await abrirLista(caio, 'De ana')
  await expect(cartaoDe(caio, bicicleta).getByText('Você deu')).toBeVisible()

  // A marca da ana no desejo do beto: o caio vê quem vai dar e não tem como desmarcar nem marcar.
  await abrirLista(caio, 'De beto')
  await desejoEm(caio, livro).click()
  await expect(cartaoDe(caio, livro).getByText('ana vai dar')).toBeVisible()
  await expect(caio.getByRole('button', { name: 'Realizado' })).toBeVisible()
  await expect(botoesDoPresente(caio, livro)).toHaveCount(0)
  // Num desejo dos dois, também nenhum botão.
  await abrirLista(caio, 'Dos dois')
  await desejoEm(caio, viagem).click()
  await expect(caio.getByRole('button', { name: 'Realizado' })).toBeVisible()
  await expect(botoesDoPresente(caio, viagem)).toHaveCount(0)

  // A ana recarrega: o desejo dela está lá, sem marca e sem botão.
  await page.reload()
  await abrirLista(page, 'De ana')
  await desejoEm(page, bicicleta).click()
  await expect(page.getByRole('button', { name: 'Realizado' })).toBeVisible()
  await expect(cartaoDe(page, bicicleta).getByText(/vai dar|deu/)).toHaveCount(0)
  await expect(botoesDoPresente(page, bicicleta)).toHaveCount(0)

  // O caio volta a "vou dar" e desmarca: a marca some e o botão volta.
  await abrirLista(caio, 'De ana')
  await desejoEm(caio, bicicleta).click()
  await cartaoDe(caio, bicicleta).getByRole('button', { name: 'Ainda não dei' }).click()
  await expect(cartaoDe(caio, bicicleta).getByText('Você vai dar')).toBeVisible()
  await cartaoDe(caio, bicicleta).getByRole('button', { name: 'Não vou mais dar' }).click()
  await expect(vouDar).toBeVisible()
  await expect(cartaoDe(caio, bicicleta).getByText(/vai dar|deu/)).toHaveCount(0)
  await expect(caio.getByRole('alert')).toHaveCount(0)
  await contexto.close()

  // Nenhuma resposta que a página da ana recebeu traz a marca num desejo dela (nem num dos dois).
  const vistos = (await Promise.all(respostasDaAna)).flatMap(c => c.desejos ?? [c as DesejoVisto])
  const dela = vistos.filter(d => d.de_quem === idDaAna || d.de_quem === null)
  expect(dela.map(d => d.titulo)).toContain(bicicleta)
  expect(dela.filter(d => d.presente !== null)).toEqual([])
  expect(vistos.some(d => d.titulo === livro && d.presente !== null)).toBe(true)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

// Um "a página voltou a ficar visível" (o iPhone desbloqueado): a Lista relê.
const recusa = (status: number, detalhe: string) =>
  ({ status, contentType: 'application/json', body: JSON.stringify({ detail: detalhe }) })
const menorLado = async (alvo: Locator) => {
  const caixa = (await alvo.boundingBox())!
  return Math.min(caixa.width, caixa.height)
}
// O prazo do aviso de Desfazer (DURACAO de src/desfazer.tsx), para adiantar o relógio até o fim dele.
const AVISO_DE_DESFAZER = 8000
const cabeNaLargura = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)

test('nas Listas, o campo do item novo espera os desejos da lista chegarem, e aí o Enter põe o desejo na tela (df-js3pv, df-4x4ht.13)', async ({ page }) => {
  let soltar = () => {}
  const solto = new Promise<void>(r => { soltar = r })
  await page.goto('?tela=listas&tipo=desejos')
  await expect(linhaDaLista(page, 'De ana')).toBeVisible()
  // Só a leitura da tela da lista fica presa: a do índice já voltou.
  await page.route(u => u.pathname === '/api/desejos', async r => {
    if (r.request().method() === 'GET') await solto
    await r.fallback()
  })
  await linhaDaLista(page, 'De ana').click()
  const novo = page.getByRole('textbox', { name: 'Novo item' })
  // Sem a lista na tela o desejo não teria como ir para a fila: o campo não aceita texto até ela chegar.
  await expect(itensDaLista(page).getByText('Carregando…')).toBeVisible()
  await expect(novo).toBeDisabled()
  soltar()
  await novo.fill('rede de dormir')
  await novo.press('Enter')
  await expect(novo).toHaveValue('')
  await expect(abertosDe(page).getByRole('button', { name: 'rede de dormir', exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('nas Listas, um título recusado aparece nas recusadas e o cartão volta ao de antes, um título e um endereço longos cabem, e os Realizados recolhem ao trocar de lista', async ({ page }) => {
  const LONGO = `${'desejo-'.repeat(28)}fim!`   // 200 caracteres sem espaço
  const ENDERECO = `https://exemplo.invalid/${'a'.repeat(300)}`
  await esvaziarDesejos(page)
  await page.goto('?tela=listas&tipo=desejos')
  const abertos = abertosDe(page)
  const realizados = page.getByRole('list', { name: 'Realizados' })
  const novo = page.getByRole('textbox', { name: 'Novo item' })
  const criar = async (titulo: string) => {
    await novo.fill(titulo)
    await novo.press('Enter')
    await expect(abertos.getByRole('button', { name: titulo, exact: true })).toBeVisible()
  }
  const realizar = async (titulo: string) => {
    await abertos.getByRole('button', { name: titulo, exact: true }).click()
    await page.getByRole('button', { name: 'Realizado', exact: true }).click()
    await expect(abertos.getByRole('button', { name: titulo, exact: true })).toHaveCount(0)
  }

  // Um realizado na lista dos dois, para ela ter o seu arquivo (recolhido).
  await abrirLista(page, 'Dos dois')
  await criar('cinema ao ar livre')
  await realizar('cinema ao ar livre')
  await expect(realizados).toBeHidden()

  await abrirLista(page, 'De ana')
  await criar('violão')
  await abertos.getByRole('button', { name: 'violão', exact: true }).click()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  const campoTitulo = page.getByRole('textbox', { name: 'Título' })
  const salvar = page.getByRole('button', { name: 'Salvar' })
  await expect(campoTitulo).toHaveValue('violão')

  // O servidor recusa o título que a fila manda (df-4x4ht.13): o cartão volta ao de antes, e a recusa aparece no
  // alto, com o que era e o motivo, até a pessoa dispensar.
  await page.route('**/api/desejos/*', r => (r.request().method() === 'PATCH' ? r.fulfill(recusa(422, 'o servidor recusou')) : r.fallback()))
  await campoTitulo.fill('violão de nylon')
  await salvar.click()
  const recusada = page.getByText('Chamar violão de violão de nylon', { exact: true })
  await expect(recusada).toBeVisible()
  await expect(page.getByText('Não foi feito: o servidor recusou')).toBeVisible()
  await expect(abertos.getByRole('button', { name: 'violão', exact: true })).toBeVisible()
  await expect(campoTitulo).toHaveValue('violão')
  await page.getByRole('button', { name: 'Dispensar', exact: true }).click()
  await expect(recusada).toHaveCount(0)
  await page.unrouteAll()
  await campoTitulo.fill('violão de nylon')
  await salvar.click()
  await expect(abertos.getByRole('button', { name: 'violão de nylon', exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)

  // Um título no limite e um endereço comprido, sem espaço para quebrar: a tela ainda cabe.
  await campoTitulo.fill(LONGO)
  await salvar.click()
  const longo = abertos.getByRole('button', { name: LONGO, exact: true })
  await expect(longo).toBeVisible()
  const nota = page.getByRole('textbox', { name: 'Novo link' })
  await nota.fill(ENDERECO)
  await nota.press('Enter')
  const anotacoes = page.getByRole('list', { name: `Links de ${LONGO}` })
  await expect(anotacoes.getByRole('link')).toHaveCount(1)
  expect(await cabeNaLargura(page)).toBe(true)

  // O aviso de Desfazer de um título longo cabe, com o botão de 44 px; Desfazer devolve o desejo.
  expect(await menorLado(salvar)).toBeGreaterThanOrEqual(44)
  await page.getByRole('button', { name: 'Apagar item' }).click()
  const desfazer = page.getByRole('status').filter({ hasText: 'foi apagado' }).getByRole('button', { name: 'Desfazer' })
  expect(await menorLado(desfazer)).toBeGreaterThanOrEqual(44)
  expect(await cabeNaLargura(page)).toBe(true)
  await desfazer.click()
  await longo.click()   // apagar fechou o cartão; o desejo volta fechado
  // Só para ver, o endereço comprido aparece encurtado, com o endereço inteiro no href.
  await expect(anotacoes.getByRole('link')).toHaveText(`exemplo.invalid/${'a'.repeat(23)}…`)
  await expect(anotacoes.getByRole('link')).toHaveAttribute('href', ENDERECO)
  await page.getByRole('button', { name: 'Editar', exact: true }).click()

  // A tela mostra a mudança no toque, antes de a fila a guardar e mandar: recarregar espera o servidor a ter.
  const noServidor = async () => {
    const { desejos } = (await (await page.request.get('api/desejos')).json()) as { desejos: { titulo: string; realizado: boolean; anotacoes: unknown[] }[] }
    const { realizado, anotacoes } = desejos.find(d => d.titulo === LONGO)!
    return { realizado, anotacoes: anotacoes.length }
  }

  // Apagar uma anotação vale também depois de recarregar.
  await page.getByRole('button', { name: `Apagar a anotação ${ENDERECO}` }).click()
  await expect(anotacoes).toHaveCount(0)
  await expect.poll(noServidor).toEqual({ realizado: false, anotacoes: 0 })
  await page.reload()
  await abrirLista(page, 'De ana')
  await expect(longo).toBeVisible()
  await expect(anotacoes).toHaveCount(0)

  // Realizado e aberto o arquivo desta lista, a outra lista mostra o seu ainda recolhido.
  await realizar(LONGO)
  const arquivo = page.getByText('Realizados (1)')
  expect(await menorLado(arquivo)).toBeGreaterThanOrEqual(44)
  await arquivo.click()
  await expect(realizados.getByRole('button', { name: LONGO, exact: true })).toBeVisible()
  await abrirLista(page, 'Dos dois')
  await expect(page.getByText('Realizados (1)')).toBeVisible()
  await expect(realizados).toBeHidden()

  // Desmarcar realizado devolve o desejo aos abertos, e o servidor guarda.
  await abrirLista(page, 'De ana')
  await page.getByText('Realizados (1)').click()
  await realizados.getByRole('button', { name: LONGO, exact: true }).click()
  await page.getByRole('button', { name: 'Desmarcar realizado' }).click()
  await expect(longo).toBeVisible()
  await expect.poll(noServidor).toEqual({ realizado: false, anotacoes: 0 })
  await page.reload()
  await abrirLista(page, 'De ana')
  await expect(longo).toBeVisible()
  await expect(page.getByText('Realizados (1)')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
  // O 422 de propósito aparece no console do navegador; só ele é esperado.
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 422'))
})

test('no Safari do iPhone fora da tela de início, que não guarda a fila, um título e uma descrição recusados nos Desejos ficam no campo e o desejo que não se apagou volta, com o aviso (df-4x4ht.13)', async ({ page }) => {
  // Só lá o navigator.standalone é false (src/guarda/leitura.ts::podeGuardar): a mudança vai direto ao servidor.
  await page.clock.install()   // o apagar de um desejo espera o fim do aviso de Desfazer: o teste o adianta
  await page.addInitScript(() => Object.defineProperty(navigator, 'standalone', { value: false }))
  await esvaziarDesejos(page)
  await page.goto('?tela=listas&tipo=desejos')
  await abrirLista(page, 'De ana')
  const abertos = abertosDe(page)
  const novo = page.getByRole('textbox', { name: 'Novo item' })
  await novo.fill('violão')
  await novo.press('Enter')
  await abertos.getByRole('button', { name: 'violão', exact: true }).click()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()

  // O título: o cartão volta ao de antes e o campo fica com o que foi digitado, que o salvar seguinte manda.
  const campoTitulo = page.getByRole('textbox', { name: 'Título' })
  const salvar = page.getByRole('button', { name: 'Salvar' })
  await page.route('**/api/desejos/*', r => (r.request().method() === 'PATCH' ? r.fulfill(recusa(422, 'o servidor recusou')) : r.fallback()))
  await campoTitulo.fill('violão de nylon')
  await salvar.click()
  await expect(page.getByRole('alert')).toContainText('o servidor recusou')
  await expect(campoTitulo).toHaveValue('violão de nylon')
  await expect(abertos.getByRole('button', { name: 'violão', exact: true })).toBeVisible()
  await page.unrouteAll()
  await salvar.click()
  await expect(abertos.getByRole('button', { name: 'violão de nylon', exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)

  // A descrição: sai do cartão e o texto volta ao campo.
  const descricao = page.getByRole('list', { name: 'Descrição de violão de nylon' })
  const nota = page.getByRole('textbox', { name: 'Nova descrição' })
  await page.route('**/api/desejos/*/anotacoes', r => r.fulfill(recusa(422, 'o servidor recusou')))
  await nota.fill('de cordas novas')
  await nota.press('Enter')
  await expect(page.getByRole('alert')).toContainText('o servidor recusou')
  await expect(nota).toHaveValue('de cordas novas')
  await expect(descricao).toHaveCount(0)
  await page.unrouteAll()
  await nota.press('Enter')
  await expect(descricao.getByRole('listitem')).toHaveText('de cordas novas')
  await expect(nota).toHaveValue('')
  await expect(page.getByText(/a enviar/)).toHaveCount(0)

  // O apagar: acabado o aviso de Desfazer sem o servidor aceitar, o desejo volta à lista, com o aviso.
  const violao = abertos.getByRole('button', { name: 'violão de nylon', exact: true })
  await page.route('**/api/desejos/*', r => (r.request().method() === 'DELETE' ? r.fulfill(recusa(503, 'sem rede')) : r.fallback()))
  await page.mouse.move(0, 0)   // o ponteiro em cima do aviso de Desfazer pararia o prazo dele (df-nqbkm)
  // A descrição foi direto ao servidor, e até a tela reler o botão fica desligado: a tecla, ao contrário do clique,
  // não espera por ele.
  const apagarItem = page.getByRole('button', { name: 'Apagar item' })
  await expect(apagarItem).toBeEnabled()
  await apagarItem.press('Enter')
  await expect(violao).toHaveCount(0)
  await page.clock.fastForward(AVISO_DE_DESFAZER)
  await expect(page.getByRole('alert')).toContainText('sem rede')
  await expect(violao).toBeVisible()
  await page.unrouteAll()
  problemas = problemas.filter(p => !/^console: Failed to load resource: the server responded with a status of (422|503)/.test(p))
})

test('sem rede, na Lista e nos Desejos o apagar espera na fila e sai quando a rede volta', async ({ page }) => {
  await page.clock.install()   // o apagar de um desejo espera o fim do aviso de Desfazer: o teste o adianta
  const semRede = (caminho: string) => page.route(caminho, r => r.fulfill(recusa(503, 'sem rede')))
  const ficaNaFila = () => page.waitForResponse(r => r.request().method() === 'DELETE' && r.status() === 503)
  const desejosNoServidor = async () =>
    ((await (await page.request.get('api/desejos')).json()) as { desejos: { titulo: string }[] }).desejos.map(d => d.titulo)

  await page.goto('?tela=listas')
  await abrirCompras(page)
  const item = page.getByRole('textbox', { name: 'Novo item' })
  await item.fill('sal grosso')
  await item.press('Enter')
  const sal = page.getByRole('checkbox', { name: 'sal grosso' })
  await expect(sal).toBeVisible()
  await expect.poll(() => comprasNoServidor(page)).toEqual(['sal grosso'])   // o acrescentar saiu da fila
  // A Lista tem cópia e fila (df-4x4ht.11): sem rede o apagar não volta atrás, espera na fila.
  await semRede('**/api/lista/**')
  const ficouNaFila = ficaNaFila()
  await page.getByRole('button', { name: 'Apagar sal grosso' }).click()
  await expect(sal).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
  await ficouNaFila   // a fila tentou, sem rede, e guarda a mudança: só agora a rede volta
  await page.unrouteAll()
  expect(await comprasNoServidor(page)).toEqual(['sal grosso'])
  await voltarAVer(page)   // o app volta à frente: a fila sai
  await expect.poll(() => comprasNoServidor(page)).toEqual([])
  await expect(sal).toHaveCount(0)

  await page.getByRole('button', { name: 'Voltar para as listas' }).click()   // a linha dos tipos fica no índice
  await page.getByRole('navigation', { name: 'Tipos de lista' }).getByRole('button', { name: 'Desejos', exact: true }).click()
  await abrirLista(page, 'De ana')   // os desejos já vieram
  const novo = page.getByRole('textbox', { name: 'Novo item' })
  await novo.fill('rede de descanso')
  await novo.press('Enter')
  const rede = abertosDe(page).getByRole('button', { name: 'rede de descanso', exact: true })
  await expect.poll(desejosNoServidor).toContain('rede de descanso')   // o acrescentar saiu da fila
  await rede.click()
  await page.getByRole('button', { name: 'Editar', exact: true }).click()
  // O botão "Apagar item" fica onde o aviso de Desfazer nasce: depois de um clique o Chromium dá o ponteiro por
  // entrado no aviso, que para o prazo dele enquanto o ponteiro está em cima (src/desfazer.tsx), e o relógio
  // adiantado não o terminava (df-nqbkm). O teste aciona o botão pelo teclado, com o ponteiro longe.
  const apagarItem = async () => {
    await page.mouse.move(0, 0)
    await page.getByRole('button', { name: 'Apagar item' }).press('Enter')
  }
  // Os Desejos também têm cópia e fila (df-4x4ht.13): acabado o aviso de Desfazer, o apagar espera na fila.
  await semRede('**/api/desejos**')
  const desejoNaFila = ficaNaFila()
  await apagarItem()
  await expect(rede).toHaveCount(0)
  await page.clock.fastForward(AVISO_DE_DESFAZER)
  await desejoNaFila
  await expect(rede).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.unrouteAll()
  expect(await desejosNoServidor()).toContain('rede de descanso')
  await voltarAVer(page)
  await expect.poll(desejosNoServidor).not.toContain('rede de descanso')
  await expect(rede).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 503'))
})

const voltarAVer = (page: Page) => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))

test('na Lista, uma releitura sem resposta mantém os itens, da cópia, com o aviso de sem rede, e um toque não volta atrás com uma leitura velha', async ({ page }) => {
  await page.goto('?tela=listas')
  await abrirCompras(page)
  const itens = page.getByRole('region', { name: 'Itens da lista' })
  await expect(itens).toContainText('A lista está vazia.')
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await campo.fill('fermento')
  const releu = Promise.all(['itens', 'listas', 'historico'].map(parte =>
    page.waitForResponse(r => r.request().method() === 'GET' && r.url().endsWith(`/api/lista/${parte}`))))
  await campo.press('Enter')
  const aComprar = page.getByRole('list', { name: 'A comprar' })
  const fermento = page.getByRole('checkbox', { name: 'fermento' })
  await expect(aComprar.getByRole('checkbox', { name: 'fermento' })).toBeVisible()
  await expect.poll(() => comprasNoServidor(page)).toEqual(['fermento'])   // a fila saiu: a tela volta a ler do servidor
  await releu   // e leu: uma resposta ainda a caminho, chegando depois do corte, apagava o aviso de sem rede

  // A rede ainda acordando: a releitura fica sem resposta. A lista tem cópia (df-4x4ht.11): os itens ficam, da
  // cópia, e quem diz que falta rede é o canto do cabeçalho, não um aviso de erro.
  // Toda leitura fica sem resposta, como sem rede: uma só que respondesse apagava o aviso (a casca relê os
  // avisos das finanças na mesma hora em que a lista relê).
  const leitura = '**/api/lista/itens'
  const todaLeitura = '**/api/**'
  await page.route(todaLeitura, r => (r.request().method() === 'GET' ? r.abort() : r.fallback()))
  const falhou = page.waitForEvent('requestfailed', r => r.url().endsWith('/api/lista/itens'))
  await voltarAVer(page)
  await falhou
  const cabecalho = page.locator('header').filter({ visible: true })
  await expect(cabecalho.getByText('Sem rede', { exact: true })).toBeVisible()
  await expect(aComprar.getByRole('checkbox', { name: 'fermento' })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Tentar de novo' })).toHaveCount(0)

  // A rede voltou: uma releitura boa tira o aviso do canto.
  await page.unroute(todaLeitura)
  await voltarAVer(page)
  await expect(cabecalho.getByText('Sem rede', { exact: true })).toHaveCount(0)
  await expect(fermento).not.toBeChecked()

  // Uma leitura pedida antes do toque e respondida depois dele (com a lista de antes) não desfaz a
  // marca. A marca fica presa no caminho até a conferência, para a leitura velha chegar antes dela.
  let soltarVelha!: () => void
  let soltarMarca!: () => void
  const velhaSolta = new Promise<void>(ok => { soltarVelha = ok })
  const marcaSolta = new Promise<void>(ok => { soltarMarca = ok })
  let leituras = 0
  await page.route(leitura, async r => {
    if (r.request().method() !== 'GET' || ++leituras > 1) return r.fallback()
    const resposta = await r.fetch()
    await velhaSolta
    await r.fulfill({ response: resposta })
  })
  await page.route('**/api/lista/itens/*', async r => {
    if (r.request().method() === 'PATCH') await marcaSolta
    await r.fallback()
  })
  await voltarAVer(page)
  await expect.poll(() => leituras).toBe(1)
  await fermento.click()
  await expect(fermento).toBeChecked()
  const velha = page.waitForResponse(r => r.url().endsWith('/api/lista/itens') && r.request().method() === 'GET')
  soltarVelha()
  await velha
  await page.waitForTimeout(300)   // a resposta velha já foi lida e descartada
  await expect(fermento).toBeChecked({ timeout: 0 })
  soltarMarca()
  await expect(page.getByRole('list', { name: 'Comprados' }).getByRole('checkbox', { name: 'fermento' })).toBeChecked()
  await page.unrouteAll()

  await page.getByRole('button', { name: 'Limpar comprados' }).click()
  await expect(itens).toContainText('A lista está vazia.')
  await expect(page.getByRole('alert')).toHaveCount(0)
  // O pedido cortado de propósito aparece no console do navegador; só ele é esperado.
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: net::ERR_FAILED'))
})

test('na Lista, a primeira leitura que falha oferece Tentar de novo, o item que o servidor recusa aparece nas recusadas, desmarcar volta o item e duas adições não esperam o servidor', async ({ page }) => {
  // A primeira leitura do aparelho, a do índice, demora ("Carregando…", anunciado) e falha: o estado de erro com
  // "Tentar de novo". A tela de uma lista lê as mesmas partes: aberta depois, tem a cópia do que o índice leu
  // (df-4x4ht.12).
  let soltarLeitura!: () => void
  const leituraSolta = new Promise<void>(ok => { soltarLeitura = ok })
  await page.route('**/api/lista/itens', async r => {
    if (r.request().method() !== 'GET') return r.fallback()
    await leituraSolta
    await r.fulfill(recusa(503, 'sem rede'))
  })
  await page.goto('?tela=listas')
  await expect(page.getByRole('status').filter({ hasText: 'Carregando…' })).toBeVisible()
  soltarLeitura()
  await expect(page.getByText('Não foi possível carregar as listas: sem rede')).toBeVisible()
  await page.unrouteAll()
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await abrirCompras(page)
  const itens = page.getByRole('region', { name: 'Itens da lista' })
  await expect(itens).toContainText('A lista está vazia.')

  // O servidor recusa o item que a fila manda (df-4x4ht.11): ele sai da lista, e a recusa aparece no alto, com o
  // que era e o motivo, até a pessoa dispensar.
  const campo = page.getByRole('textbox', { name: 'Novo item' })
  await page.route('**/api/lista/itens', r => (r.request().method() === 'POST'
    ? r.fulfill(recusa(422, 'o item não pode ter quebra de linha'))
    : r.fallback()))
  await campo.fill('queijo minas')
  await campo.press('Enter')
  const recusada = page.getByText('Acrescentar queijo minas', { exact: true })
  await expect(recusada).toBeVisible()
  await expect(page.getByText('Não foi feito: o item não pode ter quebra de linha')).toBeVisible()
  await expect(itens).toContainText('A lista está vazia.')
  await page.getByRole('button', { name: 'Dispensar', exact: true }).click()
  await expect(recusada).toHaveCount(0)
  await page.unrouteAll()
  await campo.fill('queijo minas')
  await campo.press('Enter')
  const aComprar = page.getByRole('list', { name: 'A comprar' })
  const queijo = page.getByRole('checkbox', { name: 'queijo minas' })
  await expect(aComprar.getByRole('checkbox', { name: 'queijo minas' })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)

  // Marcar e desmarcar: o item volta para "A comprar", sem a marca.
  await queijo.click()
  const comprados = page.getByRole('list', { name: 'Comprados' })
  await expect(comprados.getByRole('checkbox', { name: 'queijo minas' })).toBeChecked()
  await queijo.click()
  await expect(aComprar.getByRole('checkbox', { name: 'queijo minas' })).not.toBeChecked()
  await expect(comprados).toHaveCount(0)

  // Duas adições com o servidor demorando: as duas aparecem no toque, a tela não fica ocupada, e a fila as manda
  // uma de cada vez, na ordem em que foram feitas.
  const soltas: (() => void)[] = []
  await page.route('**/api/lista/itens', async r => {
    if (r.request().method() !== 'POST') return r.fallback()
    await new Promise<void>(ok => soltas.push(ok))
    await r.fallback()
  })
  for (const texto of ['pão de forma', 'manteiga']) {
    await campo.fill(texto)
    await campo.press('Enter')
  }
  await expect(page.getByRole('checkbox', { name: 'pão de forma' })).toBeVisible()
  await expect(page.getByRole('checkbox', { name: 'manteiga' })).toBeVisible()
  await expect(queijo).toBeEnabled()
  await expect.poll(() => soltas.length).toBe(1)
  expect(await comprasNoServidor(page)).toEqual(['queijo minas'])
  soltas[0]()
  await expect.poll(() => soltas.length).toBe(2)
  soltas[1]()
  await expect.poll(() => comprasNoServidor(page)).toEqual(['manteiga', 'pão de forma', 'queijo minas'])
  await page.unrouteAll()
  // O 503 e o 422 de propósito aparecem no console do navegador; só eles são esperados.
  problemas = problemas.filter(p => !/^console: Failed to load resource: the server responded with a status of (503|422)/.test(p))
})

// Aplica pela rota de verdade o que outro teste deixou pendente e espera a execução acabar.
async function aplicarPendentes(page: Page) {
  if (!(await (await page.request.get('api/financas/edicoes')).json()).pendente) return
  const pedido = await page.request.post('api/financas/aplicar')
  expect(pedido.status()).toBe(202)
  const { run_id } = await pedido.json()
  await expect.poll(async () => (await (await page.request.get(`api/financas/aplicar/${run_id}?esperar=30`)).json()).state,
    { timeout: 150_000 }).toBe('success')
}

test('corrige a categoria de uma transação, aplica e vê a categoria nova', async ({ page }) => {
  // Um aplicar em curso nunca vira dois (df-8x0m.23.13.10): toque duplo e recarregar não pedem outro.
  const pedidosAplicar: string[] = []
  const acompanhados: string[] = []
  let leiturasDoResumo = 0
  page.on('request', r => {
    const caminho = new URL(r.url()).pathname
    if (r.method() === 'POST' && caminho.endsWith('/api/financas/aplicar')) pedidosAplicar.push(caminho)
    if (r.method() === 'GET' && caminho.includes('/api/financas/aplicar/')) acompanhados.push(caminho)
    if (r.method() === 'GET' && caminho.endsWith('/api/financas/resumo')) leiturasDoResumo++
  })
  // O CI repete este teste no mesmo banco, depois de outros que deixam edições pendentes: começa sem nenhuma.
  await aplicarPendentes(page)
  await semColeta(page)
  await abrirNoMes(page, 'Transações')
  const linha = linhas(page).first()
  const categoria = linha.locator('[data-campo="categoria"]')
  const antes = await categoria.innerText()
  await expect(pendencia(page)).toHaveCount(0)

  await linha.getByRole('button').first().click()
  const escolha = linha.getByLabel('Categoria')
  const opcoes = await escolha.locator('option:not([disabled])').allInnerTexts()
  const nova = opcoes.find(o => o !== antes)!
  await escolha.selectOption(nova)
  await linha.getByRole('button', { name: 'Salvar' }).click()

  await expect(pendencia(page)).toBeVisible()
  await expect(linha).toContainText(`→ ${nova} (falta aplicar)`)
  await expect(categoria).toHaveText(antes)   // a tabela publicada só muda no aplicar

  // O aviso e o aplicar valem para o módulo todo: aparecem também com o Resumo aberto.
  const partes = page.getByRole('navigation', { name: 'Partes de Finanças' })
  await partes.getByRole('button', { name: 'Resumo' }).click()
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()
  await expect(pendencia(page)).toBeVisible()
  await page.getByRole('button', { name: 'Aplicar', exact: true }).dblclick()
  await expect(page.getByRole('status')).toContainText('Aplicando')
  await expect.poll(() => acompanhados.length).toBeGreaterThan(0)
  const antesDeRecarregar = acompanhados.length
  await page.reload()
  // A página recarregada volta a seguir a execução guardada, sem oferecer "Aplicar".
  await expect.poll(() => acompanhados.length).toBeGreaterThan(antesDeRecarregar)
  await expect(page.getByRole('button', { name: 'Aplicar', exact: true })).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()
  const leiturasAntesDoFim = leiturasDoResumo
  await expect(page.getByRole('status')).toHaveCount(0, { timeout: 150_000 })
  // O Resumo aberto relê quando o aplicar termina.
  await expect.poll(() => leiturasDoResumo).toBeGreaterThan(leiturasAntesDoFim)
  await expect(page.getByRole('region', { name: 'Totais do mês' })).toBeVisible()
  await partes.getByRole('button', { name: 'Transações' }).click()
  expect(pedidosAplicar).toHaveLength(1)
  expect(new Set(acompanhados).size).toBe(1)
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(pendencia(page)).toHaveCount(0)
  await expect(categoria).toHaveText(nova)
  await expect(linha).toContainText('corrigida')
  await expect(linha).not.toContainText('falta aplicar')

  await recarregar(page, 'Transações')
  await expect(linhas(page).first().locator('[data-campo="categoria"]')).toHaveText(nova)
  await expect(pendencia(page)).toHaveCount(0)
})

test('nas Categorias, cria, muda e apaga uma categoria e uma regra, e a pendência aparece sem recarregar', async ({ page }) => {
  await semColeta(page)   // o único status da tela é o do aplicar
  await page.clock.install()   // o apagar espera o fim do aviso de Desfazer: o teste o adianta
  await abrirParte(page, 'Categorias')
  await expect(page.getByRole('heading', { name: 'Categorias', exact: true })).toBeVisible()
  const regras = page.getByRole('region', { name: 'Regras', exact: true })
  const dicionario = page.getByRole('region', { name: 'Dicionário de categorias' })
  const aba = (nome: string) => page.getByRole('group', { name: 'Listas das categorias' }).getByRole('button', { name: new RegExp(`^${nome}`) })
  // Uma lista por vez (df-hncv6): as categorias primeiro, e o Adicionar acima da lista.
  await expect(aba('Categorias')).toHaveAttribute('aria-pressed', 'true')
  await expect(regras).toHaveCount(0)
  const adicionar = (await dicionario.getByRole('button', { name: 'Adicionar categoria' }).boundingBox())!
  const primeira = (await dicionario.getByRole('listitem').first().boundingBox())!
  expect(adicionar.y + adicionar.height).toBeLessThanOrEqual(primeira.y)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  // Categoria: criar. A faixa de pendência aparece sem recarregar a página (repetido no mesmo banco, o
  // CI já a encontra lá: as edições da rodada anterior seguem pendentes até um Aplicar).
  await dicionario.getByRole('button', { name: 'Adicionar categoria' }).click()
  await dicionario.getByLabel('Subcategoria').fill('Subcat e2e')
  await dicionario.getByLabel('Categoria', { exact: true }).fill('Grupo e2e')
  const tipo = dicionario.getByLabel('Tipo')
  await tipo.selectOption({ index: 1 })
  const tipoEscolhido = await tipo.inputValue()
  await dicionario.getByRole('button', { name: 'Salvar' }).click()
  const categoria = (nome: string) => dicionario.getByRole('button', { name: new RegExp(`^${nome}`) })
  await expect(categoria('Subcat e2e')).toContainText(`Grupo e2e · ${tipoEscolhido}`)
  await expect(pendencia(page)).toBeVisible()

  // Categoria: mudar o nome e o grupo.
  await categoria('Subcat e2e').click()
  await dicionario.getByLabel('Subcategoria').fill('Subcat e2e 2')
  await dicionario.getByLabel('Categoria', { exact: true }).fill('Grupo e2e 2')
  await dicionario.getByRole('button', { name: 'Salvar' }).click()
  await expect(categoria('Subcat e2e 2')).toContainText('Grupo e2e 2')
  await expect(categoria('Subcat e2e$')).toHaveCount(0)

  // Regra: criar (a resposta traz o efeito), mudar o padrão.
  await aba('Regras').click()
  await expect(dicionario).toHaveCount(0)
  await regras.getByRole('button', { name: 'Adicionar regra' }).click()
  await regras.getByLabel('Padrão na descrição').fill('padraoe2eqq')
  await regras.getByLabel('Subcategoria').selectOption('Subcat e2e 2')
  await regras.getByRole('button', { name: 'Salvar' }).click()
  await expect(regras.getByRole('status')).toContainText('Nenhuma transação tem esse padrão por enquanto.')
  const regra = (padrao: string) => regras.getByRole('button', { name: new RegExp(`^${padrao}`) })
  await expect(regra('padraoe2eqq')).toContainText('Subcat e2e 2')
  await regra('padraoe2eqq').click()
  await regras.getByLabel('Padrão na descrição').fill('padraoe2eqq2')
  await regras.getByRole('button', { name: 'Salvar' }).click()
  await expect(regra('padraoe2eqq2')).toBeVisible()

  // Recarregar traz o que ficou gravado.
  await recarregar(page, 'Categorias')
  await expect(categoria('Subcat e2e 2')).toBeVisible()
  await aba('Regras').click()
  await expect(regra('padraoe2eqq2')).toBeVisible()

  // Apagar não pergunta (df-d0b9v): a linha some e o aviso oferece Desfazer, que a devolve.
  await regra('padraoe2eqq2').click()
  await regras.getByRole('button', { name: 'Apagar' }).click()
  await expect(regra('padraoe2eqq2')).toHaveCount(0)
  // O número da aba é o das linhas à vista: a regra que espera o Desfazer não conta.
  await expect(aba('Regras')).toHaveText(`Regras ${await regras.getByRole('listitem').count()}`)
  await page.getByRole('status').filter({ hasText: 'Regra apagada: padraoe2eqq2' }).getByRole('button', { name: 'Desfazer' }).click()
  await expect(regra('padraoe2eqq2')).toBeVisible()
  await regra('padraoe2eqq2').click()
  await regras.getByRole('button', { name: 'Apagar' }).click()
  await expect(regra('padraoe2eqq2')).toHaveCount(0)

  // O aviso da categoria toma o lugar do da regra, que vai ao servidor; o da categoria vai quando termina.
  const apagou = (tipo: string) =>
    page.waitForResponse(r => r.request().method() === 'DELETE' && new URL(r.url()).pathname.startsWith(`/api/financas/${tipo}/`))
  const regraApagada = apagou('regras')
  await aba('Categorias').click()
  await categoria('Subcat e2e 2').click()
  await dicionario.getByRole('button', { name: 'Apagar' }).click()
  expect((await regraApagada).status()).toBe(204)
  await expect(categoria('Subcat e2e 2')).toHaveCount(0)
  const categoriaApagada = apagou('categorias')
  await page.clock.fastForward(AVISO_DE_DESFAZER)
  expect((await categoriaApagada).status()).toBe(204)
  await recarregar(page, 'Categorias')
  await expect(dicionario.getByRole('listitem').first()).toBeVisible()
  await expect(categoria('Subcat e2e 2')).toHaveCount(0)
  await aba('Regras').click()
  await expect(regras).toBeVisible()
  await expect(regra('padraoe2eqq2')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)

  // O que mudou: as três mudanças da categoria, da mais nova à mais velha, com quem as fez (df-1jt6e).
  await irParaParte(page, 'O que mudou')
  const mudancas = page.getByRole('region', { name: 'O que mudou' }).getByRole('listitem').filter({ hasText: 'Subcat e2e' })
  await expect(mudancas.first()).toContainText(`Apagou a categoria Subcat e2e 2 (Grupo e2e 2, ${tipoEscolhido})`)
  await expect(mudancas.nth(1)).toContainText(`Mudou a categoria Subcat e2e (Grupo e2e, ${tipoEscolhido}) → Subcat e2e 2 (Grupo e2e 2, ${tipoEscolhido})`)
  await expect(mudancas.nth(2)).toContainText(`Criou a categoria Subcat e2e (Grupo e2e, ${tipoEscolhido})`)
  await expect(mudancas.first()).toContainText(` · ${login.nome}`)

  // Aplicar tira a pendência, e o teste pode rodar de novo no mesmo servidor (o CI repete o teste mudado).
  await page.getByRole('button', { name: 'Aplicar', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('Aplicando')
  await expect(page.getByRole('status')).toHaveCount(0, { timeout: 150_000 })
  await expect(pendencia(page)).toHaveCount(0)
})

test('nas Categorias, a recusa do servidor fica no formulário e a lista vazia diz que não há nada', async ({ page }) => {
  await page.route('**/api/financas/edicoes', r => r.fulfill({
    json: { versao: 0, versao_aplicada: null, pendente: false, correcoes: [], categorias: [], regras: [], tipos: ['Fixo'] },
  }))
  await page.route('**/api/financas/categorias', r => r.fulfill({ status: 409, json: { detail: 'já existe' } }))
  await abrirParte(page, 'Categorias')
  const abas = page.getByRole('group', { name: 'Listas das categorias' })
  await abas.getByRole('button', { name: 'Regras 0' }).click()
  await expect(page.getByText('Nenhuma regra ainda.')).toBeVisible()
  await abas.getByRole('button', { name: 'Categorias 0' }).click()
  await expect(page.getByText('Nenhuma categoria ainda.')).toBeVisible()
  const dicionario = page.getByRole('region', { name: 'Dicionário de categorias' })
  await dicionario.getByRole('button', { name: 'Adicionar categoria' }).click()
  await expect(dicionario.getByRole('button', { name: 'Salvar' })).toBeDisabled()
  await dicionario.getByLabel('Subcategoria').fill('A')
  await dicionario.getByLabel('Categoria', { exact: true }).fill('B')
  await dicionario.getByLabel('Tipo').selectOption('Fixo')
  await dicionario.getByRole('button', { name: 'Salvar' }).click()
  await expect(dicionario.getByRole('alert')).toHaveText('já existe')
  await expect(dicionario.getByLabel('Subcategoria')).toHaveValue('A')
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 409'))
})

// Depois dos testes das Categorias, que deixam edições por aplicar: este também deixa (a versão sobe a cada
// gravação), e o de corrigir uma transação, acima, começa sem nenhuma.
test('nas Transações, cada dia tem a sua soma, segurar uma linha liga a seleção, e a categoria de duas muda de uma vez e é desfeita', async ({ page }) => {
  type Correcao = { transacao_id: string; subcategoria: string }
  const correcoes = async () => ((await (await page.request.get('api/financas/edicoes')).json()).correcoes as Correcao[])
    .map(c => `${c.transacao_id}=${c.subcategoria}`).sort((a, b) => a.localeCompare(b))
  const { transacoes } = await (await page.request.get('api/financas/transacoes')).json() as
    { transacoes: { id: string; date: string; amount_signed: number }[] }
  const antes = await correcoes()

  await abrirParte(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  // O primeiro dia da lista: o cabeçalho diz o dia e a soma das linhas dele.
  const dia = transacoes[0].date.slice(0, 10)
  const doDia = transacoes.filter(t => t.date.slice(0, 10) === dia)
  const soma = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(doDia.reduce((s, t) => s + t.amount_signed, 0))
  const cabecalho = transacoesNaTela(page).getByRole('heading').first()
  await expect(cabecalho).toContainText(`${dia.slice(8, 10)}/${dia.slice(5, 7)}`)
  await expect(cabecalho).toContainText(soma)
  await expect(transacoesNaTela(page).getByRole('list').first().getByRole('listitem')).toHaveCount(doDia.length)

  // Segurar o botão parado numa linha liga a seleção com ela marcada; o clique de quando ele sobe não a desmarca.
  const toque = (n: number) => linhas(page).nth(n).getByRole('button').first()
  await toque(0).hover()   // rola até a linha: com o aviso de edições por aplicar ela começa debaixo da barra de módulos
  await page.mouse.down()
  const selecao = page.getByRole('region', { name: 'Seleção' })
  await expect(selecao).toContainText('1 selecionada')
  await page.mouse.up()
  await expect(toque(0)).toHaveAttribute('aria-pressed', 'true')
  await toque(1).click()
  await expect(selecao).toContainText('2 selecionadas')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  // A barra fica inteira acima da barra de módulos.
  const barra = (await selecao.boundingBox())!
  const modulos = (await page.getByRole('navigation', { name: 'Módulos' }).boundingBox())!
  expect(barra.y + barra.height).toBeLessThanOrEqual(modulos.y)

  // Uma categoria em que nenhuma das duas está, nem pela correção nem pelas regras: as duas mudam.
  const escolha = selecao.getByLabel('Nova categoria')
  const publicadas = await Promise.all([0, 1].map(n => linhas(page).nth(n).locator('[data-campo="categoria"]').innerText()))
  const nova = (await escolha.locator('option:not([disabled])').allInnerTexts())
    .find(o => !publicadas.includes(o) && !antes.some(c => c.endsWith(`=${o}`)))!
  await escolha.selectOption(nova)
  await selecao.getByRole('button', { name: 'Mudar' }).click()
  const aviso = page.getByRole('region', { name: 'Lote' })
  await expect(aviso).toContainText(`2 transações mudadas para ${nova}.`)
  await expect(selecao).toHaveCount(0)
  for (const n of [0, 1]) await expect(linhas(page).nth(n)).toContainText(`→ ${nova} (falta aplicar)`)
  await expect(pendencia(page)).toBeVisible()
  expect(await correcoes()).not.toEqual(antes)

  // Desfazer devolve as correções ao que eram, no servidor também.
  await aviso.getByRole('button', { name: 'Desfazer' }).click()
  await expect(aviso).toHaveCount(0)
  for (const n of [0, 1]) await expect(linhas(page).nth(n)).not.toContainText(`→ ${nova}`)
  expect(await correcoes()).toEqual(antes)
})

test('nos Investimentos, a soma é o Investido do Resumo, e o apelido de um holding é gravado, fica ao recarregar e é tirado', async ({ page }) => {
  await abrirParte(page, 'Investimentos')
  await expect(page.getByRole('heading', { name: 'Investimentos', exact: true })).toBeVisible()
  const lista = page.getByRole('region', { name: 'Investimentos', exact: true })
  const itens = lista.getByRole('listitem')
  await expect(itens.first()).toBeVisible()
  expect(await itens.count()).toBeGreaterThan(1)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  // O total é a soma dos holdings que contam, e o mesmo número que o servidor dá.
  const publicados = await (await page.request.get('api/financas/investimentos')).json()
  const total = (await page.getByRole('region', { name: 'Total investido' }).innerText()).replace(/\s/g, ' ')
  const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(publicados.investido).replace(/\s/g, ' ')
  expect(total).toContain(reais)
  await expect(itens).toHaveCount(publicados.holdings.length)

  // Dar um apelido: a linha mostra o apelido, avisa que vale depois do Aplicar, e a pendência aparece sem recarregar.
  const primeiro = itens.first()
  const nome = await primeiro.getByRole('button').first().locator('span span').first().innerText()
  await primeiro.getByRole('button').first().click()
  await expect(primeiro.getByRole('button', { name: 'Tirar apelido' })).toHaveCount(0)
  await expect(primeiro.getByRole('button', { name: 'Salvar' })).toBeDisabled()
  await primeiro.getByLabel('Apelido').fill('  Reserva e2e ')
  await primeiro.getByRole('button', { name: 'Salvar' }).click()
  const apelidado = itens.filter({ hasText: 'Reserva e2e' })
  await expect(apelidado).toContainText('vale depois do Aplicar')
  await expect(apelidado.getByLabel('Apelido')).toHaveCount(0)
  await expect(pendencia(page)).toBeVisible()

  // Recarregar traz o apelido gravado; abrir mostra o nome publicado, que ainda é o de antes.
  await recarregar(page, 'Investimentos')
  await expect(apelidado).toBeVisible()
  await apelidado.getByRole('button').first().click()
  await expect(apelidado.getByLabel('Apelido')).toHaveValue('Reserva e2e')
  await expect(apelidado.getByText(`Nome publicado: ${nome}`)).toBeVisible()

  // Tirar o apelido: a linha volta ao nome que o banco manda.
  await apelidado.getByRole('button', { name: 'Tirar apelido' }).click()
  await expect(lista.getByText('Reserva e2e')).toHaveCount(0)
  await expect(lista.getByText('vale depois do Aplicar')).toHaveCount(0)
  await expect(itens.filter({ hasText: nome }).first()).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('nos Investimentos, a recusa do servidor fica no formulário com o apelido digitado, e a lista vazia diz que não há nada', async ({ page }) => {
  const holding = { holding_uuid: 'holding-e2e', nome: 'CDB Fictício', apelido: null, instituicao: 'Banco Fictício', subtipo: 'CDB',
    vencimento: '2027-01-15', valor: 1234.5 }
  let holdings = [holding]
  await page.route('**/api/financas/investimentos', r => r.fulfill({ json: { holdings, investido: 0 } }))
  await page.route('**/api/financas/investimentos/apelido', r => {
    expect(r.request().postDataJSON()).toEqual({ holding_uuid: 'holding-e2e', apelido: 'Meu CDB' })
    return r.fulfill(recusa(422, 'o servidor recusou'))
  })
  await abrirParte(page, 'Investimentos')
  const lista = page.getByRole('region', { name: 'Investimentos', exact: true })
  await expect(lista.getByRole('listitem')).toContainText('Banco Fictício · CDB · vence 15/01/2027')
  await lista.getByRole('button', { name: /CDB Fictício/ }).click()
  await lista.getByLabel('Apelido').fill('Meu CDB')
  await lista.getByRole('button', { name: 'Salvar' }).click()
  await expect(lista.getByRole('alert')).toHaveText('o servidor recusou')
  await expect(lista.getByLabel('Apelido')).toHaveValue('Meu CDB')
  await expect(lista.getByRole('button', { name: 'Salvar' })).toBeEnabled()

  holdings = []
  await recarregar(page, 'Investimentos')
  await expect(page.getByText('Nenhum investimento ativo.')).toBeVisible()
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 422'))
})

test('os Investimentos que falham oferecem Tentar de novo', async ({ page }) => {
  let falha = true
  await page.route('**/api/financas/investimentos', r => (falha ? r.fulfill(recusa(503, 'tabela publicada ausente')) : r.fallback()))
  await abrirParte(page, 'Investimentos')
  await expect(page.getByRole('alert')).toContainText('Não foi possível carregar os investimentos: tabela publicada ausente')
  falha = false
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(page.getByRole('region', { name: 'Investimentos', exact: true }).getByRole('listitem').first()).toBeVisible()
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 503'))
})

// A conferência do finance_demo não tem nenhum intervalo: estes testes dão à tela as tabelas que o pipeline
// publicaria, com contas inventadas, e o servidor de mentira confere o que a tela manda no endereço.
const ATE = '2026-09-08T15:30:00.123456+00:00'   // a forma da prod: com fração de segundo
const intervaloE2e = (p: Record<string, unknown> = {}) => ({
  account_uuid: 'conta-e2e', de: '2026-09-06T12:00:00.000000+00:00', ate: ATE, coletado_em: '2026-09-08', saldo_de: 100,
  saldo_ate: 80, variacao_saldo: -20, soma_lancamentos: -140, n_lancamentos: 2, diferenca: 120,
  diferenca_acumulada: 120, estado: 'nao_fecha', explicacao: null, ...p,
})
const suspeitoE2e = {
  transaction_id: 'tx-e2e', account_uuid: 'conta-e2e', date: '2026-09-07', amount: -90, description: 'Loja Fictícia',
  status: 'POSTED', motivo: 'sumiu_da_coleta', primeira_coleta: '2026-09-07', ultima_coleta: '2026-09-08',
  n_coletas: 2, intervalo_de: '2026-09-06T12:00:00.000000+00:00', intervalo_ate: ATE, intervalo_estado: 'nao_fecha',
}
const edicoesE2e = (pendente: boolean) => ({ versao: 0, versao_aplicada: pendente ? 0 : null, pendente, correcoes: [], categorias: [], regras: [], tipos: [] })

async function servidorDeConferencia(page: Page, tabelas: { intervalos: unknown[] | null; suspeitos: unknown[] | null }) {
  const marcas: Record<string, unknown>[] = []
  const pedidos: { metodo: string; conta: string; ate: string }[] = []
  let pendente = false
  await page.route('**/api/financas/conferencia', r => r.fulfill({ json: { ...tabelas, explicacoes: marcas } }))
  await page.route('**/api/financas/explicacoes', async r => {
    const { conta, ate, motivo } = r.request().postDataJSON()
    pedidos.push({ metodo: r.request().method(), conta, ate })
    // Só o intervalo que a tabela tem: qualquer outra conta ou outro texto de instante é recusado como o servidor faz.
    if (conta !== 'conta-e2e' || ate !== ATE) return r.fulfill({ status: 422, json: { detail: 'intervalo não encontrado na conferência' } })
    if (r.request().method() === 'PUT') {
      marcas.push({ conta, ate, diferenca: 120, motivo })
      pendente = true
      return r.fulfill({ json: marcas[0] })
    }
    marcas.length = 0
    return r.fulfill({ status: 204 })
  })
  await page.route('**/api/financas/edicoes', r => r.fulfill({ json: edicoesE2e(pendente) }))
  return pedidos
}

test('na Conferência, abre um intervalo, marca e desfaz a explicação, e a pendência aparece sem recarregar', async ({ page }) => {
  const pedidos = await servidorDeConferencia(page, { intervalos: [intervaloE2e()], suspeitos: [suspeitoE2e] })
  await abrirParte(page, 'Conferência')
  await expect(page.getByRole('heading', { name: 'Conferência', exact: true })).toBeVisible()
  const resumo = page.getByRole('region', { name: 'Resumo da conferência' })
  await expect(resumo).toContainText('Diferença acumulada · conta-e2e')
  await expect(resumo).toContainText('+R$')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await expect(pendencia(page)).toHaveCount(0)

  const lista = page.getByRole('region', { name: 'Intervalos entre coletas' })
  await lista.getByRole('button').click()
  const detalhe = page.getByRole('region', { name: 'Intervalo', exact: true })
  await expect(detalhe).toContainText('Loja Fictícia')
  await expect(detalhe).toContainText('Sumiu da coleta')
  await expect(lista).toBeHidden()   // no celular o intervalo aberto toma o lugar da lista

  await detalhe.getByRole('button', { name: 'Marcar como explicado' }).click()
  await expect(detalhe.getByRole('button', { name: 'Salvar' })).toBeDisabled()
  await detalhe.getByLabel('Motivo da divergência').fill('tarifa do banco')
  await detalhe.getByRole('button', { name: 'Salvar' }).click()
  await expect(detalhe.getByText('tarifa do banco')).toBeVisible()
  await expect(detalhe.getByText('Vale depois do Aplicar.')).toBeVisible()
  await expect(pendencia(page)).toBeVisible()
  expect(await page.evaluate(() => document.activeElement?.textContent?.includes("Divergência explicada"))).toBe(true)   // o foco vai para o bloco, não para o body

  await detalhe.getByRole('button', { name: 'Desfazer' }).click()
  await expect(detalhe.getByRole('button', { name: 'Marcar como explicado' })).toBeVisible()
  await expect(detalhe.getByText('tarifa do banco')).toHaveCount(0)
  // O que a tela mandou: a conta e o instante da tabela, inteiros, nas duas gravações.
  expect(pedidos).toEqual([
    { metodo: 'PUT', conta: 'conta-e2e', ate: ATE },
    { metodo: 'DELETE', conta: 'conta-e2e', ate: ATE },
  ])

  await detalhe.getByRole('button', { name: 'Conferência', exact: true }).click()
  await expect(lista).toBeVisible()
  await expect(lista.getByRole('button')).toBeFocused()   // o foco volta ao intervalo que estava aberto
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('na Conferência, a recusa do servidor fica no formulário com o motivo digitado', async ({ page }) => {
  await servidorDeConferencia(page, { intervalos: [intervaloE2e()], suspeitos: [] })
  await page.route('**/api/financas/explicacoes', r => r.fulfill({ status: 422, json: { detail: 'esse intervalo já fecha' } }))
  await abrirParte(page, 'Conferência')
  await page.getByRole('region', { name: 'Intervalos entre coletas' }).getByRole('button').click()
  const detalhe = page.getByRole('region', { name: 'Intervalo', exact: true })
  await detalhe.getByRole('button', { name: 'Marcar como explicado' }).click()
  await detalhe.getByLabel('Motivo da divergência').fill('tarifa do banco')
  await detalhe.getByRole('button', { name: 'Salvar' }).click()
  await expect(detalhe.getByRole('alert')).toHaveText('esse intervalo já fecha')
  await expect(detalhe.getByLabel('Motivo da divergência')).toHaveValue('tarifa do banco')
  await expect(pendencia(page)).toHaveCount(0)
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 422'))
})

test('a Conferência que falha oferece Tentar de novo, e uma resposta velha não troca a que já está na tela', async ({ page }) => {
  let leituras = 0
  const velha: { soltar: () => void } = { soltar: () => {} }
  const corpo = (conta: string) => ({ intervalos: [intervaloE2e({ account_uuid: conta })], suspeitos: [], explicacoes: [] })
  // A leitura da bolinha dos Ajustes (df-fjyxz), que Finanças faz ao abrir no Resumo, não conta: só as da Conferência.
  // Ela falha também: com uma resposta dela guardada no aparelho, a Conferência mostraria a cópia no lugar do erro.
  let contando = false
  await page.route('**/api/financas/conferencia', async r => {
    if (!contando) return r.fulfill({ status: 500, json: { detail: 'quebrou' } })
    leituras += 1
    if (leituras === 1) return r.fulfill({ status: 500, json: { detail: 'quebrou' } })
    if (leituras === 2) {
      // A releitura que o toque em "Tentar de novo" pediu fica no ar até depois do aplicar.
      await new Promise<void>(ok => { velha.soltar = ok })
      return r.fulfill({ json: corpo('conta-velha') })
    }
    return r.fulfill({ json: corpo('conta-nova') })
  })
  await page.route('**/api/financas/edicoes', r => r.fulfill({ json: edicoesE2e(true) }))
  await page.route('**/api/financas/aplicar', r => r.fulfill({ status: 202, json: { run_id: '0b1f3a52-5f0e-4b2a-9d63-1f2f8f6a7c11', state: 'running' } }))
  await page.route(/\/api\/financas\/aplicar\/[^/]+$/, r => r.fulfill({ json: { run_id: '0b1f3a52-5f0e-4b2a-9d63-1f2f8f6a7c11', state: 'success', finished_at: '2026-09-08T16:00:00+00:00' } }))
  const daBolinha = page.waitForResponse(r => new URL(r.url()).pathname === '/api/financas/conferencia')
  await page.goto('')
  await (await daBolinha).finished()
  contando = true
  await irParaParte(page, 'Conferência')
  await expect(page.getByText('Não foi possível carregar a conferência: quebrou')).toBeVisible()
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect.poll(() => leituras).toBe(2)
  await page.getByRole('button', { name: 'Aplicar', exact: true }).click()   // o fim do aplicar relê: a terceira leitura
  await expect(page.getByRole('region', { name: 'Resumo da conferência' })).toContainText('conta-nova')
  const chegou = page.waitForResponse(r => new URL(r.url()).pathname === '/api/financas/conferencia' && r.ok() && leituras === 3)
  velha.soltar()
  await (await chegou).finished()
  await page.evaluate(() => new Promise(pronto => requestAnimationFrame(() => requestAnimationFrame(pronto))))   // a tela já tratou a resposta
  await expect(page.getByRole('region', { name: 'Resumo da conferência' })).toContainText('conta-nova')
  await expect(page.getByRole('region', { name: 'Resumo da conferência' })).not.toContainText('conta-velha')
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 500'))
})

test('na Conferência, num PC o resumo e a lista ficam lado a lado e abrir um intervalo não tira a lista do lugar', async ({ page }) => {
  await servidorDeConferencia(page, { intervalos: [intervaloE2e(), intervaloE2e({ account_uuid: 'conta-e2e-2', ate: '2026-09-07T15:30:00.123456+00:00', estado: 'fecha', diferenca: 0 })], suspeitos: [suspeitoE2e] })
  await page.setViewportSize({ width: 1280, height: 800 })
  await abrirParte(page, 'Conferência')
  await expect(page.getByRole('heading', { name: 'Conferência', exact: true })).toBeVisible()

  const resumo = await page.getByRole('region', { name: 'Resumo da conferência' }).boundingBox()
  const lista = page.getByRole('region', { name: 'Intervalos entre coletas' })
  const caixa = await lista.boundingBox()
  expect(caixa!.x).toBeGreaterThan(resumo!.x + resumo!.width - 1)
  expect(resumo!.width).toBeGreaterThan(480)
  const intervalo = lista.getByRole('button').first()
  await intervalo.click()
  const detalhe = page.getByRole('region', { name: 'Intervalo', exact: true })
  await expect(detalhe).toBeVisible()
  await expect(lista).toBeVisible()   // lado a lado, a lista fica
  await expect(intervalo).toBeFocused()   // o foco não sai da lista
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  const cabecalho = (await page.getByRole('banner').boundingBox())!
  expect(cabecalho.y + cabecalho.height).toBeLessThanOrEqual(192)   // o detalhe fixo (lg:top-48) fica abaixo do cabeçalho
  expect((await detalhe.boundingBox())!.y).toBeGreaterThanOrEqual(cabecalho.y + cabecalho.height)
  await detalhe.getByRole('button', { name: 'Conferência', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Resumo da conferência' })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('na Conferência, num PC o detalhe mais alto que a janela rola até o último suspeito acima da barra de módulos', async ({ page }) => {
  const muitos = Array.from({ length: 30 }, (_, n) => ({ ...suspeitoE2e, transaction_id: `tx-${n}`, description: `Loja Fictícia ${n}` }))
  await servidorDeConferencia(page, { intervalos: [intervaloE2e()], suspeitos: muitos })
  await page.setViewportSize({ width: 1280, height: 800 })
  await abrirParte(page, 'Conferência')
  await page.getByRole('region', { name: 'Intervalos entre coletas' }).getByRole('button').click()
  const detalhe = page.getByRole('region', { name: 'Intervalo', exact: true })
  const ultimo = detalhe.getByText('Loja Fictícia 29', { exact: true })
  await ultimo.scrollIntoViewIfNeeded()
  const barra = (await page.getByRole('navigation', { name: 'Módulos' }).boundingBox())!
  const caixa = (await ultimo.boundingBox())!
  expect(caixa.y + caixa.height).toBeLessThanOrEqual(barra.y)
  const borda = (await detalhe.boundingBox())!
  expect(borda.y + borda.height).toBeLessThanOrEqual(barra.y)   // o detalhe todo fica acima da barra
})

test('na Conferência, cada tabela ausente tem a sua mensagem, e a do finance_demo, sem intervalos, diz que não há nenhum', async ({ page }) => {
  await servidorDeConferencia(page, { intervalos: null, suspeitos: null })
  await abrirParte(page, 'Conferência')
  await expect(page.getByText('A conferência pelo saldo ainda não foi calculada neste workspace.')).toBeVisible()
  await expect(page.getByText('Os lançamentos suspeitos ainda não foram calculados neste workspace.')).toBeVisible()
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await abrirParte(page, 'Conferência')
  await expect(page.getByText('Nenhum intervalo ainda.')).toBeVisible()   // as rotas de verdade, sobre a tabela vazia do demo
  await expect(page.getByText('A conferência pelo saldo ainda não foi calculada')).toHaveCount(0)
})

// A diferença acumulada não soma os explicados (df-fjyxz). Fora da tolerância ela fica no tom de alerta, e a engrenagem
// e o item Conferência dos Ajustes ganham a bolinha, que o leitor de tela ouve pela descrição; explicada, nada disso.
test('na Conferência, a diferença acumulada sem os explicados fica vermelha e acende a bolinha da engrenagem e do item', async ({ page }) => {
  let intervalos = [intervaloE2e(), intervaloE2e({ ate: '2026-09-06T12:00:00+00:00', diferenca: -80, estado: 'explicado', explicacao: 'tarifa' })]
  await page.route('**/api/financas/conferencia', r => r.fulfill({ json: { intervalos, suspeitos: [], explicacoes: [] } }))
  // Uma edição pendente, para o Aplicar do fim.
  await page.route('**/api/financas/edicoes', r => r.fulfill({ json: edicoesE2e(true) }))
  await page.route('**/api/financas/aplicar', r => r.fulfill({ status: 202, json: { run_id: '0b1f3a52-5f0e-4b2a-9d63-1f2f8f6a7c11', state: 'running' } }))
  await page.route(/\/api\/financas\/aplicar\/[^/]+$/, r => r.fulfill({ json: { run_id: '0b1f3a52-5f0e-4b2a-9d63-1f2f8f6a7c11', state: 'success', finished_at: '2026-09-08T16:00:00+00:00' } }))
  await page.goto('')
  const engrenagem = page.getByRole('button', { name: 'Ajustes', exact: true })
  await expect(engrenagem).toHaveAccessibleDescription('Há o que conferir nos Ajustes.')
  await engrenagem.click()
  const financas = page.getByRole('region', { name: 'Finanças' })
  await expect(financas.getByRole('button', { name: 'Categorias', exact: true })).toHaveAccessibleDescription('')
  await expect(financas.getByRole('button', { name: 'Conferência', exact: true })).toHaveAccessibleDescription('A diferença acumulada não fecha.')
  await financas.getByRole('button', { name: 'Conferência', exact: true }).click()
  const resumo = page.getByRole('region', { name: 'Resumo da conferência' })
  // 120 do que não fecha; os -80 explicados não entram (a diferenca_acumulada da tabela diria outra coisa).
  await expect(resumo.getByText(/^\+R\$\s120,00$/)).toHaveCSS('color', 'rgb(163, 59, 44)')
  // A página dos Ajustes não tem engrenagem: o voltar dela já leva a eles.
  await expect(page.getByRole('button', { name: 'Voltar para os ajustes' })).toBeVisible()
  await expect(engrenagem).toHaveCount(0)

  // Um Aplicar que explica a divergência apaga a bolinha na hora, sem recarregar.
  await page.getByRole('button', { name: 'Voltar para os ajustes' }).click()
  await page.getByRole('button', { name: 'Voltar', exact: true }).click()
  await expect(engrenagem).toHaveAccessibleDescription('Há o que conferir nos Ajustes.')
  intervalos = [intervaloE2e({ estado: 'explicado', explicacao: 'tarifa' })]
  await page.getByRole('button', { name: 'Aplicar', exact: true }).click()
  await expect(engrenagem).toHaveAccessibleDescription('')
  await engrenagem.click()
  await expect(financas.getByRole('button', { name: 'Conferência', exact: true })).toHaveAccessibleDescription('')
  await financas.getByRole('button', { name: 'Conferência', exact: true }).click()
  await expect(resumo.getByText(/^R\$\s0,00$/)).toHaveCSS('color', 'rgb(61, 90, 143)')
})

// Um extrato falso no layout que o leitor do pipeline conhece (ninho/financas/conferencias/extrato.py), em PDF feito aqui:
// só texto, valores e nomes inventados. A agência e a conta são as da conta BANK do finance_demo.
function pdfFalso(dias: string[], emitido = '05/06/2026 10:00:00'): Buffer {
  const colunas = 'Data Lançamentos Descrição Valor (R$) Saldo (R$)'
  const linhas = [
    'FULANA DE TAL', 'CPF: 000.000.000-00 agência: 1620 conta: 00012345-2', 'Extrato conta corrente',
    `Período de visualização: 01/06/2026 até 05/06/2026 Emitido em: ${emitido}`,
    'Lançamentos futuros', colunas, 'Lançamentos', colunas, ...dias,
    'Posição consolidada', 'Descrição Valor', 'Saldo R$ 999,99',
  ]
  const escapar = (t: string) => t.replaceAll('\\', '\\\\').replaceAll('(', '\\(').replaceAll(')', '\\)')
  const conteudo = `BT /F1 8 Tf 10 TL 30 800 Td ${linhas.map(l => `(${escapar(l)}) Tj T*`).join(' ')} ET`
  const objetos = [
    '<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Kids [4 0 R] /Count 1 >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >>',
    `<< /Length ${Buffer.byteLength(conteudo, 'latin1')} >>\nstream\n${conteudo}\nendstream`,
  ]
  let saida = '%PDF-1.4\n'
  const posicoes = objetos.map((o, i) => {
    const onde = Buffer.byteLength(saida, 'latin1')
    saida += `${i + 1} 0 obj\n${o}\nendobj\n`
    return onde
  })
  const xref = Buffer.byteLength(saida, 'latin1')
  saida += `xref\n0 ${objetos.length + 1}\n0000000000 65535 f \n${posicoes.map(p => `${String(p).padStart(10, '0')} 00000 n \n`).join('')}`
  saida += `trailer\n<< /Size ${objetos.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(saida, 'latin1')
}
const EXTRATO_A = ['05/06/2026 COMPRA DÉBITO PADARIA FICTICIA -10,00', '04/06/2026 1.240,00', '02/06/2026 1.000,00', '31/05/2026 1.050,00']
const extratos = (page: Page) => page.getByRole('region', { name: 'Extratos enviados' })
// O navegador conta no console cada resposta de erro: as recusas que o teste provoca de propósito não são problema da tela.
const recusasDoServidor = () => {
  problemas = problemas.filter(p => !/^console: Failed to load resource: the server responded with a status of (409|422|500|502)/.test(p))
}
const escolherPdf = (page: Page, nome: string, corpo: Buffer, mimeType = 'application/pdf') =>
  page.locator('input[type=file]').setInputFiles({ name: nome, mimeType, buffer: corpo })

// A lista vazia vem de uma rota simulada: o servidor do teste guarda os PDFs dos outros casos (e das repetições do CI).
test('nos Extratos, sem extrato enviado a lista diz para escolher o PDF', async ({ page }) => {
  await page.route('**/api/financas/extratos', r => r.fulfill({ json: { arquivos: [] } }))
  await abrirParte(page, 'Extratos')
  await expect(page.getByText('Nenhum extrato enviado ainda.')).toBeVisible()
})

// O servidor do teste guarda o PDF de cada rodada e recusa o mesmo arquivo ou o mesmo período: cada repetição
// (o CI repete o caso mudado) manda o extrato de outro ano e olha só a linha dela.
test('nos Extratos, envia um PDF falso, vê a linha na lista e o job refazer o veredito, e o mesmo PDF de novo é recusado', async ({ page }, testInfo) => {
  const ano = String(2026 - testInfo.repeatEachIndex)
  const nome = `extrato-falso-${ano}.pdf`
  let pdfs = 0
  page.on('request', r => { if (r.method() === 'POST' && new URL(r.url()).pathname.endsWith('/api/financas/extratos')) pdfs++ })
  await abrirParte(page, 'Extratos')
  await expect(page.getByRole('heading', { name: 'Extratos', exact: true })).toBeVisible()
  const seletor = page.locator('input[type=file]')
  await expect(seletor).toHaveAttribute('accept', 'application/pdf')
  const botao = page.getByRole('button', { name: 'Escolher PDF' })
  expect((await botao.boundingBox())!.height).toBeGreaterThanOrEqual(44)

  // Trocar 2026 por outro ano de 4 dígitos não muda o tamanho de nada: o PDF segue válido.
  const pdf = Buffer.from(pdfFalso(EXTRATO_A).toString('latin1').replaceAll('2026', ano), 'latin1')
  const [pedido] = await Promise.all([
    page.waitForRequest(r => r.method() === 'POST' && new URL(r.url()).pathname.endsWith('/api/financas/extratos')),
    escolherPdf(page, nome, pdf),
  ])
  expect(new URL(pedido.url()).searchParams.get('nome')).toBe(nome)
  expect(await pedido.headerValue('content-type')).toBe('application/pdf')

  await expect(page.getByText(`Extrato aceito: 31/05/${ano} a 05/06/${ano}.`)).toBeVisible()
  const linha = extratos(page).getByRole('listitem').filter({ hasText: nome })
  await expect(linha).toHaveCount(1)
  await expect(linha).toContainText(`31/05/${ano} a 05/06/${ano}`)
  // O corpo que o servidor guardou é o PDF inteiro, byte a byte (o tamanho vem da lista dele).
  const guardados: { arquivo: string; tamanho: number }[] = (await (await page.request.get('api/financas/extratos')).json()).arquivos
  expect(guardados.filter(g => g.arquivo === nome).map(g => g.tamanho)).toEqual([pdf.length])
  // O job refazer roda de verdade (o pipeline inteiro, sem a coleta) e termina com o veredito refeito.
  await expect(page.getByText(/Veredito refeito/)).toBeVisible({ timeout: 150_000 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)

  // A mesma lista depois de recarregar, e o mesmo PDF sob outro nome: o servidor recusa e a tela mostra o texto dele.
  await recarregar(page, 'Extratos')
  await expect(linha).toHaveCount(1)
  const antes = await extratos(page).getByRole('listitem').count()
  await escolherPdf(page, 'extrato-falso-copia.pdf', pdf)
  await expect(page.getByRole('alert')).toContainText('Extrato recusado: este arquivo já está guardado')
  await expect(extratos(page).getByRole('listitem')).toHaveCount(antes)
  expect(pdfs).toBe(2)
  recusasDoServidor()
})

test('nos Extratos, um arquivo que não é um extrato é recusado com o texto do servidor, e o botão volta', async ({ page }) => {
  await abrirParte(page, 'Extratos')
  await escolherPdf(page, 'lixo.pdf', Buffer.from('isto não é um PDF'))
  await expect(page.getByRole('alert')).toContainText('Extrato recusado: o arquivo não é um PDF')
  await expect(page.getByRole('button', { name: 'Escolher PDF' })).toBeEnabled()
  await escolherPdf(page, 'vazio.pdf', Buffer.from('%PDF-1.4\n%%EOF\n'))
  await expect(page.getByRole('alert')).toContainText('Extrato recusado: o arquivo não é um PDF legível')
  recusasDoServidor()
})

test('nos Extratos, o envio em curso não deixa enviar duas vezes, e o job na fila atrás de outro é seguido até o fim', async ({ page }) => {
  const enviados: { nome: string | null; tipo: string | null }[] = []
  const fila = '00000000-0000-4000-8000-0000000000f1'
  let soltar!: () => void
  const segurar = new Promise<void>(r => { soltar = r })
  let acabar!: () => void
  const fim = new Promise<void>(r => { acabar = r })
  await page.route('**/api/financas/extratos?**', async rota => {
    const r = rota.request()
    if (r.method() !== 'POST') return rota.fallback()
    enviados.push({ nome: new URL(r.url()).searchParams.get('nome'), tipo: await r.headerValue('content-type') })
    await segurar
    return rota.fulfill({ status: 201, json: {
      arquivo: 'ocupado.pdf', tamanho: 3000, enviado_em: '2026-06-05T13:00:00+00:00', periodo: { de: '2026-05-31', ate: '2026-06-05' },
      execucao: { run_id: fila, state: 'waiting', finished_at: null },
    } })
  })
  // O job pedido espera na fila do motor atrás de outra execução (df-6p3iu) até o teste deixá-lo acabar.
  await page.route(`**/api/financas/extratos/${fila}?**`, async rota => {
    await fim
    return rota.fulfill({ json: { run_id: fila, state: 'success', finished_at: '2026-06-05T13:05:00+00:00' } })
  })
  await abrirParte(page, 'Extratos')
  await escolherPdf(page, 'ocupado.pdf', pdfFalso(EXTRATO_A))
  await expect(page.getByText('Enviando o extrato…')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Enviando…' })).toBeDisabled()
  soltar()
  await expect(page.getByText('Extrato aceito: 31/05/2026 a 05/06/2026.')).toBeVisible()
  expect(enviados).toEqual([{ nome: 'ocupado.pdf', tipo: 'application/pdf' }])
  await expect(page.getByText('Na fila: o job refazer vai começar…')).toBeVisible()
  acabar()
  await expect(page.getByText('Veredito refeito: a Conferência já mostra este extrato.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Pedir o job' })).toHaveCount(0)
  recusasDoServidor()
})

test('nos Extratos, um 502 diz que o PDF foi guardado e a lista que falha oferece Tentar de novo', async ({ page }) => {
  let leituras = 0
  await page.route('**/api/financas/extratos?**', async rota => {
    if (rota.request().method() === 'POST') {
      return rota.fulfill({ status: 502, json: { detail: 'o PDF foi guardado como x.pdf, mas o job refazer não foi pedido: motor fora do ar' } })
    }
    return rota.fallback()
  })
  await page.route('**/api/financas/extratos', async rota => {
    leituras++
    if (leituras === 1) return rota.fulfill({ status: 500, json: { detail: 'banco fora do ar' } })
    return rota.fallback()
  })
  await abrirParte(page, 'Extratos')
  await expect(page.getByText('Não foi possível carregar os extratos: banco fora do ar')).toBeVisible()
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(page.getByText('Não foi possível carregar os extratos')).toHaveCount(0)
  await expect(extratos(page).getByText('Carregando…')).toHaveCount(0)
  await escolherPdf(page, 'x.pdf', pdfFalso(EXTRATO_A))
  await expect(page.getByRole('alert')).toContainText('O PDF foi guardado como x.pdf, mas o job refazer não foi pedido: motor fora do ar')
  await expect(page.getByRole('button', { name: 'Pedir o job' })).toBeVisible()
  recusasDoServidor()
})

test('as três partes de uso diário ficam numa linha que não passa da tela no iPhone de 320 px e cabe sem andar a partir de 375 px, com o cabeçalho fixo e cada alvo de 44 px', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 })
  await abrirParte(page, 'Investimentos')
  const linha = page.getByRole('navigation', { name: 'Partes de Finanças' })
  const botoes = linha.getByRole('button')
  await expect(botoes).toHaveText(['Resumo', 'Investimentos', 'Transações'])
  const caixaDaLinha = (await linha.boundingBox())!
  expect(caixaDaLinha.x + caixaDaLinha.width).toBeLessThanOrEqual(320)
  expect(await page.getByRole('banner').evaluate(h => getComputedStyle(h).position)).toBe('sticky')
  for (const b of await botoes.all()) {
    const caixa = (await b.boundingBox())!
    expect(caixa.width).toBeGreaterThanOrEqual(44)
    expect(caixa.height).toBeGreaterThanOrEqual(44)
  }
  const aberta = (await linha.getByRole('button', { name: 'Investimentos' }).boundingBox())!   // a parte aberta já foi trazida à vista
  expect(aberta.x).toBeGreaterThanOrEqual(0)
  expect(aberta.x + aberta.width).toBeLessThanOrEqual(320)
  await linha.getByRole('button', { name: 'Resumo' }).click()
  const primeira = (await botoes.first().boundingBox())!
  expect(primeira.x).toBeGreaterThanOrEqual(0)
  // A partir do iPhone de 375 px as três cabem sem andar.
  await page.setViewportSize({ width: 375, height: 667 })
  await expect.poll(() => linha.evaluate(n => n.scrollWidth <= n.clientWidth)).toBe(true)
})

test('a página servida mostra o logo do ninho e tem os ícones da identidade', async ({ page, request }) => {
  await page.goto('')
  const logo = page.getByRole('img', { name: 'ninho' }).first()
  await expect(logo).toBeVisible()
  expect(await logo.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true)
  for (const rel of ['icon', 'apple-touch-icon']) {
    const href = await page.locator(`link[rel="${rel}"]`).getAttribute('href')
    const resposta = await request.get(new URL(href!, page.url()).href)
    expect(resposta.status()).toBe(200)
    expect(resposta.headers()['content-type']).toBe('image/png')
  }
})

const avisosDoPipeline = (page: Page) => page.getByRole('region', { name: 'Avisos do pipeline' })

test('depois de uma rodada boa, nenhum aviso do pipeline aparece nas telas de finanças', async ({ page }) => {
  // A rota de verdade: o finance_demo não acha dado suspeito e deixa o arquivo de avisos sem nada pendente.
  const lidos = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/api/financas/avisos'))
  await abrirNoMes(page, 'Transações')
  const corpo = await (await lidos).json()
  expect(corpo.avisos).toEqual([])
  // O finance_demo que o servidor do teste rodou terminou bem agora há pouco: a tela diz de quando é o dado, sem alarmar.
  expect(Date.now() - Date.parse(corpo.ultima_rodada_boa)).toBeLessThan(60 * 60 * 1000)
  await expect(page.getByText(/^Atualizado em \d{2}\/\d{2} às \d{2}:\d{2}\.$/)).toBeVisible()
  await expect(linhas(page).first()).toBeVisible()
  await expect(avisosDoPipeline(page)).toHaveCount(0)
})

test('o aviso do pipeline fica no topo das telas de finanças, em qualquer parte, e cabe no iPhone', async ({ page }) => {
  await page.route('**/api/financas/avisos', r => r.fulfill({ json: { ultima_rodada_boa: new Date().toISOString(), avisos: [
    { kind: 'data', key: 'raw.x: regra falsa', check: 'raw.x', rule: 'regra falsa', count: 3, date: '2026-06-15' },
    { kind: 'run', key: 'failed', tasks: 'fetch, transform', date: '2026-06-16' },
  ] } }))
  await abrirNoMes(page, 'Transações')
  const avisos = avisosDoPipeline(page)
  await expect(avisos.getByRole('heading', { name: '2 avisos do pipeline' })).toBeVisible()
  await expect(avisos.getByRole('listitem')).toHaveText([
    'Dado suspeito em raw.x: regra falsa (3), rodada de 15/06',
    'A rodada de 16/06 falhou: fetch, transform',
  ])
  // No topo: acima da busca e da lista do mês.
  await expect(linhas(page).first()).toBeVisible()
  const fundoDoAviso = await avisos.evaluate(e => e.getBoundingClientRect().bottom)
  const topoDaBusca = await page.getByRole('search', { name: 'Busca e filtros' }).evaluate(e => e.getBoundingClientRect().top)
  expect(fundoDoAviso).toBeLessThanOrEqual(topoDaBusca)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  for (const parte of ['Resumo', 'Categorias', 'Conferência', 'Extratos']) {
    await irParaParte(page, parte)
    await expect(avisos).toBeVisible()
    // Acima de tudo o que a parte mostra: é o primeiro bloco do conteúdo.
    expect(await avisos.evaluate(e => e.parentElement?.tagName === 'MAIN' && e.previousElementSibling === null)).toBe(true)
  }
})

// O cabeçalho enxuto (df-j54dc): no iPhone 15 a primeira tela mostra pelo menos 5 transações inteiras acima da
// barra, o Mês só aparece onde muda o que se vê (só no Resumo, df-65be2), e nenhuma aba, select nem o botão do mês corta o texto.
// Corta quando a largura que o controle tem é menor que a que ele pediria para mostrar a escolha inteira.
async function cortaTexto(controle: Locator) {
  return controle.evaluate((s: HTMLElement) => {
    const tem = s.getBoundingClientRect().width
    s.style.width = 'max-content'
    const pede = s.getBoundingClientRect().width
    s.style.width = ''
    return pede > tem + 0.5
  })
}

test('no iPhone 15 a primeira tela de Transações mostra 5 transações, o Mês só onde vale e nada corta o texto', async ({ page }) => {
  // A tela de todo dia: sem edições pendentes, que outros testes deixam no servidor (com elas, o aviso de aplicar
  // fica acima da lista).
  await page.route('**/api/financas/edicoes**', async rota => {
    if (rota.request().method() !== 'GET') return rota.fallback()
    const resposta = await rota.fetch()
    return rota.fulfill({ response: resposta, json: { ...await resposta.json(), pendente: false } })
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await abrirNoMes(page, 'Transações')
  await expect(linhas(page).first()).toBeVisible()
  const barra = (await page.getByRole('navigation', { name: 'Módulos' }).boundingBox())!
  const inteiras = await linhas(page).evaluateAll((itens, fundo) => itens.filter(li => {
    const caixa = li.getBoundingClientRect()
    return caixa.height > 0 && caixa.top >= 0 && caixa.bottom <= fundo
  }).length, barra.y)
  expect(inteiras, 'transações inteiras acima da barra').toBeGreaterThanOrEqual(5)

  const partes = page.getByRole('navigation', { name: 'Partes de Finanças' })
  for (const botao of await partes.getByRole('button').all()) {
    const caixa = (await botao.boundingBox())!
    expect(caixa.x).toBeGreaterThanOrEqual(0)
    expect(caixa.x + caixa.width).toBeLessThanOrEqual(390)
  }
  await page.getByRole('button', { name: /^Filtros/ }).click()
  for (const nome of ['Categoria', 'Banco', 'Tipo de conta']) {
    expect(await cortaTexto(page.getByRole('combobox', { name: nome, exact: true })), nome).toBe(false)
  }

  const linhaDoMes = page.getByRole('navigation', { name: 'Mês' })
  await expect(linhaDoMes, 'Transações').toHaveCount(0)
  for (const [parte, comMes] of [['Resumo', true], ['Investimentos', false], ['Categorias', false], ['Conferência', false],
    ['Extratos', false], ['O que mudou', false], ['Transações', false]] as const) {
    await irParaParte(page, parte)
    await expect(page.getByRole('heading', { name: parte, exact: true })).toBeVisible()
    await expect(linhaDoMes, parte).toHaveCount(comMes ? 1 : 0)
    if (parte === 'Resumo') expect(await cortaTexto(mes(page)), 'Mês').toBe(false)
  }
})

test('o aviso do pipeline some quando a página volta a ficar visível depois de uma rodada boa', async ({ page }) => {
  let pendentes = [{ kind: 'data', key: 'raw.x: regra falsa', check: 'raw.x', rule: 'regra falsa', count: 3, date: '2026-06-15' }]
  await page.route('**/api/financas/avisos', r => r.fulfill({ json: { avisos: pendentes, ultima_rodada_boa: new Date().toISOString() } }))
  await page.goto('')
  await expect(avisosDoPipeline(page).getByRole('heading', { name: '1 aviso do pipeline' })).toBeVisible()
  pendentes = []   // a rodada boa seguinte limpou o arquivo
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await expect(avisosDoPipeline(page)).toHaveCount(0)
})

test('os avisos do pipeline que não leem dizem que não leram, e o resto da tela segue', async ({ page }) => {
  await page.route('**/api/financas/avisos', r => r.fulfill({ status: 500, json: { detail: 'quebrou' } }))
  await abrirNoMes(page, 'Transações')
  await expect(page.getByRole('alert').filter({ hasText: 'Não foi possível ler os avisos do pipeline' })).toBeVisible()
  await expect(linhas(page).first()).toBeVisible()
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 500'))
})

test('sem rodada boa há mais de um dia, as telas de finanças avisam que os dados podem estar velhos, em qualquer parte', async ({ page }) => {
  // A rodada que nem começou não deixa aviso: só a data da última rodada boa diz que o dado envelheceu.
  const haTresDias = new Date(Date.now() - 3 * 24 * 60 * 60 * 1000 - 60 * 1000).toISOString()
  let ultima: string | null = haTresDias
  await page.route('**/api/financas/avisos', r => r.fulfill({ json: { avisos: [], ultima_rodada_boa: ultima } }))
  await page.goto('')
  const velho = page.getByRole('alert').filter({ hasText: /^Atualizado em \d{2}\/\d{2} às \d{2}:\d{2}: os dados podem estar velhos\.$/ })
  await expect(velho).toBeVisible()
  await expect(avisosDoPipeline(page)).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  for (const parte of ['Resumo', 'Categorias', 'Conferência', 'Extratos']) {
    await irParaParte(page, parte)
    await expect(velho).toBeVisible()
  }
  // A rodada boa seguinte: o alarme some e fica só de quando é o dado.
  ultima = new Date().toISOString()
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await expect(velho).toHaveCount(0)
  await expect(page.getByText(/^Atualizado em \d{2}\/\d{2} às/)).toBeVisible()
  // Sem registro nenhum (o pipeline ainda não rodou depois de ganhar o registro): diz isso, sem alarmar.
  ultima = null
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
  await expect(page.getByText('Ainda sem registro de uma rodada boa do pipeline.')).toBeVisible()
  await expect(velho).toHaveCount(0)
})

// Revisar na lista (df-8ghce.6, df-uyqru): o servidor é o de verdade (as rotas de revisões), sobre o dado sintético, e
// cada teste devolve as marcas ao que eram. Nada na tela ressalta o não revisado: só o filtro "Só não revisadas" o acha.
type Item = { id: string; anomes_key: number; revisado: boolean }
const naoRevisadas = async (page: Page) =>
  ((await (await page.request.get('api/financas/transacoes')).json()).transacoes as Item[]).filter(t => !t.revisado)
const listadas = (page: Page) => page.getByRole('region', { name: 'Transações', exact: true }).getByRole('listitem')
// A lista desenha aos poucos (df-65be2): o que conta é "N transações", não as linhas já desenhadas.
const listaHa = (page: Page, n: number) => expect(page.getByText(n === 1 ? '1 transação' : `${n} transações`, { exact: true })).toBeVisible()
const devolver = (page: Page, ids: string[]) => page.request.delete('api/financas/revisoes', { data: { transacao_ids: ids } })
async function soNaoRevisadas(page: Page) {
  await page.getByRole('button', { name: /^Filtros/ }).click()
  await page.getByRole('checkbox', { name: 'Só não revisadas' }).check()
}

test('o filtro "Só não revisadas" lista as de todos os meses; "Revisado" tira da lista sem recarregar e o aviso desfaz; nada ressalta a não revisada', async ({ page }) => {
  const inicial = await naoRevisadas(page)
  const n = inicial.length
  expect(new Set(inicial.map(t => t.anomes_key)).size, 'as não revisadas do dado sintético têm mais de um mês').toBeGreaterThan(1)
  try {
    await abrirNoMes(page, 'Transações')
    await expect(page.getByText(/^\d+ transações$/)).toBeVisible()   // a lista e os avisos já chegaram
    await expect(page.getByText(/para revisar/i)).toHaveCount(0)
    await expect(page.getByText(/não revisada\./i)).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Selecionar' })).toHaveCount(0)
    await soNaoRevisadas(page)
    await expect(page.getByRole('button', { name: 'Filtros (1)' })).toBeVisible()
    await listaHa(page, n)

    await listadas(page).first().getByRole('button').first().click()
    await listadas(page).first().getByRole('button', { name: 'Revisado' }).click()
    const aviso = page.getByRole('region', { name: 'Lote' })
    await expect(aviso).toContainText('1 transação revisada.')
    await listaHa(page, n - 1)   // sem recarregar
    expect(await naoRevisadas(page)).toHaveLength(n - 1)

    await aviso.getByRole('button', { name: 'Desfazer' }).click()
    await expect(aviso).toHaveCount(0)
    await listaHa(page, n)
    expect(await naoRevisadas(page)).toHaveLength(n)
  } finally {
    await devolver(page, inicial.map(t => t.id))
  }
})

test('com o filtro, a barra de seleção marca vários como revisados de uma vez e o aviso desfaz', async ({ page }) => {
  const inicial = await naoRevisadas(page)
  const n = inicial.length
  try {
    await abrirNoMes(page, 'Transações')
    await soNaoRevisadas(page)
    await listaHa(page, n)
    await listadas(page).first().getByRole('button').first().hover()
    await page.mouse.down()   // segurar liga a seleção
    const selecao = page.getByRole('region', { name: 'Seleção' })
    await expect(selecao).toContainText('1 selecionada')
    await page.mouse.up()
    await listadas(page).nth(1).getByRole('button').first().click()
    await expect(selecao).toContainText('2 selecionadas')
    await selecao.getByRole('button', { name: 'Revisado' }).click()
    const aviso = page.getByRole('region', { name: 'Lote' })
    await expect(aviso).toContainText('2 transações revisadas.')
    await listaHa(page, n - 2)

    await aviso.getByRole('button', { name: 'Desfazer' }).click()
    await expect(aviso).toHaveCount(0)
    await listaHa(page, n)
  } finally {
    await devolver(page, inicial.map(t => t.id))
  }
})

test('uma marca que o servidor recusa fica na linha e diz por quê', async ({ page }) => {
  await page.route('**/api/financas/revisoes', r => (r.request().method() === 'PUT'
    ? r.fulfill({ status: 500, json: { detail: 'banco fora do ar' } }) : r.fallback()))
  const n = (await naoRevisadas(page)).length
  await abrirNoMes(page, 'Transações')
  await soNaoRevisadas(page)
  await listadas(page).first().getByRole('button').first().click()
  await listadas(page).first().getByRole('button', { name: 'Revisado' }).click()
  await expect(listadas(page).first().getByRole('alert')).toHaveText('banco fora do ar')
  await expect(page.getByRole('region', { name: 'Lote' })).toHaveCount(0)
  await listaHa(page, n)
  problemas = problemas.filter(p => !p.startsWith('console: Failed to load resource: the server responded with a status of 500'))
})

test('com os dados de outra pessoa o filtro vale e não há controle de revisar', async ({ page }) => {
  const { pessoas } = await (await page.request.get('api/pessoas')).json() as { pessoas: { id: string; nome: string }[] }
  const outra = pessoas.find(p => p.nome === soLista.nome)!.id
  const item = { id: 'x1', date: `${MES}-10`, anomes_key: 202606, description_normalized: 'Padaria Ficticia', amount_signed: -9, account_type: 'Conta', categoria: 'Essencial', subcategoria: 'Mercado', corrigida: false, revisado: false }
  const revisada = { ...item, id: 'x2', description_normalized: 'Farmacia Ficticia', revisado: true }
  await page.route('**/api/financas/transacoes**', r => r.fulfill({ json: { mes: MES, transacoes: [item, revisada] } }))
  await abrirNoMes(page, 'Transações', `?pessoa=${outra}`)
  await expect(linhas(page)).toHaveCount(2)
  await soNaoRevisadas(page)
  await expect(linhas(page)).toHaveCount(1)
  await expect(linhas(page).first().getByRole('button')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Revisado' })).toHaveCount(0)
})

test('numa janela de PC o alerta de dado velho ocupa a largura da coluna', async ({ page }) => {
  const haTresDias = new Date(Date.now() - 3 * 24 * 60 * 60 * 1000 - 60 * 1000).toISOString()
  await page.route('**/api/financas/avisos', r => r.fulfill({ json: { avisos: [], ultima_rodada_boa: haTresDias } }))
  await page.setViewportSize({ width: 1280, height: 800 })
  await abrirParte(page, 'Conferência')   // pelos Ajustes; a coluna larga: a das Transações é mais estreita que o texto do alerta
  const velho = page.getByRole('alert').filter({ hasText: /^Atualizado em \d{2}\/\d{2} às \d{2}:\d{2}: os dados podem estar velhos\.$/ })
  await expect(velho).toBeVisible()
  const coluna = (await page.getByRole('main').boundingBox())!
  const alerta = (await velho.boundingBox())!
  expect(alerta.width).toBeCloseTo(coluna.width - 32, 0)   // o main tem 16 px de cada lado
})

// Abaixo de 16 px o Safari do iPhone dá zoom na página ao tocar no campo (df-tg5r6); e todo campo usa a
// Quicksand da identidade, não a fonte do sistema do navegador (df-dv969).
const camposPequenos = (page: Page) => page.locator('input:visible, textarea:visible, select:visible')
  .evaluateAll(campos => campos.filter(c => Number.parseFloat(getComputedStyle(c).fontSize) < 16
    || !getComputedStyle(c).fontFamily.startsWith('Quicksand')).map(c => c.outerHTML))

test('todo campo das telas tem a Quicksand de 16 px ou mais, para o Safari do iPhone não dar zoom ao tocar', async ({ page }) => {
  for (const parte of ['Resumo', 'Investimentos', 'Conferência', 'Extratos']) {
    await abrirParte(page, parte)
    await page.waitForLoadState('networkidle')
    expect(await camposPequenos(page), parte).toEqual([])
  }
  for (const endereco of ['?tela=listas', '?tela=listas&tipo=desejos', '?tela=admin']) {
    await page.goto(endereco)
    await page.waitForLoadState('networkidle')
    expect(await camposPequenos(page), endereco).toEqual([])
  }
  await abrirParte(page, 'Transações')
  await page.getByRole('button', { name: /^Filtros/ }).click()
  await expect(page.getByRole('searchbox', { name: 'Buscar' })).toBeVisible()
  await expect(page.getByLabel('De', { exact: true })).toBeVisible()
  expect(await camposPequenos(page)).toEqual([])
  await page.goto('?tela=listas')
  await abrirCompras(page)
  await expect(page.getByRole('textbox', { name: 'Novo item' })).toBeVisible()
  expect(await camposPequenos(page)).toEqual([])
  await abrirParte(page, 'Categorias')
  const dicionario = page.getByRole('region', { name: 'Dicionário de categorias' })
  await dicionario.getByRole('button', { name: 'Adicionar categoria' }).click()
  await expect(dicionario.getByLabel('Subcategoria')).toBeVisible()
  expect(await camposPequenos(page)).toEqual([])
})
