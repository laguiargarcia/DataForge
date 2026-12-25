import { test, expect, type Locator, type Page } from '@playwright/test'
import { login, soLista } from '../playwright.config'

// O app do calendário (df-8j22x.17): a segunda página do build, em /calendario/, com a casca dela e a sessão do ninho; e a
// tela Hoje (df-8j22x.18), com o feito e os atrasados (df-8j22x.20), editar, esconder e o filtro (df-8j22x.21); Semana e Mês (df-8j22x.22); e Sem data (df-8j22x.23). O banco é um só na rodada: cada teste cria num dia seu, ou com títulos só dele.
// Cada teste começa num navegador sem sessão. O 401 de quem ainda não entrou o Chromium escreve no console; qualquer
// outro erro de console ou de página reprova o teste.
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

const abas = (page: Page) => page.getByRole('navigation', { name: 'Telas' })
const titulo = (page: Page, nome: string) => page.getByRole('heading', { level: 1, name: nome, exact: true })
const escolher = (page: Page, nome: string) =>
  page.getByRole('region', { name: 'Quem é você?' }).getByRole('button', { name: nome, exact: true }).click()

/** "Dezembro": o alto da tela Mês, no dia da casa. */
function mesDeHoje() {
  const nome = new Date().toLocaleDateString('pt-BR', { month: 'long', timeZone: 'America/Sao_Paulo' })
  return nome[0].toUpperCase() + nome.slice(1)
}

test('o calendário pergunta quem é você, entra e troca entre as quatro abas', async ({ page }) => {
  await page.goto('calendario/')
  await expect(titulo(page, 'Quem é você?')).toBeVisible()
  await expect(abas(page)).toHaveCount(0)
  await escolher(page, login.nome)

  await expect(titulo(page, 'Hoje')).toBeVisible()
  await expect(abas(page).getByRole('button')).toHaveText(['Hoje', 'Semana', 'Mês', 'Sem data'])
  for (const [nome, alto] of [['Semana', 'Semana'], ['Mês', mesDeHoje()], ['Sem data', 'Sem data'], ['Hoje', 'Hoje']]) {
    const aba = abas(page).getByRole('button', { name: nome, exact: true })
    await aba.click()
    await expect(aba).toHaveAttribute('aria-current', 'page')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText([alto])   // só a tela da aba aberta
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), nome).toBe(true)
  }

  await page.reload()   // o aparelho segue com a sessão
  await expect(titulo(page, 'Hoje')).toBeVisible()
})

test('o voltar do celular leva de outra aba a Hoje', async ({ page }) => {
  await page.goto('calendario/')
  await escolher(page, login.nome)
  await abas(page).getByRole('button', { name: 'Semana', exact: true }).click()
  await abas(page).getByRole('button', { name: 'Mês', exact: true }).click()
  await expect(titulo(page, mesDeHoje())).toBeVisible()
  await page.goBack()
  await expect(titulo(page, 'Hoje')).toBeVisible()
  expect(new URL(page.url()).pathname).toBe('/calendario/')
})

test('quem não tem o módulo vê um aviso no lugar das abas e pode trocar de pessoa', async ({ page }) => {
  await page.goto('calendario/')
  await expect(titulo(page, 'Quem é você?')).toBeVisible()
  // Todas as pessoas do esqueleto têm o módulo: a resposta de quem não tem é trocada aqui.
  await page.route('**/api/eu', rota => rota.fulfill({ json: { id: 'p9', nome: 'rui', modulos: ['lista'], admin: false } }))
  await escolher(page, soLista.nome)
  await expect(page.getByText('rui, você ainda não tem acesso ao calendário.')).toBeVisible()
  await expect(abas(page)).toHaveCount(0)
  await page.getByRole('button', { name: 'Trocar de pessoa', exact: true }).click()
  await expect(titulo(page, 'Quem é você?')).toBeVisible()
})

test('a página do calendário tem o nome, os ícones e o manifesto dela', async ({ page }) => {
  await page.goto('calendario')   // sem a barra do fim, o servidor leva ao endereço certo
  await expect(page).toHaveURL(/\/calendario\/$/)
  await expect(page).toHaveTitle('Calendário')
  for (const [rel, tipo] of [['icon', 'image/png'], ['apple-touch-icon', 'image/png'], ['manifest', 'application/manifest+json']]) {
    const endereco = await page.locator(`link[rel="${rel}"]`).evaluate((l: HTMLLinkElement) => l.href)
    expect(new URL(endereco).pathname).toMatch(/^\/calendario\//)
    const r = await page.request.get(endereco)
    expect([r.status(), r.headers()['content-type']], rel).toEqual([200, tipo])
  }
  const manifesto = await (await page.request.get('calendario/app.webmanifest')).json() as { start_url: string; icons: { src: string }[] }
  expect(manifesto.start_url).toBe('/calendario/')
  for (const { src } of manifesto.icons) expect((await page.request.get(`calendario/${src}`)).status(), src).toBe(200)
})

test('quem entrou pelo calendário já está no ninho em /, que segue com o nome e a barra dele', async ({ page }) => {
  await page.goto('calendario/')
  await escolher(page, soLista.nome)
  await expect(titulo(page, 'Hoje')).toBeVisible()
  await page.goto('')
  await expect(page).toHaveTitle('ninho')
  await expect(titulo(page, 'Compras')).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Módulos' }).getByRole('button')).toHaveText(['Listas'])
  await expect(abas(page)).toHaveCount(0)
})

/** Um título só desta volta: o CI repete o teste que o PR mudou, e o que cada volta cria fica no mesmo banco. */
const so = (nome: string) => `${nome} de teste ${String(test.info().repeatEachIndex).padStart(2, '0')}`

/** Entra como `nome` e espera a tela Hoje com o dia lido. */
async function entrar(page: Page, nome = login.nome) {
  await page.goto('calendario/')
  await escolher(page, nome)
  await expect(page.getByRole('button', { name: 'Criar', exact: true })).toBeVisible()
}

const folha = (page: Page) => page.getByRole('dialog', { name: 'Criar' })

/** Abre o "+", preenche com `preencher` e cria. */
async function criar(page: Page, nome: string, preencher: (aberta: Locator) => Promise<void> = async () => undefined) {
  await page.getByRole('button', { name: 'Criar', exact: true }).click()
  await folha(page).getByLabel('Título').fill(nome)
  await preencher(folha(page))
  await folha(page).getByRole('button', { name: 'Criar', exact: true }).click()
  await expect(folha(page)).toHaveCount(0)
}

/** Leva um campo de dia `dias` para a frente. */
async function adiar(campo: Locator, dias: number) {
  const dia = new Date(`${await campo.inputValue()}T00:00:00Z`)
  dia.setUTCDate(dia.getUTCDate() + dias)
  await campo.fill(dia.toISOString().slice(0, 10))
}

const naLista = (page: Page, lista: string, nome: string) =>
  page.getByRole('list', { name: lista }).getByRole('listitem').filter({ hasText: nome })
const andar = (page: Page, para: 'anterior' | 'seguinte') => page.getByRole('button', { name: `Dia ${para}` }).click()

/** Um dedo que vai de `de` a `ate` na página, com o toque do aparelho. */
async function dedo(page: Page, de: [number, number], ate: [number, number]) {
  const cdp = await page.context().newCDPSession(page)
  const ponto = (k: number) => [{ x: de[0] + (ate[0] - de[0]) * k, y: de[1] + (ate[1] - de[1]) * k }]
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: ponto(0) })
  for (const k of [0.25, 0.5, 0.75, 1]) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: ponto(k) })
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
}

test('pelo "+" se cria um compromisso, um afazer e um lembrete, que ficam no dia depois de recarregar', async ({ page }) => {
  await entrar(page)
  await criar(page, so('Dentista'))
  await criar(page, so('Lixo'), aberta => aberta.getByRole('button', { name: 'Afazer' }).click())
  await criar(page, so('Feira'), aberta => aberta.getByRole('button', { name: 'Lembrete' }).click())
  for (const vez of ['criados', 'depois de recarregar']) {
    await expect(naLista(page, 'Lembretes', so('Feira')), vez).toBeVisible()
    await expect(naLista(page, 'A fazer', so('Lixo')), vez).toBeVisible()
    await expect(naLista(page, 'Compromissos com hora', so('Dentista')), vez).toContainText('09:00 – 10:00')
    await page.reload()
  }
})

test('o que um cria aparece no outro celular sem recarregar', async ({ page, browser }) => {
  await entrar(page)
  const contexto = await browser.newContext()
  try {
    const outra = await contexto.newPage()
    await entrar(outra, soLista.nome)
    await criar(page, so('Visita'), aberta => aberta.getByRole('button', { name: 'Afazer' }).click())
    await expect(outra.getByText(so('Visita'))).toBeVisible({ timeout: 30_000 })
    await expect(naLista(outra, 'A fazer', so('Visita')).getByRole('img', { name: login.nome })).toBeVisible()
  } finally {
    await contexto.close()
  }
})

const editar = (page: Page) => page.getByRole('dialog', { name: 'Editar' })

/** Um toque no item o mostra, e Editar abre os campos. */
async function abrirParaEditar(page: Page, nome: string) {
  await page.getByText(nome).click()
  await page.getByRole('dialog', { name: 'Ver' }).getByRole('button', { name: 'Editar' }).click()
}

test('o que se esconde não aparece no outro celular, nem no filtro dele; mostrado de novo, aparece', async ({ page, browser }) => {
  await entrar(page)
  const contexto = await browser.newContext()
  try {
    const outra = await contexto.newPage()
    await entrar(outra, soLista.nome)
    const [segredo, sinal] = [so('Presente'), so('Mercado')]
    const afazer = (aberta: Locator) => aberta.getByRole('button', { name: 'Afazer' }).click()
    await criar(page, segredo, async aberta => {
      await afazer(aberta)
      await aberta.getByRole('button', { name: 'Mais opções' }).click()
      await aberta.getByRole('switch', { name: /^Esconder de/ }).click()
    })
    await expect(naLista(page, 'A fazer', segredo).getByRole('img', { name: 'Escondido' })).toBeVisible()
    await criar(page, sinal, afazer)
    await outra.reload()   // sem esperar a releitura, que é do teste acima
    await expect(outra.getByText(sinal)).toBeVisible()
    await expect(outra.getByText(segredo)).toHaveCount(0)
    await outra.getByRole('group', { name: 'De quem' }).getByRole('button', { name: login.nome, exact: true }).click()
    await expect(outra.getByText(sinal)).toBeVisible()
    await expect(outra.getByText(segredo)).toHaveCount(0)

    await abrirParaEditar(page, segredo)
    await editar(page).getByRole('switch', { name: /^Esconder de/ }).click()
    await editar(page).getByRole('button', { name: 'Salvar' }).click()
    await expect(page.getByRole('status')).toContainText('Salvo')
    await outra.reload()
    await expect(outra.getByText(segredo)).toBeVisible()
  } finally {
    await contexto.close()
  }
})

test('um toque no item o mostra; Editar o muda e o apaga, e Desfazer o devolve', async ({ page }) => {
  await entrar(page)
  await criar(page, so('Oculista'))
  await abrirParaEditar(page, so('Oculista'))
  await editar(page).getByLabel('Começa').fill('15:00')
  await editar(page).getByRole('button', { name: 'Nós dois' }).click()
  await editar(page).getByRole('button', { name: 'Salvar' }).click()
  const oculista = naLista(page, 'Compromissos com hora', so('Oculista'))
  await expect(oculista).toContainText('15:00 – 16:00')
  await expect(oculista.getByRole('img', { name: 'Nós dois' })).toBeVisible()
  await abrirParaEditar(page, so('Oculista'))
  await editar(page).getByRole('button', { name: 'Apagar' }).click()
  await expect(page.getByRole('status')).toContainText('Apagado')
  await expect(oculista).toHaveCount(0)
  await page.getByRole('button', { name: 'Desfazer' }).click()
  await expect(oculista).toBeVisible()
  // Não fica no banco: as voltas do CI encheriam a mesma hora de colunas estreitas demais para o toque.
  await abrirParaEditar(page, so('Oculista'))
  await editar(page).getByRole('button', { name: 'Apagar' }).click()
  await expect(oculista).toHaveCount(0)
})

test('um compromisso de três dias inteiros aparece nos três, acima das horas', async ({ page }) => {
  await entrar(page)
  await criar(page, so('Viagem'), async aberta => {
    await adiar(aberta.getByLabel('Dia', { exact: true }), 7)
    await aberta.getByRole('switch', { name: 'Dia inteiro' }).click()
    await adiar(aberta.getByLabel('Até', { exact: true }), 2)
  })
  const viagem = naLista(page, 'Dia inteiro', so('Viagem'))
  for (const dia of ['primeiro', 'segundo', 'terceiro']) {
    await expect(viagem, dia).toBeVisible()
    await andar(page, 'seguinte')
  }
  await expect(page.getByText('Dia livre')).toBeVisible()
})

test('um compromisso das 20:00 às 00:30 diz que acaba no dia seguinte e aparece nos dois dias', async ({ page }) => {
  await entrar(page)
  await criar(page, so('Jantar'), async aberta => {
    await aberta.getByLabel('Começa').fill('20:00')
    await aberta.getByLabel('Termina').fill('00:30')
    await expect(aberta.getByText(/^Termina no dia seguinte/)).toBeVisible()
  })
  const jantar = naLista(page, 'Compromissos com hora', so('Jantar'))
  await expect(jantar).toContainText('20:00 – amanhã 00:30')
  await andar(page, 'seguinte')
  await expect(titulo(page, 'Amanhã')).toBeVisible()
  await expect(jantar).toContainText('hoje 20:00 – 00:30')
  // Só a parte do dia: começa no alto da faixa, na linha da meia-noite.
  const [bloco, meiaNoite] = await Promise.all([jantar.boundingBox(), page.getByRole('button', { name: 'Criar às 00:00' }).boundingBox()])
  expect(Math.abs(bloco!.y - meiaNoite!.y)).toBeLessThan(3)
  expect(bloco!.height).toBeLessThan(meiaNoite!.height)
})

test('o dedo para o lado troca o dia, e uma hora vazia cria a partir dela', async ({ page }) => {
  await entrar(page)
  await andar(page, 'anterior')
  await andar(page, 'anterior')
  await criar(page, so('Passeio'))
  await page.getByRole('button', { name: 'Criar às 11:00' }).click()
  await expect(folha(page).getByLabel('Começa')).toHaveValue('11:00')
  await expect(folha(page).getByLabel('Termina')).toHaveValue('12:00')
  await folha(page).getByRole('button', { name: 'Fechar' }).click({ position: { x: 20, y: 20 } })
  await expect(folha(page)).toHaveCount(0)
  await dedo(page, [300, 300], [120, 305])
  await expect(titulo(page, 'Ontem')).toBeVisible()
  await dedo(page, [300, 300], [120, 305])
  await expect(titulo(page, 'Hoje')).toBeVisible()
  await dedo(page, [120, 300], [300, 305])
  await expect(titulo(page, 'Ontem')).toBeVisible()
  await page.getByRole('button', { name: 'Hoje', exact: true }).first().click()
  await expect(titulo(page, 'Hoje')).toBeVisible()
})

/** Espera que a folha acabe de subir, de descer ou de voltar ao lugar. */
const parada = (page: Page) => folha(page).evaluate(d => Promise.all(d.getAnimations({ subtree: true }).map(a => a.finished)).then(() => undefined))

test('a folha desce com o dedo na alça e com o voltar do celular', async ({ page }) => {
  await entrar(page)
  const abrir = async () => {
    await page.getByRole('button', { name: 'Criar', exact: true }).click()
    await expect(folha(page).getByLabel('Título')).toBeFocused()
    await parada(page)
    const alca = await folha(page).getByTestId('alca').boundingBox()
    return [alca!.x + alca!.width / 2, alca!.y + alca!.height / 2] as const
  }
  const [x, y] = await abrir()
  await dedo(page, [x, y], [x, y + 50])
  await parada(page)
  await expect(folha(page)).toBeVisible()   // puxada pouco, volta ao lugar
  await dedo(page, [x, y], [x, y + 160])
  await expect(folha(page)).toHaveCount(0)
  await abrir()
  await page.goBack()
  await expect(folha(page)).toHaveCount(0)
  await expect(titulo(page, 'Hoje')).toBeVisible()
  await abrir()
  await page.keyboard.press('Escape')
  await expect(folha(page)).toHaveCount(0)
})

test('enquanto o pedido não volta nada fecha a folha: nem o voltar, nem o dedo, nem Esc', async ({ page }) => {
  await entrar(page)
  let soltar = () => {}
  const solto = new Promise<void>(r => { soltar = r })
  await page.route('**/api/calendario/itens', async rota => {
    await solto
    await rota.continue()
  })
  await page.getByRole('button', { name: 'Criar', exact: true }).click()
  await folha(page).getByLabel('Título').fill(so('Preso'))
  await folha(page).getByRole('button', { name: 'Criar', exact: true }).click()
  const enviando = folha(page).getByRole('button', { name: 'Criando…' })
  await expect(enviando).toBeVisible()
  const alca = (await folha(page).getByTestId('alca').boundingBox())!
  await page.goBack()
  await expect(enviando).toBeVisible()
  await page.goBack()   // de novo: a guarda voltou, e o app não fecha
  await expect(enviando).toBeVisible()
  await dedo(page, [195, alca.y + 15], [195, alca.y + 200])
  await page.keyboard.press('Escape')
  await page.keyboard.press('Escape')
  await parada(page)   // se alguma delas a fizesse descer, acabaria fora da vista
  await expect(enviando).toBeInViewport()
  soltar()
  await expect(folha(page)).toHaveCount(0)
  await expect(naLista(page, 'Compromissos com hora', so('Preso'))).toBeVisible()
})

test('criado noutro dia, a tela abre no alto dele', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 360 })
  await entrar(page)
  for (let i = 0; i < 4; i++) await andar(page, 'anterior')
  await criar(page, so('Obra'))
  await expect(naLista(page, 'Compromissos com hora', so('Obra'))).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(50)
  await criar(page, so('Vistoria'), aberta => adiar(aberta.getByLabel('Dia', { exact: true }), 11))
  await expect(naLista(page, 'Compromissos com hora', so('Vistoria'))).toBeVisible()
  await expect.poll(() => page.evaluate(() => history.state)).toBeNull()   // fechar a folha tirou a entrada dela do histórico
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))   // e o navegador, que devolve a rolagem até o quadro seguinte
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
})

/** Cria ontem um afazer, que hoje já está atrasado, e volta a hoje. */
async function atrasar(page: Page, nome: string) {
  await andar(page, 'anterior')
  await criar(page, nome, aberta => aberta.getByRole('button', { name: 'Afazer' }).click())
  await expect(naLista(page, 'A fazer', nome)).toBeVisible()
  await page.getByRole('button', { name: 'Hoje', exact: true }).first().click()
  await expect(naLista(page, 'Atrasados', nome)).toContainText('era para ontem')
}

test('um atrasado se marca, o aviso fica acima do "+" e Desfazer o devolve; marcado de novo, fica nos Feitos', async ({ page }) => {
  await entrar(page)
  await atrasar(page, so('Regar'))
  const circulo = page.getByRole('checkbox', { name: so('Regar') })
  await circulo.click()
  await expect(circulo).toBeChecked()
  const desfazer = page.getByRole('button', { name: 'Desfazer' })
  await expect(page.getByRole('status')).toContainText('Feito')
  await expect(naLista(page, 'Atrasados', so('Regar'))).toHaveCount(0)
  const [aviso, mais] = await Promise.all([desfazer.boundingBox(), page.getByRole('button', { name: 'Criar', exact: true }).boundingBox()])
  expect(aviso!.y + aviso!.height).toBeLessThanOrEqual(mais!.y)
  await desfazer.click()
  await expect(naLista(page, 'Atrasados', so('Regar'))).toContainText('era para ontem')
  await expect(circulo).not.toBeChecked()

  await circulo.click()
  await expect(page.getByRole('status')).toContainText('Feito')
  await page.reload()
  await expect(circulo).toBeHidden()   // recolhido
  await page.getByText(/^Feitos \(/).click()
  await expect(naLista(page, 'Feitos', so('Regar'))).toBeVisible()
  await expect(circulo).toBeChecked()
})

test('um atrasado se remarca para amanhã, e Desfazer o devolve com a data que tinha', async ({ page }) => {
  await entrar(page)
  await atrasar(page, so('Pintar'))
  const remarcar = async () => {
    await page.getByRole('button', { name: `Remarcar ${so('Pintar')}` }).click()
    await page.getByRole('dialog', { name: 'Remarcar' }).getByRole('button', { name: 'Amanhã' }).click()
    await expect(page.getByRole('status')).toContainText('Foi para amanhã')
    await expect(naLista(page, 'Atrasados', so('Pintar'))).toHaveCount(0)
  }
  await remarcar()
  await page.getByRole('button', { name: 'Desfazer' }).click()
  await expect(naLista(page, 'Atrasados', so('Pintar'))).toContainText('era para ontem')
  await remarcar()
  await andar(page, 'seguinte')
  await expect(naLista(page, 'A fazer', so('Pintar'))).toBeVisible()
})

test('sem rede a marca não fica: a tela volta ao que era e diz', async ({ page }) => {
  await entrar(page)
  await atrasar(page, so('Varrer'))
  await page.route('**/api/calendario/itens/*/feito', rota => rota.abort())
  const circulo = page.getByRole('checkbox', { name: so('Varrer') })
  await circulo.click()
  await expect(page.getByRole('alert')).toContainText(`Não foi possível marcar “${so('Varrer')}”`)
  await expect(circulo).not.toBeChecked()
  await expect(naLista(page, 'Atrasados', so('Varrer'))).toBeVisible()
  problemas = problemas.filter(p => !p.includes('ERR_FAILED'))   // o pedido que se cortou aqui
})

test('pelo teclado, marcar passa o foco ao círculo seguinte', async ({ page }) => {
  await entrar(page)
  await atrasar(page, so('Podar'))
  await atrasar(page, so('Adubar'))
  const circulos = page.getByRole('list', { name: 'Atrasados' }).getByRole('checkbox')
  const nomes = await circulos.evaluateAll(cs => cs.map(c => c.getAttribute('aria-label')))
  const onde = Math.min(...[so('Podar'), so('Adubar')].map(n => nomes.indexOf(n)))
  await circulos.nth(onde).press('Space')
  await expect(naLista(page, 'Atrasados', nomes[onde]!)).toHaveCount(0)
  await expect(page.getByRole('checkbox', { name: nomes[onde + 1]! })).toBeFocused()
})

test('em 320 px o atrasado de título comprido e a folha Remarcar cabem', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await entrar(page)
  const nome = so('Levar o aspirador para a assistência técnica do bairro vizinho')
  await atrasar(page, nome)
  const cabe = () => page.evaluate(() => [...document.querySelectorAll('main *, dialog *')].every(e => e.getBoundingClientRect().right <= 320))
  await expect.poll(cabe).toBe(true)   // o dia ainda entra de lado
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)   // o filtro também
  await page.getByText(nome).click()
  const ver = page.getByRole('dialog', { name: 'Ver' })
  await expect(ver).toBeVisible()
  await expect.poll(cabe).toBe(true)
  await ver.getByRole('button', { name: 'Editar' }).click()
  await expect(editar(page).getByRole('button', { name: 'Salvar' })).toBeVisible()
  await expect.poll(cabe).toBe(true)
  await page.goBack()
  await page.getByRole('button', { name: `Remarcar ${nome}` }).click()
  const aberta = page.getByRole('dialog', { name: 'Remarcar' })
  const dia = new Date()
  dia.setDate(dia.getDate() + 40)
  const campo = aberta.getByLabel('Outro dia')
  const cor = () => campo.evaluate(c => getComputedStyle(c).color)
  await expect(aberta.getByText('Escolher')).toBeVisible()
  expect(await cor()).toMatch(/, 0\)$/)   // o formato que o navegador escreve não aparece por baixo
  await campo.focus()
  await expect(aberta.getByText('Escolher')).toBeHidden()
  expect(await cor()).not.toMatch(/, 0\)$/)
  await campo.fill(dia.toISOString().slice(0, 10))
  await expect(aberta.getByRole('button', { name: /^Remarcar para/ })).toBeVisible()
  await expect.poll(cabe).toBe(true)
})

// A língua do navegador, e não a da página, decide o formato do campo de hora: 22:58 ou 10:58 PM.
for (const LANGUAGE of ['pt_BR', 'en_US']) {
  test(`as horas cabem inteiras em 320 px (${LANGUAGE})`, async ({ playwright, browserName, baseURL }) => {
    const navegador = await playwright[browserName].launch({ env: { ...process.env, LANGUAGE } })
    try {
      const page = await navegador.newPage({ baseURL, viewport: { width: 320, height: 640 } })
      await entrar(page)
      await page.getByRole('button', { name: 'Criar', exact: true }).click()
      for (const nome of ['Começa', 'Termina']) {
        await folha(page).getByLabel(nome).fill('22:58')
        const [tem, precisa] = await folha(page).getByLabel(nome).evaluate((campo: HTMLInputElement) => {
          const solto = campo.cloneNode() as HTMLInputElement
          solto.style.cssText = 'position: absolute; width: max-content'
          campo.closest('form')!.append(solto)
          const larguras = [campo.offsetWidth, solto.offsetWidth]
          solto.remove()
          return larguras
        })
        expect(tem, nome).toBeGreaterThanOrEqual(precisa)
      }
      expect(await folha(page).evaluate(d => [...d.querySelectorAll('form *')].every(e => e.getBoundingClientRect().right <= 320))).toBe(true)
    } finally {
      await navegador.close()
    }
  })
}

const doMes = (page: Page, dia: number) => page.getByRole('group', { name: 'Dias do mês' }).getByRole('button', { name: new RegExp(`, ${dia} de `) })
const daSemana = (page: Page) => page.getByRole('group', { name: 'Dias da semana' })
const irPara = (page: Page, aba: string) => abas(page).getByRole('button', { name: aba, exact: true }).click()

test('no Mês, tocar num dia mostra os itens dele, com a marca na grade, e a Semana abre no mesmo dia', async ({ page }) => {
  await entrar(page)
  await irPara(page, 'Mês')
  await page.getByRole('button', { name: 'Mês seguinte' }).click()
  await doMes(page, 15).click()
  await criar(page, so('Vacina'))
  const vacina = naLista(page, 'Horários', so('Vacina'))
  await expect(vacina).toContainText('09:00 – 10:00')
  await expect(doMes(page, 15).getByTestId('marcas').locator('[data-tipo=compromisso]').first()).toBeVisible()
  await doMes(page, 16).click()
  await expect(vacina).toHaveCount(0)
  await doMes(page, 15).click()
  await expect(vacina).toBeVisible()
  await irPara(page, 'Semana')
  await expect(daSemana(page).getByRole('button', { pressed: true })).toHaveAccessibleName(/, 15 de /)
  await expect(vacina).toBeVisible()
})

test('uma etiqueta criada no "+" dá a cor ao item no dia e no mês, e apagada a tira', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await entrar(page)
  await irPara(page, 'Mês')
  await page.getByRole('button', { name: 'Mês seguinte' }).click()
  await doMes(page, 19).click()
  await irPara(page, 'Hoje')
  const etiqueta = `casa ${test.info().repeatEachIndex}`
  await criar(page, so('Faxina'), async aberta => {
    await aberta.getByRole('button', { name: 'Mais opções' }).click()
    await aberta.getByRole('button', { name: 'Nova etiqueta' }).click()
    await aberta.getByLabel('Nome da etiqueta').fill(etiqueta)
    await aberta.getByRole('button', { name: 'Rosa' }).click()
    expect(await aberta.evaluate(d => [...d.querySelectorAll('form *')].every(e => e.getBoundingClientRect().right <= 320))).toBe(true)
    await aberta.getByRole('button', { name: 'Criar etiqueta' }).click()
    await expect(aberta.getByRole('button', { name: etiqueta, exact: true })).toHaveAttribute('aria-pressed', 'true')
  })
  const faxina = naLista(page, 'Compromissos com hora', so('Faxina'))
  await expect(faxina).toHaveCSS('background-color', 'rgb(242, 198, 194)')
  await irPara(page, 'Mês')
  const marca = doMes(page, 19).getByTestId('marcas').locator('[data-tipo=compromisso]')
  await expect(marca).toHaveCSS('background-color', 'rgb(186, 114, 106)')
  await page.getByText(so('Faxina')).click()
  await page.getByRole('dialog', { name: 'Ver' }).getByRole('button', { name: 'Editar' }).click()
  await editar(page).getByRole('button', { name: 'Editar etiqueta' }).click()
  await editar(page).getByRole('button', { name: 'Apagar etiqueta' }).click()
  await expect(editar(page).getByText('Etiqueta apagada')).toBeVisible()
  await editar(page).getByRole('button', { name: 'Salvar' }).click()
  await expect(marca).toHaveCSS('background-color', 'rgb(91, 98, 117)')
  // Não fica no banco: a volta seguinte do CI conta as marcas do mesmo dia.
  await page.getByText(so('Faxina')).click()
  await page.getByRole('dialog', { name: 'Ver' }).getByRole('button', { name: 'Editar' }).click()
  await editar(page).getByRole('button', { name: 'Apagar', exact: true }).click()
  await expect(marca).toHaveCount(0)
})

test('o dedo para o lado troca a semana e o mês, também sobre os dias', async ({ page }) => {
  await entrar(page)
  await irPara(page, 'Semana')
  await expect(daSemana(page).getByRole('button', { pressed: true })).toHaveAttribute('aria-current', 'date')
  const meio = async (grupo: Locator) => {
    const caixa = (await grupo.boundingBox())!
    return caixa.y + caixa.height / 2
  }
  const y = await meio(daSemana(page))
  await dedo(page, [300, y], [120, y])
  await expect(daSemana(page).locator('[aria-current=date]')).toHaveCount(0)
  await dedo(page, [120, 500], [300, 505])
  await expect(daSemana(page).locator('[aria-current=date]')).toHaveAttribute('aria-pressed', 'true')
  await irPara(page, 'Mês')
  await expect(titulo(page, mesDeHoje())).toBeVisible()
  const grade = await meio(page.getByRole('group', { name: 'Dias do mês' }))
  await dedo(page, [300, grade], [120, grade])
  await expect(titulo(page, mesDeHoje())).toHaveCount(0)
  await expect(doMes(page, 1).first()).toHaveAttribute('aria-pressed', 'true')
  await dedo(page, [120, grade], [300, grade])
  await expect(titulo(page, mesDeHoje())).toBeVisible()
})

test('em 320 px a semana e o mês cabem, cada dia com altura para o dedo, e os dias da semana ficam à vista com a lista rolada', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 480 })
  await entrar(page)
  for (const [aba, grupo] of [['Semana', 'Dias da semana'], ['Mês', 'Dias do mês']]) {
    await irPara(page, aba)
    const dias = page.getByRole('group', { name: grupo }).getByRole('button')
    await expect(dias.first()).toBeVisible()
    const caixas = await dias.evaluateAll(ds => ds.map(d => d.getBoundingClientRect()).map(({ left, right, height }) => ({ left, right, height })))
    for (const { left, right, height } of caixas) {
      expect(left).toBeGreaterThanOrEqual(0)
      expect(right).toBeLessThanOrEqual(320)
      expect(height).toBeGreaterThanOrEqual(44)
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  }
  await irPara(page, 'Semana')
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await expect(daSemana(page)).toBeInViewport({ ratio: 1 })
})

test('com a lista rolada, um toque num dia da semana ou no filtro nunca cai no círculo de um afazer que passa por baixo', async ({ page }) => {
  await entrar(page)
  await irPara(page, 'Semana')
  await page.getByRole('button', { name: 'Semana seguinte' }).click()
  await page.getByRole('button', { name: 'Semana seguinte' }).click()
  for (const n of [1, 2, 3, 4, 5, 6, 7, 8]) {
    await criar(page, so(`Tarefa ${n}`), aberta => aberta.getByRole('button', { name: 'Afazer', exact: true }).click())
  }
  await expect(naLista(page, 'A fazer', so('Tarefa 8'))).toBeVisible()
  const cobertos = await page.evaluate(() => {
    const achados: string[] = []
    let rolou = 0
    for (let y = 0; y <= document.documentElement.scrollHeight - innerHeight; y += 5) {
      scrollTo(0, y)
      rolou = scrollY
      for (const botao of document.querySelectorAll('header button')) {
        const { left, top, width, height } = botao.getBoundingClientRect()
        if (width === 0) continue   // o cabeçalho da tela que não está aberta
        const emCima = document.elementFromPoint(left + width / 2, top + height / 2)
        if (!botao.contains(emCima)) achados.push(`${y}: ${botao.textContent}`)
      }
    }
    return { achados, rolou }
  })
  expect(cobertos.rolou).toBeGreaterThan(100)
  expect(cobertos.achados).toEqual([])
})

test('em 320 e 375 px o nome do mês não se corta, com o botão Hoje ao lado ou embaixo', async ({ page }) => {
  await entrar(page)
  await irPara(page, 'Mês')
  for (const width of [320, 375]) {
    await page.setViewportSize({ width, height: 568 })
    for (let n = 0; n < 12; n++) {
      await page.getByRole('button', { name: 'Mês seguinte' }).click()
      const [nome, botao] = [page.getByRole('heading', { level: 1 }), page.getByRole('button', { name: 'Mês seguinte' })]
      const [a, b] = [(await nome.boundingBox())!, (await botao.boundingBox())!]
      expect(a.x + a.width <= width && (a.x + a.width <= b.x || a.y + a.height <= b.y)).toBe(true)
      expect(await nome.evaluate(e => e.scrollWidth <= e.clientWidth)).toBe(true)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    }
  }
})

const proximos = (page: Page) => page.getByRole('list', { name: 'Próximos sete dias' }).getByRole('listitem')

/** Cria na tela Sem data um afazer sem dia. */
async function criarSemData(page: Page, nome: string) {
  await irPara(page, 'Sem data')
  await criar(page, nome)
  await expect(naLista(page, 'A fazer', nome)).toBeVisible()
}

/** Leva o item pelos dois tracinhos, com o dedo, até o dia que vem `n` dias depois de hoje. */
async function arrastar(page: Page, nome: string, n: number) {
  const tracinhos = naLista(page, 'A fazer', nome).getByTestId('tracinhos')
  await tracinhos.evaluate(e => e.scrollIntoView({ block: 'center' }))   // fora de baixo do cabeçalho e do aviso
  const [de, ate] = [(await tracinhos.boundingBox())!, (await proximos(page).nth(n).boundingBox())!]
  await dedo(page, [de.x + de.width / 2, de.y + de.height / 2], [ate.x + ate.width / 2, ate.y + ate.height / 2])
}

test('um afazer sem data se arrasta até um dia: sai daqui e fica nele, e Desfazer o traz de volta', async ({ page }) => {
  await entrar(page)
  await criarSemData(page, so('Emoldurar'))
  const aqui = naLista(page, 'A fazer', so('Emoldurar'))
  await arrastar(page, so('Emoldurar'), 1)
  await expect(page.getByRole('status')).toContainText('Foi para amanhã')
  await expect(aqui).toHaveCount(0)
  await page.getByRole('button', { name: 'Desfazer' }).click()
  await expect(aqui).toBeVisible()

  await arrastar(page, so('Emoldurar'), 1)
  await expect(aqui).toHaveCount(0)
  await irPara(page, 'Hoje')
  await expect(page.getByText(so('Emoldurar'))).toHaveCount(0)
  await andar(page, 'seguinte')
  await expect(naLista(page, 'A fazer', so('Emoldurar'))).toBeVisible()
})

test('em Sem data, um toque num dos sete dias abre Hoje nele, com o que se arrastou até lá', async ({ page }) => {
  await entrar(page)
  await criarSemData(page, so('Encerar'))
  await arrastar(page, so('Encerar'), 2)
  await expect(page.getByRole('status')).toContainText(/^Foi para/)
  await expect(page.getByRole('heading', { level: 1, name: 'Sem data' })).toBeVisible()   // soltar não é tocar
  await proximos(page).nth(2).getByRole('button').click()
  await expect(page.getByRole('heading', { level: 1, name: 'Sem data' })).toHaveCount(0)
  await expect(page.getByRole('navigation', { name: 'Telas' }).getByRole('button', { name: 'Hoje' })).toHaveAttribute('aria-current', 'page')
  await expect(naLista(page, 'A fazer', so('Encerar'))).toBeVisible()
})

test('sem arrastar, a folha do item lhe dá um dia, e a dele o devolve aos sem data; marcado, fica feito', async ({ page }) => {
  await entrar(page)
  await criarSemData(page, so('Envernizar'))
  const trocar = async () => {
    await abrirParaEditar(page, so('Envernizar'))
    await editar(page).getByRole('switch', { name: 'Sem data' }).click()
    await editar(page).getByRole('button', { name: 'Salvar' }).click()
    await expect(editar(page)).toHaveCount(0)
  }
  await trocar()
  await expect(page.getByText(so('Envernizar'))).toHaveCount(0)
  await irPara(page, 'Hoje')
  await expect(naLista(page, 'A fazer', so('Envernizar'))).toBeVisible()
  await trocar()
  await expect(page.getByRole('status')).toContainText('Ficou sem data')
  await irPara(page, 'Sem data')
  await page.getByRole('checkbox', { name: so('Envernizar') }).click()
  await expect(naLista(page, 'A fazer', so('Envernizar'))).toHaveCount(0)
  await page.getByText(/^Feitos \(/).filter({ visible: true }).click()
  await expect(naLista(page, 'Feitos', so('Envernizar'))).toBeVisible()
})

test('em 320 px a tela Sem data cabe, e com a lista rolada os dias seguem à vista e recebem o item', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 568 })
  await entrar(page)
  for (const n of [1, 2, 3, 4, 5, 6, 7]) await criarSemData(page, so(`Limpar o armário de cima da cozinha ${n}`))
  await expect.poll(() => page.evaluate(() => [...document.querySelectorAll('main *, header *')].every(e => e.getBoundingClientRect().right <= 320))).toBe(true)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  const ultimo = so('Limpar o armário de cima da cozinha 7')
  await arrastar(page, ultimo, 6)
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0)
  await expect(naLista(page, 'A fazer', ultimo)).toHaveCount(0)
  await expect(page.getByRole('status')).toContainText(/^Foi para/)
})

test('a inicial abre a conta, e Trocar de pessoa volta à pergunta', async ({ page }) => {
  await entrar(page)
  await page.getByRole('button', { name: `Conta de ${login.nome}` }).click()
  await page.getByRole('dialog', { name: 'Conta' }).getByRole('button', { name: 'Trocar de pessoa' }).click()
  await expect(titulo(page, 'Quem é você?')).toBeVisible()
  await escolher(page, soLista.nome)
  await expect(page.getByRole('button', { name: `Conta de ${soLista.nome}` })).toBeVisible()
})
