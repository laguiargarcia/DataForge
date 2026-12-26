import { test, expect, type Locator, type Page } from '@playwright/test'
import { login, soDesejos, soLista } from '../playwright.config'
import { abrirParte } from './financas'

// O "Quem é você?" (df-szrn9): cada teste começa num navegador sem sessão. Um 401 é esperado aqui (é
// como a tela sabe que ninguém entrou, e o que um nome que não há mais recebe) e o Chromium o escreve
// no console; qualquer outro erro de console ou de página reprova o teste.
let problemas: string[] = []

test.beforeEach(({ page }) => {
  problemas = []
  page.on('console', m => {
    if (m.type() === 'error' && !m.text().includes('401')) problemas.push(`console: ${m.text()}`)
  })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
})

test.afterEach(() => {
  expect(problemas).toEqual([])
})

const quemEVoce = (page: Page) => page.getByRole('region', { name: 'Quem é você?' })
const barra = (page: Page) => page.getByRole('navigation', { name: 'Módulos' })
// O Trocar de pessoa fica na Conta dos Ajustes, que a engrenagem do cabeçalho abre (df-kzeez).
const conta = (page: Page) => page.getByRole('region', { name: 'Conta' })
// Numa página dos Ajustes não há engrenagem (df-fjyxz): o "‹ Ajustes" dela leva a eles.
async function abrirAjustes(page: Page) {
  const voltar = page.getByRole('button', { name: 'Voltar para os ajustes' })
  await (await voltar.count() ? voltar : page.getByRole('button', { name: 'Ajustes', exact: true }).first()).click()
  await expect(page.getByRole('heading', { name: 'Ajustes', exact: true })).toBeVisible()
}
async function sair(page: Page) {
  await abrirAjustes(page)
  await conta(page).getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
  await conta(page).getByRole('button', { name: 'Trocar?', exact: true }).click()
}

const escolher = (page: Page, nome: string) => quemEVoce(page).getByRole('button', { name: nome, exact: true }).click()

test('sem sessão a página pergunta quem é você, com um botão por pessoa da casa, e nenhuma tela', async ({ page }) => {
  const pedidos: string[] = []
  page.on('request', r => pedidos.push(new URL(r.url()).pathname))
  await page.goto('')
  await expect(page.getByRole('heading', { name: 'Quem é você?', exact: true })).toBeVisible()
  await expect(page.getByRole('img', { name: 'ninho' })).toBeVisible()
  await expect(barra(page)).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toHaveCount(0)

  const botoes = quemEVoce(page).getByRole('button')
  await expect(botoes).toHaveText([login.nome, soLista.nome, soDesejos.nome])   // as pessoas do esqueleto, na ordem em que foram criadas
  await expect(page.locator('input')).toHaveCount(0)   // nada a digitar
  for (const botao of await botoes.all()) {
    // Um alvo de toque folgado, o nome no meio e na Quicksand.
    expect((await botao.boundingBox())!.height).toBeGreaterThanOrEqual(48)
    expect(await botao.evaluate(e => getComputedStyle(e).textAlign)).toBe('center')
    expect(await botao.evaluate(e => getComputedStyle(e).fontFamily)).toMatch(/^Quicksand/)
  }
  // Cabe na largura do iPhone, e nada dos módulos foi pedido antes de alguém entrar.
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  expect(pedidos.filter(p => p.startsWith('/api/') && p !== '/api/eu' && p !== '/api/pessoas')).toEqual([])
})

test('um toque no nome leva à tela da pessoa, e recarregar não pergunta de novo', async ({ page }) => {
  await page.goto('')
  await escolher(page, login.nome)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(quemEVoce(page)).toHaveCount(0)
  await expect(barra(page).getByRole('button', { name: 'Finanças', exact: true })).toHaveAttribute('aria-current', 'page')

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(quemEVoce(page)).toHaveCount(0)
})

test('o cookie da sessão não é lido pela página', async ({ page, context }) => {
  await page.goto('')
  await escolher(page, login.nome)
  await expect(barra(page)).toBeVisible()
  expect(await page.evaluate(() => document.cookie)).toBe('')
  const [cookie] = (await context.cookies()).filter(c => c.name === 'ninho_sessao')
  expect([cookie.httpOnly, cookie.secure, cookie.sameSite]).toEqual([true, true, 'Strict'])
})

test('um nome que ninguém tem mais diz isso, relê as pessoas e fica na pergunta; outro toque entra', async ({ page }) => {
  await page.goto('')
  await expect(quemEVoce(page).getByRole('button', { name: login.nome, exact: true })).toBeVisible()
  // Como se a pessoa tivesse trocado de nome em outro aparelho depois de esta página ler a lista.
  await page.route('**/api/entrar', rota => rota.fulfill({ status: 401, json: { detail: 'ninguém com esse nome' } }))
  const releu = page.waitForRequest(r => new URL(r.url()).pathname === '/api/pessoas')
  await escolher(page, login.nome)
  await expect(page.getByRole('alert')).toHaveText(`${login.nome} não está mais no ninho com esse nome.`)
  await releu
  await expect(barra(page)).toHaveCount(0)

  await page.unroute('**/api/entrar')
  await escolher(page, login.nome)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('sem rede no toque a tela diz que não falou com o ninho e segue na pergunta', async ({ page }) => {
  await page.goto('')
  await expect(quemEVoce(page).getByRole('button', { name: login.nome, exact: true })).toBeVisible()
  await page.route('**/api/entrar', rota => rota.abort())
  await escolher(page, login.nome)
  await expect(page.getByRole('alert')).toContainText('Não foi possível falar com o ninho')
  await expect(quemEVoce(page).getByRole('button', { name: login.nome, exact: true })).toBeEnabled()
  // O pedido abortado vira um erro de console, esperado aqui; qualquer outro problema segue valendo.
  problemas = problemas.filter(p => !p.includes('net::ERR_FAILED'))
})

test('sem conseguir ler as pessoas a tela avisa e o Tentar de novo as traz', async ({ page }) => {
  await page.route('**/api/pessoas', rota => rota.abort())
  await page.goto('')
  await expect(page.getByRole('alert')).toContainText('Não foi possível falar com o ninho')
  await expect(quemEVoce(page).getByRole('button', { name: login.nome, exact: true })).toHaveCount(0)
  await page.unroute('**/api/pessoas')
  await page.getByRole('button', { name: 'Tentar de novo', exact: true }).click()
  await expect(quemEVoce(page).getByRole('button', { name: login.nome, exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
  problemas = problemas.filter(p => !p.includes('net::ERR_FAILED'))
})

test('um ninho sem ninguém diz onde as pessoas são criadas', async ({ page }) => {
  await page.route('**/api/pessoas', rota => rota.fulfill({ json: { pessoas: [] } }))
  await page.goto('')
  await expect(quemEVoce(page)).toContainText('Ainda não há ninguém no ninho. As pessoas são criadas no PC da casa.')
  await expect(quemEVoce(page).getByRole('button')).toHaveCount(0)
})

test('Trocar de pessoa pede confirmação no segundo toque, volta à pergunta e recarregar segue nela', async ({ page }) => {
  await page.goto('')
  await escolher(page, login.nome)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()

  await abrirAjustes(page)
  await expect(conta(page).getByLabel('Seu nome')).toHaveValue(login.nome)
  await conta(page).getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
  await expect(conta(page).getByRole('button', { name: 'Trocar?', exact: true })).toBeVisible()   // um toque só não sai
  await conta(page).getByRole('button', { name: 'Trocar?', exact: true }).click()
  await expect(quemEVoce(page)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toHaveCount(0)

  await page.reload()
  await expect(quemEVoce(page)).toBeVisible()
})

test('nos Ajustes a pessoa troca o próprio nome: vale na hora, no "Quem é você?" e depois de recarregar', async ({ page }) => {
  // A pessoa dos desejos. O nome trocado fica no servidor que as specs dividem: o finally o devolve pela rota,
  // passe o teste ou não, para os que vêm depois acharem quem esperam.
  const NOVO = 'Caio Novo'
  try {
    await page.goto('')
    await escolher(page, soDesejos.nome)
    await expect(page.getByRole('heading', { name: 'Desejos', exact: true })).toBeVisible()
    await abrirAjustes(page)
    const campo = conta(page).getByLabel('Seu nome')
    const salvar = conta(page).getByRole('button', { name: 'Salvar', exact: true })
    await expect(campo).toHaveValue(soDesejos.nome)
    await expect(salvar).toBeDisabled()   // nada mudou ainda
    expect(await campo.evaluate(e => Number.parseFloat(getComputedStyle(e).fontSize))).toBeGreaterThanOrEqual(16)   // sem zoom no iPhone

    // O nome de outra pessoa é recusado pelo servidor, e o digitado fica no campo.
    await campo.fill(login.nome.toUpperCase())
    await salvar.click()
    await expect(conta(page).getByRole('alert')).toHaveText(`já existe alguém com o nome ${login.nome.toUpperCase()}`)
    await expect(campo).toHaveValue(login.nome.toUpperCase())
    // A recusa vira um erro de console, esperado aqui; qualquer outro problema segue valendo.
    problemas = problemas.filter(p => !p.includes('409'))

    await campo.fill(`  ${NOVO} `)
    await campo.press('Enter')
    await expect(campo).toHaveValue(NOVO)   // como o servidor guardou, sem os espaços das pontas
    await expect(conta(page).getByRole('alert')).toHaveCount(0)
    await expect(salvar).toBeDisabled()
    await page.reload()
    await abrirAjustes(page)
    await expect(conta(page).getByLabel('Seu nome')).toHaveValue(NOVO)   // a sessão segue, com o nome novo

    await conta(page).getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
    await conta(page).getByRole('button', { name: 'Trocar?', exact: true }).click()
    await expect(quemEVoce(page).getByRole('button', { name: NOVO, exact: true })).toBeVisible()
    await expect(quemEVoce(page).getByRole('button', { name: soDesejos.nome, exact: true })).toHaveCount(0)
  } finally {
    const pedido = page.context().request
    await pedido.post('api/entrar', { data: { nome: NOVO } })   // 401 quando o nome nem chegou a mudar
    await pedido.put('api/eu/nome', { data: { nome: soDesejos.nome } })
    const casa = await (await pedido.get('api/pessoas')).json() as { pessoas: { nome: string }[] }
    expect(casa.pessoas.map(p => p.nome)).toContain(soDesejos.nome)
  }
})

test('quando o ninho responde com erro, a tela diz isso e não manda conferir a rede', async ({ page }) => {
  await page.route('**/api/pessoas', rota => rota.fulfill({ status: 503, json: { detail: 'banco do app fora do ar' } }))
  await page.goto('')
  await expect(page.getByRole('alert')).toHaveText('O ninho respondeu com um erro. Tente de novo daqui a pouco.')
  await page.unroute('**/api/pessoas')
  await page.getByRole('button', { name: 'Tentar de novo', exact: true }).click()
  await page.route('**/api/entrar', rota => rota.fulfill({ status: 503, json: { detail: 'banco do app fora do ar' } }))
  await escolher(page, login.nome)
  await expect(page.getByRole('alert')).toHaveText('O ninho respondeu com um erro. Tente de novo daqui a pouco.')
  await expect(barra(page)).toHaveCount(0)
  problemas = problemas.filter(p => !p.includes('503'))
})

test('o "Trocar?" volta a "Trocar de pessoa" sozinho, e quem ouve a tela é avisado do segundo toque', async ({ page }) => {
  await page.clock.install()
  await page.goto('')
  await escolher(page, login.nome)
  await abrirAjustes(page)
  await conta(page).getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
  const dica = conta(page).getByText('Toque em Trocar de novo para confirmar.')
  await expect(dica).toHaveCount(1)
  await expect(dica).toHaveAttribute('aria-live', 'polite')
  await page.clock.fastForward(3900)
  await expect(conta(page).getByRole('button', { name: 'Trocar?', exact: true })).toBeVisible()
  await page.clock.fastForward(200)
  await expect(conta(page).getByRole('button', { name: 'Trocar de pessoa', exact: true })).toBeVisible()
  await expect(dica).toHaveCount(0)
  await page.getByRole('button', { name: 'Voltar', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()   // ninguém saiu
})

test('sair não leva a tela nem o mês de quem saiu para quem entra depois', async ({ page }) => {
  await page.goto('')
  await escolher(page, login.nome)
  await barra(page).getByRole('button', { name: 'Listas', exact: true }).click()
  await page.getByRole('navigation', { name: 'Tipos de lista' }).getByRole('button', { name: 'Desejos', exact: true }).click()
  await expect(page).toHaveURL(/tela=listas&tipo=desejos/)
  // Uma parte pedida pelos Ajustes também fica com quem saiu.
  await abrirAjustes(page)
  await page.getByRole('region', { name: 'Finanças' }).getByRole('button', { name: 'Categorias', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Categorias', exact: true })).toBeVisible()
  await sair(page)
  await expect(quemEVoce(page)).toBeVisible()
  expect(new URL(page.url()).search).toBe('')

  await escolher(page, login.nome)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()   // a primeira tela, não Listas, nem os Ajustes
  await abrirAjustes(page)
  await expect(conta(page).getByRole('button', { name: 'Trocar de pessoa', exact: true })).toBeVisible()   // e não "Trocar?"
})

test('quem não tem módulo nenhum vê o aviso e consegue sair', async ({ page }) => {
  await page.goto('')
  await expect(quemEVoce(page)).toBeVisible()
  await page.route('**/api/eu', rota => rota.fulfill({ json: { id: 'p9', nome: 'caio', modulos: [], admin: false } }))
  await escolher(page, login.nome)
  await expect(page.getByText('caio, você ainda não tem acesso a nenhuma parte do ninho.')).toBeVisible()
  await page.unroute('**/api/eu')
  const saida = page.waitForRequest(r => new URL(r.url()).pathname === '/api/sair' && r.method() === 'POST')
  await page.getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
  await saida
  await expect(quemEVoce(page)).toBeVisible()
  await page.reload()
  await expect(quemEVoce(page)).toBeVisible()
})

test('dois toques seguidos no nome fazem um pedido de entrada só', async ({ page }) => {
  let pedidos = 0
  await page.route('**/api/entrar', async rota => {
    pedidos += 1
    await new Promise(r => setTimeout(r, 300))
    await rota.continue()
  })
  await page.goto('')
  const botao = quemEVoce(page).getByRole('button', { name: login.nome, exact: true })
  await expect(botao).toBeVisible()
  // Dois cliques da página, um atrás do outro: o do Playwright esperaria o botão voltar a aceitar toque.
  await botao.evaluate(n => { (n as HTMLElement).click(); (n as HTMLElement).click() })
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  expect(pedidos).toBe(1)
})

test('depois de sair com um aplicar em curso, nada mais pergunta por ele ao servidor', async ({ page }) => {
  // Um aplicar guardado no aparelho, que o servidor diz estar rodando: a tela de finanças o acompanha.
  await page.addInitScript(() => localStorage.setItem('ninho.aplicar.run_id', '00000000-0000-4000-8000-000000000001'))
  let andamentos = 0
  await page.route('**/api/financas/aplicar/**', rota => {
    andamentos += 1
    return rota.fulfill({ json: { run_id: '00000000-0000-4000-8000-000000000001', state: 'running', finished_at: null } })
  })
  await page.goto('')
  await escolher(page, login.nome)
  await expect(page.getByText('Aplicando: recalculando as categorias…')).toBeVisible()
  await sair(page)
  await expect(quemEVoce(page)).toBeVisible()
  const aoSair = andamentos
  // A rede sossega: com alguém ainda acompanhando, cada resposta puxaria outro pedido e ela nunca pararia.
  await page.waitForLoadState('networkidle')
  expect(andamentos).toBeLessThanOrEqual(aoSair + 1)   // no máximo o pedido que já estava em voo
})

// A barra deslizante: só os módulos (df-kzeez), cada item na largura natural e com a letra de 16 px; o
// que não cabe rola de lado dentro da lista. A lista de itens vem da página, então um módulo novo na
// barra não pede mudança aqui.
const itensDaBarra = (page: Page) => barra(page).getByRole('listitem').getByRole('button')

async function conferirBarra(page: Page, largura: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  for (const item of await itensDaBarra(page).all()) {
    const nome = `${await item.textContent()} a ${largura} px`
    expect((await item.boundingBox())!.height, nome).toBeGreaterThanOrEqual(56)
    expect(await item.locator('span').evaluate(n => getComputedStyle(n).fontSize), nome).toBe('16px')
  }
}

const FAIXA = 28   // a largura do esmaecido (index.css)
// Uma largura em que os módulos não cabem na barra: mais estreita que qualquer iPhone, e que a soma deles (176 px).
const ESTREITA = 140

// Onde a lista está esmaecida de fato: lido da máscara que o navegador desenha, não dos atributos da tela.
async function esmaecido(page: Page) {
  const mascara = await barra(page).getByRole('list').evaluate(n => getComputedStyle(n).maskImage)
  return { esquerda: mascara.includes(`rgb(0, 0, 0) ${FAIXA}px`), direita: mascara.includes(`calc(100% - ${FAIXA}px)`) }
}

// O item cabe inteiro na parte nítida da lista: a que o esmaecido de uma borda não cobre.
async function dentroDaLista(page: Page, item: Locator) {
  const dentro = (await item.boundingBox())!, fora = (await barra(page).getByRole('list').boundingBox())!
  const borda = await esmaecido(page)
  const inicio = fora.x + (borda.esquerda ? FAIXA : 0), fim = fora.x + fora.width - (borda.direita ? FAIXA : 0)
  return dentro.x >= inicio - 0.5 && dentro.x + dentro.width <= fim + 0.5
}

test('a barra do admin tem só os módulos, cabe sem rolar do iPhone de 320 px para cima e o ativo fica sempre à vista', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 })
  await page.goto('')
  await escolher(page, login.nome)
  await expect(barra(page).getByRole('button')).toHaveText(['Finanças', 'Listas'])
  const lista = barra(page).getByRole('list')
  for (const largura of [320, 360, 375, 393, 430]) {
    await page.setViewportSize({ width: largura, height: 700 })
    await conferirBarra(page, largura)
    const naoCabe = await lista.evaluate(n => n.scrollWidth > n.clientWidth)
    expect(naoCabe, `a ${largura} px os módulos cabem sem rolar`).toBe(false)
    for (const item of await itensDaBarra(page).all()) {   // abre cada tela, a última também
      // O clique do Playwright rolaria até o item por conta própria: este não rola, então quem traz o
      // item à vista é a barra.
      await item.evaluate(n => (n as HTMLElement).click())
      await expect(item).toHaveAttribute('aria-current', 'page')
      await expect.poll(() => dentroDaLista(page, item), { message: `${await item.textContent()} a ${largura} px` }).toBe(true)
    }
  }
})

test('a barra que não cabe esconde itens e o esmaecido só aparece na borda que esconde', async ({ page }) => {
  await page.setViewportSize({ width: ESTREITA, height: 568 })
  await page.goto('')
  await escolher(page, login.nome)
  const lista = barra(page).getByRole('list')
  await expect.poll(() => esmaecido(page)).toEqual({ esquerda: false, direita: true })
  expect(await lista.evaluate(n => n.scrollWidth > n.clientWidth)).toBe(true)
  const ultimo = itensDaBarra(page).last()
  await lista.evaluate(n => { n.scrollLeft = n.scrollWidth })   // um item escondido se alcança rolando
  await expect.poll(() => esmaecido(page)).toEqual({ esquerda: true, direita: false })
  expect(await dentroDaLista(page, ultimo)).toBe(true)
})

test('pelo teclado, o item focado vem à vista com o anel de foco inteiro', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 })
  await page.goto('')
  await escolher(page, login.nome)
  await expect(itensDaBarra(page).first()).toHaveAttribute('aria-current', 'page')
  const lista = (await barra(page).getByRole('list').boundingBox())!
  const itens = await itensDaBarra(page).all()
  await itens[0].focus()
  await page.keyboard.press('Tab')   // o anel só aparece para quem chega pelo teclado: vai ao segundo e volta
  await page.keyboard.press('Shift+Tab')
  for (const [i, item] of itens.entries()) {
    if (i > 0) await page.keyboard.press('Tab')
    await expect(item).toBeFocused()
    const nome = `${await item.textContent()} focado`
    await expect.poll(() => dentroDaLista(page, item), { message: nome }).toBe(true)
    // O anel fica por dentro do botão: a lista, que rola, cortaria o que passasse dela.
    expect(await item.evaluate(n => parseFloat(getComputedStyle(n).outlineOffset)), nome).toBeLessThan(0)
    const caixa = (await item.boundingBox())!
    expect(caixa.y, nome).toBeGreaterThanOrEqual(lista.y - 0.5)
    expect(caixa.y + caixa.height, nome).toBeLessThanOrEqual(lista.y + lista.height + 0.5)
  }
})

test('girar o aparelho e voltar deixa o item ativo à vista', async ({ page }) => {
  await page.setViewportSize({ width: ESTREITA, height: 568 })
  await page.goto('?tela=listas')
  await escolher(page, login.nome)
  const listas = barra(page).getByRole('button', { name: 'Listas', exact: true })
  await expect.poll(() => dentroDaLista(page, listas)).toBe(true)
  await girar(page, 568, 320)   // deitado, a lista alarga e o que estava rolado muda
  await expect.poll(() => dentroDaLista(page, listas)).toBe(true)
  // Em pé de novo, com a lista no começo: sem a barra trazer o ativo, as Listas ficariam além da borda.
  await barra(page).getByRole('list').evaluate(n => { n.scrollLeft = 0 })
  await girar(page, ESTREITA, 568)
  await expect.poll(() => dentroDaLista(page, listas)).toBe(true)
})

// O canto do cabeçalho (a engrenagem e o logo) fica inteiro na tela, à direita do título, em cada tela e
// parte, do iPhone de 320 px para cima (df-kzeez). Numa página dos Ajustes a linha de cima é o voltar para eles e
// o logo, sem a engrenagem (df-fjyxz). As medidas são das caixas: na emulação do celular a
// janela cresce junto com o que passa dela, e comparar com innerWidth não pegaria nada.
test('o canto do cabeçalho cabe ao lado do título em cada tela e parte, do iPhone de 320 px para cima', async ({ page }) => {
  await page.goto('')
  await escolher(page, login.nome)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  // As partes de Finanças não têm endereço (df-ys7ut): chega-se a cada uma pela tela.
  const dosAjustes = ['Categorias', 'Conferência', 'Extratos', 'O que mudou', '?tela=admin']
  const lugares = ['Resumo', 'Investimentos', 'Transações', '?tela=listas', '?tela=listas&tipo=desejos', ...dosAjustes]
  for (const largura of [320, 360, 375, 390]) {
    await page.setViewportSize({ width: largura, height: 700 })
    for (const endereco of lugares) {
      if (endereco.startsWith('?')) await page.goto(endereco)
      else await abrirParte(page, endereco)
      const engrenagem = page.getByRole('button', { name: 'Ajustes', exact: true })
      const titulo = page.getByRole('heading', { level: 1 })
      await expect(titulo).toBeVisible()
      const voltar = page.getByRole('button', { name: 'Voltar para os ajustes' })
      await expect(engrenagem).toHaveCount(dosAjustes.includes(endereco) ? 0 : 1)
      const linha = dosAjustes.includes(endereco) ? voltar.locator('..') : engrenagem.locator('..')
      const canto = (await linha.boundingBox())!, h1 = (await titulo.boundingBox())!
      const onde = `${endereco} a ${largura} px`
      expect(canto.x + canto.width, onde).toBeLessThanOrEqual(largura)
      expect(await titulo.evaluate(n => n.scrollWidth <= n.clientWidth), `o texto do título cabe na caixa dele, ${onde}`).toBe(true)
      expect(h1.x, onde).toBeGreaterThanOrEqual(0)
      // Na mesma linha, o título termina antes do canto; numa página dos Ajustes, ele fica na linha de baixo.
      if (h1.y < canto.y + canto.height) expect(h1.x + h1.width, onde).toBeLessThanOrEqual(canto.x)
      else expect(h1.x + h1.width, onde).toBeLessThanOrEqual(largura)
    }
  }
})

test('fechar os Ajustes devolve a tela no ponto em que estava', async ({ page }) => {
  await page.goto('')
  await escolher(page, login.nome)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toBeVisible()
  await page.goto('?tela=listas')
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  // Um conteúdo alto o bastante para rolar, onde quer que o índice das listas termine.
  await page.evaluate(() => { document.body.style.minHeight = '3000px' })
  await page.evaluate(() => window.scrollTo(0, 400))
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(400)
  await abrirAjustes(page)
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  await page.getByRole('button', { name: 'Voltar', exact: true }).click()
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(400)
})

// A barra só vê a largura nova num quadro desenhado (ResizeObserver). Deitar e voltar sem quadro no meio
// não muda a largura que ela viu, e ela não traz o ativo; num aparelho não há giro tão rápido (df-h3lyp).
async function girar(page: Page, width: number, height: number) {
  await page.setViewportSize({ width, height })
  await page.evaluate(() => new Promise(feito => requestAnimationFrame(() => requestAnimationFrame(feito))))
}

test('abrir com ?tela= de um item além da borda rola a barra até ele', async ({ page }) => {
  await page.setViewportSize({ width: ESTREITA, height: 568 })
  await page.goto('?tela=listas')
  await escolher(page, login.nome)
  const listas = barra(page).getByRole('button', { name: 'Listas', exact: true })
  await expect(listas).toHaveAttribute('aria-current', 'page')
  await expect.poll(() => dentroDaLista(page, listas)).toBe(true)
})

test('quem tem um item só vê a barra como antes: no meio da lista, com a letra de 16 px, sem esmaecido', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 })
  await page.goto('')
  await escolher(page, soLista.nome)
  await expect(itensDaBarra(page)).toHaveCount(1)
  await expect.poll(() => esmaecido(page)).toEqual({ esquerda: false, direita: false })
  await conferirBarra(page, 320)
  const lista = (await barra(page).getByRole('list').boundingBox())!
  const pilula = (await itensDaBarra(page).locator('span').boundingBox())!
  expect(Math.abs(pilula.x + pilula.width / 2 - (lista.x + lista.width / 2))).toBeLessThan(1)
})

test('depois de sair, outra pessoa entra no mesmo navegador e vê só o que é dela', async ({ page }) => {
  await page.goto('')
  await escolher(page, login.nome)
  await sair(page)

  await escolher(page, soLista.nome)
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  await expect(barra(page).getByRole('button', { name: 'Finanças', exact: true })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Resumo', exact: true })).toHaveCount(0)
})

test('uma sessão encerrada no servidor leva a tela aberta de volta à pergunta no pedido seguinte', async ({ page, context }) => {
  await page.goto('?tela=listas')
  await escolher(page, login.nome)
  await expect(page.getByRole('heading', { name: 'Compras', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Mercado', exact: true }).click()
  // A lista aberta lê os seus itens ao abrir: a sessão só acaba depois dessa leitura, ou é o 401 dela, e não o do
  // pedido seguinte, que leva à pergunta.
  const itens = page.getByRole('region', { name: 'Itens da lista' })
  await expect(itens).toBeVisible()
  await expect(itens.getByRole('status')).toHaveCount(0)

  // Como um 'pessoas sair' faria: a sessão acaba sem a tela saber.
  expect((await context.request.post('api/sair')).status()).toBe(204)
  await page.getByLabel('Novo item').fill('pão')
  await page.getByRole('button', { name: 'Adicionar' }).click()
  await expect(quemEVoce(page)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Mercado', exact: true })).toHaveCount(0)
})
