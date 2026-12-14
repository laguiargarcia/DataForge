import { test, expect, type Locator, type Page, type Route } from '@playwright/test'
import { soAgenda } from '../playwright.config'

// A tela da agenda (df-8x0m.23.21.6). O esqueleto não tem conta do Google: sem a rota simulada, o
// servidor de verdade diz "sem conta" (primeiro caso); nos outros, a rota /api/agenda/eventos é
// simulada com eventos falsos, escritos em UTC como uma agenda em outro fuso os escreve. O navegador
// do teste está em America/Sao_Paulo (playwright.config.ts), sem horário de verão: -03:00.

let problemas: string[] = []

test.beforeEach(async ({ page }) => {
  problemas = []
  page.on('console', m => { if (m.type() === 'error' && !m.text().includes('503')) problemas.push(`console: ${m.text()}`) })
  page.on('pageerror', e => problemas.push(`pageerror: ${e.message}`))
  const r = await page.context().request.post('api/entrar', { data: soAgenda })
  expect(r.status()).toBe(204)
})
test.afterEach(() => { expect(problemas).toEqual([]) })

const SAO_PAULO = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo' })
const dia = (dias: number) => SAO_PAULO.format(Date.now() + dias * 86_400_000)
const HOJE = dia(0)
const AMANHA = dia(1)
const FONTE = 'agenda-falsa-que-nunca-aparece'

type Evento = { id: string; titulo: string; inicio: string; fim: string; dia_inteiro: boolean; local: string; de_quem: string }
const evento = (e: Partial<Evento> & { id: string }): Evento & { fonte: string } => ({
  fonte: FONTE, titulo: e.id, inicio: HOJE, fim: AMANHA, dia_inteiro: true, local: '', de_quem: 'conjunto', ...e,
})

const resposta = (eventos: unknown[], resto: object = {}) =>
  ({ eventos, copiado_em: null, desatualizada: false, reautorizar: [], sem_conta: false, ...resto })

async function simular(page: Page, corpo: (url: URL) => unknown | Promise<unknown>) {
  const pedidos: URL[] = []
  await page.route('**/api/agenda/eventos*', async (rota: Route) => {
    const url = new URL(rota.request().url())
    pedidos.push(url)
    await rota.fulfill({ json: await corpo(url) })
  })
  return pedidos
}

const eventosDe = (page: Page) => page.getByRole('region', { name: 'Eventos' })
// As marcas de quem é (df-cg9gu): bolinhas com a inicial, fora da árvore de acessibilidade.
const marcasDe = (local: Locator) => local.locator('[aria-hidden="true"] > span')
const corDe = (local: Locator) => local.evaluate(e => getComputedStyle(e).backgroundColor)
const filtro = (page: Page, rotulo: string) =>
  page.getByRole('group', { name: 'De quem' }).getByRole('button', { name: rotulo, exact: true })

test('sem conta do Google, a tela diz que ela é ligada no servidor e não oferece botão para isso', async ({ page }) => {
  await page.goto('')
  await expect(page.getByRole('heading', { name: 'Agenda', exact: true })).toBeVisible()
  await expect(eventosDe(page)).toContainText('Ainda não há conta do Google ligada à agenda. Ela é ligada no servidor da casa, não por aqui.')
  await expect(eventosDe(page).getByRole('button')).toHaveCount(0)
})

test('mostra os dias com evento no fuso do aparelho, ordenados, com o filtro de quem e sem a fonte', async ({ page }) => {
  const pessoas = (await (await page.context().request.get('api/pessoas')).json()).pessoas as { id: string; nome: string }[]
  const ana = pessoas.find(p => p.nome === 'ana')!.id
  const pedidos = await simular(page, () => resposta([
    // 22h de Brasília escritas em UTC: já é o dia seguinte no texto, mas é hoje no aparelho.
    evento({ id: 'noite', titulo: 'Jantar', inicio: `${AMANHA}T01:00:00+00:00`, fim: `${AMANHA}T03:00:00+00:00`, dia_inteiro: false, de_quem: ana, local: 'Casa da vó' }),
    evento({ id: 'feriado', titulo: 'Feriado' }),
    evento({ id: 'manha', titulo: '', inicio: `${HOJE}T09:00:00-03:00`, fim: `${HOJE}T10:00:00-03:00`, dia_inteiro: false, de_quem: 'id-que-nao-existe' }),
    evento({ id: 'ontem', titulo: 'Só da margem', inicio: dia(-1), fim: HOJE }),
    evento({ id: 'depois', titulo: 'Só da outra margem', inicio: dia(31), fim: dia(32) }),
  ]))
  await page.goto('')

  // Pede um dia a mais de cada lado dos 30 dias, a partir do dia local.
  await expect(eventosDe(page)).toContainText('Feriado')
  expect(pedidos.map(u => [u.searchParams.get('de'), u.searchParams.get('ate')])).toEqual([[dia(-1), dia(31)]])

  const hoje = eventosDe(page).getByRole('region', { name: /^Hoje, / })
  await expect(hoje.getByRole('listitem')).toHaveText([/dia inteiro.*Feriado.*Em conjunto/, /09:00.*Ocupado/, /22:00.*Jantar.*Casa da vó.*ana/])
  await expect(eventosDe(page).getByRole('region')).toHaveCount(1)
  await expect(eventosDe(page)).not.toContainText('Só da margem')
  await expect(eventosDe(page)).not.toContainText('Só da outra margem')
  await expect(page.locator('body')).not.toContainText(FONTE)

  // Cada pessoa tem a sua cor com a inicial, a mesma na linha e no filtro, que é a legenda; o conjunto leva as de todos.
  const linhas = hoje.getByRole('listitem')
  await expect(marcasDe(linhas.nth(0))).toHaveText(pessoas.map(p => p.nome[0].toUpperCase()))
  await expect(marcasDe(linhas.nth(1))).toHaveCount(0)
  await expect(marcasDe(linhas.nth(2))).toHaveText(['A'])
  await expect(marcasDe(filtro(page, 'ana'))).toHaveText(['A'])
  await expect(marcasDe(filtro(page, 'Todos'))).toHaveCount(0)
  expect(await corDe(marcasDe(linhas.nth(2)).first())).toBe(await corDe(marcasDe(filtro(page, 'ana')).first()))
  expect(await corDe(marcasDe(filtro(page, 'ana')).first())).not.toBe(await corDe(marcasDe(filtro(page, 'beto')).first()))

  await expect(filtro(page, 'Todos')).toHaveAttribute('aria-pressed', 'true')
  await filtro(page, 'Em conjunto').click()
  await expect(filtro(page, 'Em conjunto')).toHaveAttribute('aria-pressed', 'true')
  await expect(hoje.getByRole('listitem')).toHaveText([/Feriado/])
  await filtro(page, 'ana').click()
  await expect(hoje.getByRole('listitem')).toHaveText([/Jantar/])
  await filtro(page, 'beto').click()
  await expect(eventosDe(page)).toContainText('Nenhum evento de beto nos próximos dias. Os eventos são marcados na agenda do Google.')
  await filtro(page, 'Todos').click()
  await expect(hoje.getByRole('listitem')).toHaveCount(3)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})

test('sem evento nenhum, o período vazio tem o seu texto', async ({ page }) => {
  await simular(page, () => resposta([]))
  await page.goto('')
  await expect(eventosDe(page)).toContainText('Nenhum evento nos próximos dias. Os eventos são marcados na agenda do Google.')
})

test('uma cópia desatualizada ganha um aviso discreto com a hora dela, e os eventos seguem na tela', async ({ page }) => {
  await simular(page, () => resposta([evento({ id: 'a', titulo: 'Dentista' })], { desatualizada: true, copiado_em: `${HOJE}T15:32:00+00:00` }))
  await page.goto('')
  await expect(eventosDe(page)).toContainText('Dentista')
  await expect(eventosDe(page)).toContainText(/A agenda pode estar desatualizada: a última cópia é de \d\d\/\d\d às 12:32\./)
})

test('uma conta que o Google não aceita mais pede para ser autorizada de novo, e a cópia segue na tela', async ({ page }) => {
  const pessoas = (await (await page.context().request.get('api/pessoas')).json()).pessoas as { id: string; nome: string }[]
  const ana = pessoas.find(p => p.nome === 'ana')!.id
  await simular(page, () => resposta([evento({ id: 'a', titulo: 'Dentista' })],
    { desatualizada: true, reautorizar: [ana], copiado_em: `${HOJE}T15:32:00+00:00` }))
  await page.goto('')
  await expect(eventosDe(page)).toContainText('Dentista')
  await expect(eventosDe(page)).toContainText(/O Google não aceita mais a conta de ana: ela precisa ser autorizada de novo no servidor da casa\. Até lá, a agenda mostra a última cópia, de \d\d\/\d\d às 12:32\./)
  await expect(eventosDe(page)).not.toContainText('pode estar desatualizada')
})

test('se a leitura falha, a tela diz por quê e tenta de novo', async ({ page }) => {
  let falhou = false
  await page.route('**/api/agenda/eventos*', async rota => {
    if (falhou) return rota.fulfill({ json: resposta([evento({ id: 'a', titulo: 'Dentista' })]) })
    falhou = true
    return rota.fulfill({ status: 503, json: { detail: 'banco do app indisponível' } })
  })
  await page.goto('')
  await expect(eventosDe(page)).toContainText('Não foi possível carregar a agenda: banco do app indisponível')
  await eventosDe(page).getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(eventosDe(page)).toContainText('Dentista')
})
